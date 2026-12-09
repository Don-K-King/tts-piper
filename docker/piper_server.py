"""Start module of the Piper image: piper-tts's own HTTP server plus GET /metrics.

piper-tts 1.3.0 (measured 2026-09-19) builds its Flask app inside piper.http_server.main() and
ends that function in app.run(): there is no module-level app to import. main() therefore runs
here unchanged on the same argv, with only the Flask class it instantiates swapped for one whose
run() hands the finished app back; this module instruments that app and serves it with exactly
the arguments main() passed. Family names, types and HELP texts are the service contract
(contract/metrics.txt) that metric clients read by name.

The package keeps every voice it ever loaded in main()'s local dict `loaded_voices`, one CUDA
onnxruntime session each, forever (measured 2026-11-07: 49 voices filled a 32 GB card). The
closure cell holding that dict is swapped for a VoiceCache that keeps at most
PIPER_MAX_LOADED_VOICES (default 5) voices, evicts the least recently used, never the startup
voice, and is resized at runtime through GET/PUT /config/max-loaded-voices (internal network only).

The service never opens an internet connection: piper.http_server 1.3.0 fetches voices.json
from huggingface.co on GET /all-voices and downloads a voice on POST /download; synthesis only
loads .onnx files from --data-dir (read in the 1.3.0 source 2026-11-21). Both routes answer 410
and the package's urlopen/download_voice are replaced before main() runs, in every start path.
"""

import collections
import functools
import gc
import io
import os
import logging
import math
import sys
import threading
import time
import wave
from pathlib import Path

import flask
import piper.http_server as piper_http_server
import piper.voice as piper_voice
from piper import PiperVoice
from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    disable_created_metrics,
    generate_latest,
)
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from prometheus_client.exposition import CONTENT_TYPE_PLAIN_0_0_4

_LOGGER = logging.getLogger("piper_server")

# Endpoint (view function name) of POST / in piper.http_server 1.3.0 - the synthesis route.
SYNTH_ENDPOINT = "app_synthesize"
METRICS_PATH = "/metrics"
METRICS_ENDPOINT = "service_metrics"
CONFIG_PATH = "/config/max-loaded-voices"
CONFIG_ENDPOINT = "max_loaded_voices"
MAX_VOICES_ENV = "PIPER_MAX_LOADED_VOICES"
DEFAULT_MAX_VOICES = 5
# Names of piper.http_server.main()'s closure cells this module reads or replaces.
VOICES_CELL = "loaded_voices"
DEFAULT_VOICE_CELL = "default_model_id"
# Without it the CUDA EP arena grows in powers of two; a voice of ~60 MB then reserves far more.
CUDA_ARENA_OPTIONS = {"arena_extend_strategy": "kSameAsRequested"}
CGROUP_ROOT = "/sys/fs/cgroup"
# Tops out at 30 s, the request timeout a client allows one synthesis segment.
REQUEST_BUCKETS = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
# One synthesis before the server listens. Measured on an RTX 5090 (three fresh containers):
# the first POST / took 58-65 s, every later one about 0.1 s - past the 30 s a client allows
# one segment. Likely cause, not isolated: onnxruntime-gpu 1.23.2 ships SASS for sm_60..sm_90
# and PTX for compute_90 only, so the driver JIT-compiles the CUDA kernels for sm_120 on first
# use. Paid here, whatever the cause, the port opens only once synthesis is fast.
WARMUP_TEXT = "test."
# A warm-up that hangs instead of failing would keep the port closed for good; past this limit
# the server serves without it and the first real request meets whatever still blocks.
WARMUP_TIMEOUT_ENV = "PIPER_WARMUP_TIMEOUT_SECONDS"
DEFAULT_WARMUP_TIMEOUT = 180.0

# The contract has no *_created samples; clients ignore them, they only cost bytes.
disable_created_metrics()

_ACTIVE = threading.local()


class _Request:
    """One synthesis request in flight; `waiting` until its first synthesis step."""

    __slots__ = ("metrics", "waiting")

    def __init__(self, metrics):
        self.metrics = metrics
        self.waiting = True


