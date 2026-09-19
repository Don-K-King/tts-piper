"""client start module of the Piper image: piper-tts's own HTTP server plus GET /metrics.

piper-tts 1.3.0 (measured 2026-09-19) builds its Flask app inside piper.http_server.main() and
ends that function in app.run(): there is no module-level app to import. main() therefore runs
here unchanged on the same argv, with only the Flask class it instantiates swapped for one whose
run() hands the finished app back; this module instruments that app and serves it with exactly
the arguments main() passed. Family names, types and HELP texts are the contract the client
metrics sampler reads (the caller's contract fixture).
"""

import functools
import io
import logging
import sys
import threading
import time
import wave
from pathlib import Path

import flask
import piper.http_server as piper_http_server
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

_LOGGER = logging.getLogger("client_piper_server")

# Endpoint (view function name) of POST / in piper.http_server 1.3.0 - the synthesis route.
SYNTH_ENDPOINT = "app_synthesize"
METRICS_PATH = "/metrics"
METRICS_ENDPOINT = "client_metrics"
CGROUP_ROOT = "/sys/fs/cgroup"
# Tops out at 30 s, the time the caller allows one Piper segment.
REQUEST_BUCKETS = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)

# The contract has no *_created samples; the backend would ignore them, they only cost bytes.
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
                    "client_gpu_utilization_percent": None if util is None else util.gpu,
                    "client_gpu_memory_used_bytes": None if memory is None else memory.used,
                    "client_gpu_memory_total_bytes": None if memory is None else memory.total,
                    "client_gpu_temperature_celsius": temperature,
                }
            )
        return cards


_GPU_CARD_HELP = {
    "client_gpu_utilization_percent": "Card utilization 0-100 per GPU, nvmlDeviceGetUtilizationRates().gpu.",
    "client_gpu_memory_used_bytes": "Card memory used per GPU, nvmlDeviceGetMemoryInfo().used.",
    "client_gpu_memory_total_bytes": "Card memory total per GPU, nvmlDeviceGetMemoryInfo().total.",
    "client_gpu_temperature_celsius": "Card temperature per GPU, nvmlDeviceGetTemperature(NVML_TEMPERATURE_GPU).",
}


class _GpuCollector:
    """NVML families, read at scrape time. A family nothing answers for is absent, never 0."""

    def __init__(self, metrics):
        self._metrics = metrics

    def collect(self):
        delta = self._metrics.startup_delta_bytes
        if delta is not None:
            yield GaugeMetricFamily(
                "client_tts_gpu_memory_startup_delta_bytes",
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
                "client_cgroup_cpu_seconds",
                "CPU seconds of the container, usage_usec of /sys/fs/cgroup/cpu.stat divided by 1e6.",
                value=usec / 1e6,
            )
        for name, filename, text in (
            (
                "client_cgroup_memory_bytes",
                "memory.current",
                "Memory of the container now, /sys/fs/cgroup/memory.current.",
            ),
            (
                "client_cgroup_memory_peak_bytes",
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
            "client_tts_requests",
            "Synthesis requests answered, successful or not.",
            registry=registry,
        )
        self.errors = Counter(
            "client_tts_errors",
            "Synthesis requests answered with an error status.",
            registry=registry,
        )
        self.inflight = Gauge(
            "client_tts_inflight",
            "Synthesis requests accepted and not yet answered.",
            registry=registry,
        )
        self.queue_depth = Gauge(
            "client_tts_queue_depth",
            "Requests accepted but not yet synthesizing (inflight minus the ones synthesizing).",
            registry=registry,
        )
        self.request_seconds = Histogram(
            "client_tts_request_seconds",
            "Wall time per synthesis request, request read to response.",
            buckets=REQUEST_BUCKETS,
            registry=registry,
        )
        self.audio_seconds = Counter(
            "client_tts_audio_seconds",
            "Seconds of audio produced (frames of the WAV divided by its rate).",
            registry=registry,
        )
        self.synthesis_seconds = Counter(
            "client_tts_synthesis_seconds",
            "Wall seconds spent inside the synthesis call.",
            registry=registry,
        )
        self.gpu_seconds = Counter(
            "client_tts_gpu_seconds",
            "Synthesis seconds while onnxruntime runs on a GPU; stays 0 on the CPU variant.",
            registry=registry,
        )
        self.gpu = GpuReader(nvml)
        self.startup_delta_bytes = None
        registry.register(_CgroupCollector(cgroup_root))
        registry.register(_GpuCollector(self))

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

    timed.client_timed = True
    return timed


def _install_synthesis_timer():
    """Class-level, once per process: the package loads every voice through the static
    PiperVoice.load(), which builds a plain PiperVoice, so no subclass could reach them."""
    if not getattr(PiperVoice.synthesize, "client_timed", False):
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


def package_shape_problem():
    """None while piper.http_server has the shape this module hooks into, else what changed."""
    if getattr(piper_http_server, "Flask", None) is not flask.Flask:
        return "piper.http_server no longer names flask.Flask as Flask"
    if not callable(getattr(piper_http_server, "main", None)):
        return "piper.http_server has no main()"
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


def instrument(app, metrics):
    """Time the package's synthesis view and add GET /metrics; every other route stays as it is."""
    view = app.view_functions.get(SYNTH_ENDPOINT)
    if view is None:
        raise RuntimeError(f"piper.http_server app has no endpoint {SYNTH_ENDPOINT!r}")
    _install_synthesis_timer()
    app.view_functions[SYNTH_ENDPOINT] = _timed_view(view, metrics)

    def metrics_view():
        return flask.Response(metrics.exposition(), content_type=CONTENT_TYPE_PLAIN_0_0_4)

    app.add_url_rule(METRICS_PATH, METRICS_ENDPOINT, metrics_view, methods=["GET"])


def not_a_metrics_scrape(record):
    """werkzeug access-log filter: one line per sampler scrape would drown the synthesis lines."""
    return '"GET /metrics' not in record.getMessage()


def main():
    problem = package_shape_problem()
    if problem is not None:
        _LOGGER.error("metrics disabled, serving piper unchanged: %s", problem)
        piper_http_server.main()
        return

    nvml, nvml_problem = GpuReader.load()
    metrics = PiperMetrics(nvml=nvml)
    before = metrics.gpu.memory_used_total()
    app, run_args, run_kwargs = capture_package_app()
    metrics.set_startup_delta(before, metrics.gpu.memory_used_total())

    # Logged only now: main() above configured logging, an earlier line would have pre-empted
    # its basicConfig() and with it the package's --debug switch.
    if nvml_problem is not None:
        _LOGGER.info("NVML unavailable, GPU families stay absent: %s", nvml_problem)
    try:
        instrument(app, metrics)
    except RuntimeError as exc:
        _LOGGER.error("metrics disabled, serving piper unchanged: %s", exc)
    else:
        logging.getLogger("werkzeug").addFilter(not_a_metrics_scrape)
        _LOGGER.info("GET %s enabled", METRICS_PATH)
    flask.Flask.run(app, *run_args, **run_kwargs)


if __name__ == "__main__":
    main()