class GpuReader:
    """NVML reads that answer None instead of raising. nvml None = CPU image or no driver."""

    def __init__(self, nvml=None):
        self.nvml = nvml

    @staticmethod
    def load():
        """(pynvml, None) when NVML answers, else (None, why)."""
        try:
            import pynvml

            pynvml.nvmlInit()
        except Exception as exc:  # ImportError on the CPU image, NVMLError without a driver
            return None, f"{type(exc).__name__}: {exc}"
        return pynvml, None

    def _handles(self):
        if self.nvml is None:
            return []
        try:
            count = self.nvml.nvmlDeviceGetCount()
            return [self.nvml.nvmlDeviceGetHandleByIndex(i) for i in range(count)]
        except Exception:
            return []

    def _read(self, call, *args):
        try:
            return call(*args)
        except Exception:
            return None

    def memory_used_total(self):
        """Bytes used on all cards this container sees, or None when a card does not answer."""
        handles = self._handles()
        if not handles:
            return None
        used = [self._read(self.nvml.nvmlDeviceGetMemoryInfo, handle) for handle in handles]
        if any(info is None for info in used):
            return None
        return sum(int(info.used) for info in used)

    def cards(self):
        """Per card: uuid plus the four gauge values; a value the card does not give is None."""
        nvml = self.nvml
        cards = []
        for handle in self._handles():
            uuid = self._read(nvml.nvmlDeviceGetUUID, handle)
            if uuid is None:
                continue
            if isinstance(uuid, bytes):
                uuid = uuid.decode("ascii", "replace")
            util = self._read(nvml.nvmlDeviceGetUtilizationRates, handle)
            memory = self._read(nvml.nvmlDeviceGetMemoryInfo, handle)
            temperature = self._read(
                nvml.nvmlDeviceGetTemperature, handle, nvml.NVML_TEMPERATURE_GPU
            )
            cards.append(
                {
                    "uuid": uuid,
                    "gpu_utilization_percent": None if util is None else util.gpu,
                    "gpu_memory_used_bytes": None if memory is None else memory.used,
                    "gpu_memory_total_bytes": None if memory is None else memory.total,
                    "gpu_temperature_celsius": temperature,
                }
            )
        return cards


_GPU_CARD_HELP = {
    "gpu_utilization_percent": "Card utilization 0-100 per GPU, nvmlDeviceGetUtilizationRates().gpu.",
    "gpu_memory_used_bytes": "Card memory used per GPU, nvmlDeviceGetMemoryInfo().used.",
    "gpu_memory_total_bytes": "Card memory total per GPU, nvmlDeviceGetMemoryInfo().total.",
    "gpu_temperature_celsius": "Card temperature per GPU, nvmlDeviceGetTemperature(NVML_TEMPERATURE_GPU).",
}


class _GpuCollector:
    """NVML families, read at scrape time. A family nothing answers for is absent, never 0."""

    def __init__(self, metrics):
        self._metrics = metrics

    def collect(self):
        delta = self._metrics.startup_delta_bytes
        if delta is not None:
            yield GaugeMetricFamily(
                "tts_gpu_memory_startup_delta_bytes",
                "GPU memory used after the voice load minus before it, measured once.",
                value=delta,
            )
        families = {
            name: GaugeMetricFamily(name, text, labels=["uuid"])
            for name, text in _GPU_CARD_HELP.items()
        }
        for card in self._metrics.gpu.cards():
            for name, family in families.items():
                if card[name] is not None:
                    family.add_metric([card["uuid"]], float(card[name]))
        for family in families.values():
            if family.samples:
                yield family


class _CgroupCollector:
    """The container's own cgroup v2 files. An unreadable file drops its family: a kernel
    without memory.peak must read as "not measured", never as an idle container."""

    def __init__(self, root):
        self._root = Path(root)

    def _read(self, name):
        try:
            return (self._root / name).read_text(encoding="ascii")
        except (OSError, UnicodeDecodeError):
            return None

    def collect(self):
        usec = _cpu_usage_usec(self._read("cpu.stat"))
        if usec is not None:
            yield CounterMetricFamily(
                "cgroup_cpu_seconds",
                "CPU seconds of the container, usage_usec of /sys/fs/cgroup/cpu.stat divided by 1e6.",
                value=usec / 1e6,
            )
        for name, filename, text in (
            (
                "cgroup_memory_bytes",
                "memory.current",
                "Memory of the container now, /sys/fs/cgroup/memory.current.",
            ),
            (
                "cgroup_memory_peak_bytes",
                "memory.peak",
                "Highest memory of the container, /sys/fs/cgroup/memory.peak.",
            ),
        ):
            value = _int_or_none(self._read(filename))
            if value is not None:
                yield GaugeMetricFamily(name, text, value=value)


def _cpu_usage_usec(text):
    for line in (text or "").splitlines():
        key, _, value = line.partition(" ")
        if key == "usage_usec":
            return _int_or_none(value)
    return None


def _int_or_none(text):
    try:
        return int((text or "").strip())
    except ValueError:
        return None


class PiperMetrics:
    """The families of the contract, in a registry of their own (no process_/python_ extras)."""

    def __init__(self, cgroup_root=CGROUP_ROOT, nvml=None):
        registry = CollectorRegistry()
        self.registry = registry
        self.requests = Counter(
            "tts_requests",
            "Synthesis requests answered, successful or not.",
            registry=registry,
        )
        self.errors = Counter(
            "tts_errors",
            "Synthesis requests answered with an error status.",
            registry=registry,
        )
        self.inflight = Gauge(
            "tts_inflight",
            "Synthesis requests accepted and not yet answered.",
            registry=registry,
        )
        self.queue_depth = Gauge(
            "tts_queue_depth",
            "Requests accepted but not yet synthesizing (inflight minus the ones synthesizing).",
            registry=registry,
        )
        self.request_seconds = Histogram(
            "tts_request_seconds",
            "Wall time per synthesis request, request read to response.",
            buckets=REQUEST_BUCKETS,
            registry=registry,
        )
        self.audio_seconds = Counter(
            "tts_audio_seconds",
            "Seconds of audio produced (frames of the WAV divided by its rate).",
            registry=registry,
        )
        self.synthesis_seconds = Counter(
            "tts_synthesis_seconds",
            "Wall seconds spent inside the synthesis call.",
            registry=registry,
        )
        self.gpu_seconds = Counter(
            "tts_gpu_seconds",
            "Synthesis seconds while onnxruntime runs on a GPU; stays 0 on the CPU variant.",
            registry=registry,
        )
        self.gpu = GpuReader(nvml)
        self.startup_delta_bytes = None
        registry.register(_CgroupCollector(cgroup_root))
        registry.register(_GpuCollector(self))
        self.voice_cache = _VoiceCacheCollector()
        registry.register(self.voice_cache)

    def set_startup_delta(self, before, after):
        """Keep after - before; None (family absent) when either side or the sign is not trustworthy."""
        if before is None or after is None:
            return
        if after < before:
            _LOGGER.warning(
                "GPU memory fell during the voice load (%d -> %d bytes); startup delta not reported",
                before,
                after,
            )
            return
        self.startup_delta_bytes = after - before

    def request_started(self):
        self.inflight.inc()
        self.queue_depth.inc()
        return _Request(self)

    def synthesis_started(self, request):
        if request.waiting:
            request.waiting = False
            self.queue_depth.dec()

    def synthesis_step(self, seconds, on_gpu):
        self.synthesis_seconds.inc(seconds)
        if on_gpu:
            self.gpu_seconds.inc(seconds)

    def request_finished(self, request, seconds, failed, body):
        if request.waiting:
            request.waiting = False
            self.queue_depth.dec()
        self.inflight.dec()
        self.requests.inc()
        self.request_seconds.observe(seconds)
        if failed:
            self.errors.inc()
            return
        audio = _wav_seconds(body)
        if audio is not None:
            self.audio_seconds.inc(audio)

    def exposition(self):
        return generate_latest(self.registry)


def _wav_seconds(body):
    """Frames of a WAV body divided by its rate; None when the body is no readable WAV."""
    if not isinstance(body, (bytes, bytearray)):
        return None
    try:
        with wave.open(io.BytesIO(body), "rb") as wav:
            rate = wav.getframerate()
            return wav.getnframes() / rate if rate else None
    except (wave.Error, EOFError):
        return None


def _runs_on_gpu(voice):
    try:
        return "CUDAExecutionProvider" in voice.session.get_providers()
    except Exception:
        return False


def _timed_synthesize(synthesize):
    """PiperVoice.synthesize, timed per yielded chunk for the request running on this thread."""

    @functools.wraps(synthesize)
    def timed(self, *args, **kwargs):
        request = getattr(_ACTIVE, "request", None)
        chunks = iter(synthesize(self, *args, **kwargs))
        if request is None:
            yield from chunks
            return
        metrics = request.metrics
        metrics.synthesis_started(request)
        on_gpu = _runs_on_gpu(self)
        try:
            while True:
                started = time.perf_counter()
                try:
                    chunk = next(chunks)
                except StopIteration:
                    return
                finally:
                    metrics.synthesis_step(time.perf_counter() - started, on_gpu)
                yield chunk
        finally:
            close = getattr(chunks, "close", None)
            if close is not None:
                close()

    timed.synthesis_timed = True
    return timed


def _install_synthesis_timer():
    """Class-level, once per process: the package loads every voice through the static
    PiperVoice.load(), which builds a plain PiperVoice, so no subclass could reach them."""
    if not getattr(PiperVoice.synthesize, "synthesis_timed", False):
        PiperVoice.synthesize = _timed_synthesize(PiperVoice.synthesize)


def _timed_view(view, metrics):
    @functools.wraps(view)
    def timed(*args, **kwargs):
        request = metrics.request_started()
        _ACTIVE.request = request
        started = time.perf_counter()
        failed = True
        body = None
        try:
            body = view(*args, **kwargs)
            status = getattr(body, "status_code", None)
            failed = isinstance(status, int) and status >= 400
            return body
        finally:
            _ACTIVE.request = None
            metrics.request_finished(request, time.perf_counter() - started, failed, body)

    return timed


class VoiceCache(collections.OrderedDict):
    """Drop-in for the package's loaded_voices dict: LRU over at most `cap` voices.

    The package only calls get() and item assignment on it; both run under one lock. The
    pinned voice (the startup voice) is never evicted and counts toward the cap. An evicted
    voice still synthesizing for another request lives until that request drops it.
    """

    def __init__(self, initial, pinned, cap, on_change=None):
        super().__init__()
        self._lock = threading.RLock()
        self.pinned = pinned
        self.cap = cap
        self.evictions = 0
        self._on_change = on_change
        for key, value in dict(initial).items():
            super().__setitem__(key, value)
        self._evict()

    def get(self, key, default=None):
        with self._lock:
            if key in self:
                self.move_to_end(key)
                return super().__getitem__(key)
            return default

    def __setitem__(self, key, value):
        with self._lock:
            super().__setitem__(key, value)
            self.move_to_end(key)
            self._evict()

    def set_cap(self, cap):
        with self._lock:
            self.cap = cap
            self._evict()

    def _evict(self):
        evicted = []
        while len(self) > self.cap:
            # Least recent first; at cap 1 the voice just stored goes too - the request that
            # loaded it still holds it, the next one reloads it.
            victim = next((k for k in self.keys() if k != self.pinned), None)
            if victim is None:
                break
            evicted.append((victim, super().pop(victim)))
        if not evicted:
            return
        self.evictions += len(evicted)
        names = [name for name, _ in evicted]
        del evicted
        # The InferenceSession owns its CUDA arena; dropping the last reference releases it.
        gc.collect()
        _LOGGER.info("evicted voices %s (cap %d, loaded %d)", names, self.cap, len(self))
        if self._on_change is not None:
            self._on_change()


def parse_cap(raw):
    """A cap of at least 1 from an int or decimal string, else None. bool is no number."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.strip().isascii() and raw.strip().isdigit():
        # isascii: str.isdigit() accepts "\u00b2", which int() rejects.
        value = int(raw.strip())
    else:
        return None
    return value if value >= 1 else None


def cap_from_env(environ=None):
    raw = (os.environ if environ is None else environ).get(MAX_VOICES_ENV)
    if raw is None or raw == "":
        return DEFAULT_MAX_VOICES
    cap = parse_cap(raw)
    if cap is None:
        _LOGGER.warning(
            "%s=%r is not an integer >= 1; using %d", MAX_VOICES_ENV, raw, DEFAULT_MAX_VOICES
        )
        return DEFAULT_MAX_VOICES
    return cap


class _OnnxruntimeWithArenaOptions:
    """Stands in for the onnxruntime module inside piper.voice: every CUDA provider entry
    PiperVoice.load() builds gets CUDA_ARENA_OPTIONS added; all else is onnxruntime itself."""

    arena_options_wrapper = True

    def __init__(self, ort):
        self._ort = ort

    def __getattr__(self, name):
        return getattr(self._ort, name)

    def InferenceSession(self, *args, providers=None, **kwargs):  # noqa: N802 - mirrors ORT
        if providers is not None:
            providers = [_with_arena_options(p) for p in providers]
            kwargs["providers"] = providers
        return self._ort.InferenceSession(*args, **kwargs)


def _with_arena_options(provider):
    if provider == "CUDAExecutionProvider":
        return (provider, dict(CUDA_ARENA_OPTIONS))
    if isinstance(provider, tuple) and provider and provider[0] == "CUDAExecutionProvider":
        name, options = provider[0], dict(provider[1] if len(provider) > 1 else {})
        for key, value in CUDA_ARENA_OPTIONS.items():
            options.setdefault(key, value)
        return (name, options)
    return provider


def _install_arena_options():
    if not getattr(piper_voice.onnxruntime, "arena_options_wrapper", False):
        piper_voice.onnxruntime = _OnnxruntimeWithArenaOptions(piper_voice.onnxruntime)


def _closure_cells(view):
    code = getattr(view, "__code__", None)
    cells = getattr(view, "__closure__", None) or ()
    if code is None:
        return {}
    return dict(zip(code.co_freevars, cells))


def install_voice_cache(app, cap):
    """Replace the synthesis view's loaded_voices with a VoiceCache; return the cache."""
    view = app.view_functions.get(SYNTH_ENDPOINT)
    cells = _closure_cells(getattr(view, "__wrapped__", view))
    if VOICES_CELL not in cells or DEFAULT_VOICE_CELL not in cells:
        raise RuntimeError(
            f"{SYNTH_ENDPOINT} no longer closes over {VOICES_CELL!r} and {DEFAULT_VOICE_CELL!r}"
        )
    cache = VoiceCache(
        cells[VOICES_CELL].cell_contents, cells[DEFAULT_VOICE_CELL].cell_contents, cap
    )
    cells[VOICES_CELL].cell_contents = cache
    return cache


def add_config_route(app, cache):
    """GET/PUT /config/max-loaded-voices. No auth: the service listens on the internal network."""

    def state():
        return {
            "max_loaded_voices": cache.cap,
            "loaded_voices": len(cache),
            "pinned_voice": cache.pinned,
            "evictions": cache.evictions,
        }

    def config_view():
        if flask.request.method == "PUT":
            body = flask.request.get_json(silent=True, force=True)
            raw = body.get("max_loaded_voices") if isinstance(body, dict) else None
            cap = parse_cap(raw)
            if cap is None:
                return flask.jsonify(
                    {"error": "max_loaded_voices must be an integer >= 1"}
                ), 400
            if cap != cache.cap:
                _LOGGER.info("max loaded voices %d -> %d", cache.cap, cap)
            cache.set_cap(cap)
        return flask.jsonify(state())

    app.add_url_rule(CONFIG_PATH, CONFIG_ENDPOINT, config_view, methods=["GET", "PUT"])


class _VoiceCacheCollector:
    """Cap, loaded count and evictions of the voice cache; absent until a cache is attached."""

    def __init__(self):
        self.cache = None

    def collect(self):
        cache = self.cache
        if cache is None:
            return
        yield GaugeMetricFamily(
            "piper_loaded_voices", "Voices held loaded (one onnxruntime session each).",
            value=len(cache),
        )
        yield GaugeMetricFamily(
            "piper_max_loaded_voices", "Cap on voices held loaded; the startup voice counts.",
            value=cache.cap,
        )
        yield CounterMetricFamily(
            "piper_voice_evictions", "Voices dropped by the cap since start.",
            value=cache.evictions,
        )


# View function names of the two piper.http_server 1.3.0 routes that reach huggingface.co.
INTERNET_ENDPOINTS = ("app_all_voices", "app_download")


class InternetDisabled(RuntimeError):
    """Raised by the package's network helpers: the service only uses its baked voices."""


def _refuse_internet(*_args, **_kwargs):
    raise InternetDisabled("this Piper service never downloads; only baked voices are served")


def disable_package_internet():
    """Replace the package's urlopen and download_voice; the routes resolve them at call time."""
    for name in ("urlopen", "download_voice"):
        if hasattr(piper_http_server, name):
            setattr(piper_http_server, name, _refuse_internet)


def close_internet_routes(app):
    """GET /all-voices and POST /download answer 410 instead of calling huggingface.co."""

    def gone():
        return flask.jsonify(
            {"error": "this Piper service never downloads; only baked voices are served"}
        ), 410

    for endpoint in INTERNET_ENDPOINTS:
        if endpoint in app.view_functions:
            app.view_functions[endpoint] = gone


def package_shape_problem():
    """None while piper.http_server has the shape this module hooks into, else what changed."""
    if getattr(piper_http_server, "Flask", None) is not flask.Flask:
        return "piper.http_server no longer names flask.Flask as Flask"
    if not callable(getattr(piper_http_server, "main", None)):
        return "piper.http_server has no main()"
    cellvars = getattr(piper_http_server.main, "__code__", None)
    cellvars = getattr(cellvars, "co_cellvars", ())
    for name in (VOICES_CELL, DEFAULT_VOICE_CELL):
        if name not in cellvars:
            return f"piper.http_server.main() no longer keeps {name!r} in a closure cell"
    if not hasattr(getattr(piper_voice, "onnxruntime", None), "InferenceSession"):
        return "piper.voice no longer creates sessions through its onnxruntime module"
    return None


def capture_package_app(argv=None):
    """Run piper.http_server.main() up to its app.run(); return (app, run_args, run_kwargs).

    argv None leaves sys.argv alone - the entrypoint's arguments reach main() 1:1.
    """
    captured = []

    class _CapturingFlask(flask.Flask):
        def run(self, *args, **kwargs):
            captured.append((self, args, kwargs))

    original_flask = piper_http_server.Flask
    original_argv = sys.argv
    piper_http_server.Flask = _CapturingFlask
    if argv is not None:
        sys.argv = [sys.argv[0], *argv]
    try:
        piper_http_server.main()
    finally:
        piper_http_server.Flask = original_flask
        sys.argv = original_argv
    if len(captured) != 1:
        raise RuntimeError(f"piper.http_server.main() called app.run() {len(captured)} times")
    return captured[0]


def instrument(app, metrics, cap=DEFAULT_MAX_VOICES):
    """Cap the package's voice dict, time its synthesis view, add GET /metrics and the config
    route; every other route stays as it is."""
    view = app.view_functions.get(SYNTH_ENDPOINT)
    if view is None:
        raise RuntimeError(f"piper.http_server app has no endpoint {SYNTH_ENDPOINT!r}")
    cache = install_voice_cache(app, cap)
    metrics.voice_cache.cache = cache
    add_config_route(app, cache)
    _install_synthesis_timer()
    app.view_functions[SYNTH_ENDPOINT] = _timed_view(view, metrics)

    def metrics_view():
        return flask.Response(metrics.exposition(), content_type=CONTENT_TYPE_PLAIN_0_0_4)

    app.add_url_rule(METRICS_PATH, METRICS_ENDPOINT, metrics_view, methods=["GET"])


def warmup_timeout_from_env(environ=None):
    """Seconds main() waits for the warm-up: a finite number > 0 (capped at threading.TIMEOUT_MAX),
    else DEFAULT_WARMUP_TIMEOUT."""
    raw = (os.environ if environ is None else environ).get(WARMUP_TIMEOUT_ENV)
    if raw is None or raw == "":
        return DEFAULT_WARMUP_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        value = None
    if value is None or not math.isfinite(value) or value <= 0:
        _LOGGER.warning(
            "%s=%r is not a number of seconds > 0; using %g",
            WARMUP_TIMEOUT_ENV, raw, DEFAULT_WARMUP_TIMEOUT,
        )
        return DEFAULT_WARMUP_TIMEOUT
    if value > threading.TIMEOUT_MAX:
        # Thread.join() raises OverflowError above TIMEOUT_MAX and the start aborts (exit 134).
        _LOGGER.warning(
            "%s=%r exceeds the longest possible wait; using %.0f",
            WARMUP_TIMEOUT_ENV, raw, threading.TIMEOUT_MAX,
        )
        return threading.TIMEOUT_MAX
    return value


def _synthesize_warm_up(app):
    """Synthesize WARMUP_TEXT once with the startup voice; True when it produced audio.

    Calls the voice directly, never the Flask view: Flask refuses add_url_rule() once an app
    has handled a request, and instrument() still adds routes. Never raises: a failed warm-up
    is logged and the server starts anyway - the first real request then pays the cost or
    shows the same error.
    """
    started = time.monotonic()
    try:
        cells = _closure_cells(app.view_functions[SYNTH_ENDPOINT])
        voices = cells[VOICES_CELL].cell_contents
        voice = voices[cells[DEFAULT_VOICE_CELL].cell_contents]
        chunks = sum(1 for _chunk in voice.synthesize(WARMUP_TEXT))
    except Exception:  # noqa: BLE001 - a broken synthesis must not keep the server down
        _LOGGER.exception("warm-up synthesis failed after %.1f s", time.monotonic() - started)
        return False
    _LOGGER.info(
        "warm-up synthesis took %.1f s (%d audio chunks)", time.monotonic() - started, chunks
    )
    return chunks > 0


def warm_up(app, timeout=None):
    """Run the warm-up synthesis, waiting at most `timeout` seconds (None: from the env).

    Runs before instrument(), so the synthesis counters start at 0. The synthesis runs in a
    daemon thread only so that it can be abandoned: until the limit nothing else runs, and
    past it the thread is left to finish or hang on its own while the server starts. A late
    finish counts nothing - the synthesis timer passes through without an active request.
    True when the warm-up produced audio within the limit.
    """
    if timeout is None:
        timeout = warmup_timeout_from_env()
    result = []
    thread = threading.Thread(
        target=lambda: result.append(_synthesize_warm_up(app)), name="warm-up", daemon=True
    )
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        _LOGGER.warning(
            "warm-up synthesis still running after %g s (%s); serving without it",
            timeout, WARMUP_TIMEOUT_ENV,
        )
        return False
    return bool(result and result[0])


def not_a_metrics_scrape(record):
    """werkzeug access-log filter: one line per metrics scrape would drown the synthesis lines."""
    return '"GET /metrics' not in record.getMessage()


def main():
    disable_package_internet()
    problem = package_shape_problem()
    if problem is not None:
        _LOGGER.error("metrics disabled, serving piper unchanged: %s", problem)
        piper_http_server.main()
        return

    _install_arena_options()
    nvml, nvml_problem = GpuReader.load()
    metrics = PiperMetrics(nvml=nvml)
    before = metrics.gpu.memory_used_total()
    app, run_args, run_kwargs = capture_package_app()
    close_internet_routes(app)
    metrics.set_startup_delta(before, metrics.gpu.memory_used_total())
    warm_up(app)

    # Logged only now: main() above configured logging, an earlier line would have pre-empted
    # its basicConfig() and with it the package's --debug switch.
    if nvml_problem is not None:
        _LOGGER.info("NVML unavailable, GPU families stay absent: %s", nvml_problem)
    try:
        instrument(app, metrics, cap_from_env())
    except RuntimeError as exc:
        _LOGGER.error("metrics disabled, serving piper unchanged: %s", exc)
    else:
        logging.getLogger("werkzeug").addFilter(not_a_metrics_scrape)
        _LOGGER.info(
            "GET %s and %s enabled, max loaded voices %d",
            METRICS_PATH, CONFIG_PATH, metrics.voice_cache.cache.cap,
        )
    flask.Flask.run(app, *run_args, **run_kwargs)


if __name__ == "__main__":
    main()
