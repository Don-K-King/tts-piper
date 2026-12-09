"""docker/piper_server.py against the real piper-tts[http] package.

Only the voice is stubbed: PiperVoice.load returns a real PiperVoice whose onnxruntime session is
a fake that yields 0.5 s of silence per sentence, so the package's own view, phonemizer (text
phonemes, no espeak) and WAV writer run unchanged. No network, no GPU, no model download.
The host python carries no piper package: tools/check.sh runs this in a venv of the CPU lock.
"""

import importlib.util
import io
import json
import logging
import sys
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import flask
import numpy as np
import piper.http_server as piper_http_server
import pytest
from piper import PiperVoice
from piper.config import PiperConfig
from prometheus_client.parser import text_string_to_metric_families

WRAPPER_PATH = Path(__file__).resolve().parents[1] / "docker" / "piper_server.py"
# The metrics contract of this service; a missing file fails the contract case, never skips it.
CONTRACT_FIXTURE = Path(__file__).resolve().parents[1] / "contract" / "metrics.txt"

VOICE = "test-voice"
SAMPLE_RATE = 16000
SENTENCE_SECONDS = 0.5
VOICE_CONFIG = {
    "num_symbols": 32,
    "num_speakers": 1,
    "audio": {"sample_rate": SAMPLE_RATE},
    "espeak": {"voice": "de"},
    "phoneme_type": "text",
    "phoneme_id_map": {c: [i] for i, c in enumerate("^_$ abcdefghijklmnopqrstuvwxyz")},
}
CARD_UUID = "GPU-8f1c2d3e-4b5a-6978-8a9b-0c1d2e3f4a5b"
# Prefixes of the contract families (synthesis, card, container) and of the
# voice-cache families the start module adds outside the contract.
SERVICE_PREFIXES = ("tts_", "gpu_", "cgroup_")
VOICE_CACHE_PREFIXES = ("piper_",)


def _load_wrapper():
    spec = importlib.util.spec_from_file_location("piper_server", WRAPPER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = _load_wrapper()


class FakeSession:
    def __init__(self, voice_state):
        self._state = voice_state

    def get_providers(self):
        return list(self._state["providers"])

    def run(self, output_names, inputs):
        if self._state["on_run"] is not None:
            self._state["on_run"]()
        return [np.zeros((1, 1, int(SAMPLE_RATE * SENTENCE_SECONDS)), dtype=np.float32)]


class FakeNvml:
    NVML_TEMPERATURE_GPU = 0

    def __init__(self, used):
        self.used = used

    def nvmlDeviceGetCount(self):
        return 1

    def nvmlDeviceGetHandleByIndex(self, index):
        return index

    def nvmlDeviceGetUUID(self, handle):
        return CARD_UUID

    def nvmlDeviceGetUtilizationRates(self, handle):
        return SimpleNamespace(gpu=35)

    def nvmlDeviceGetMemoryInfo(self, handle):
        return SimpleNamespace(used=self.used, total=34_190_917_632)

    def nvmlDeviceGetTemperature(self, handle, sensor):
        return 61


@pytest.fixture
def voice_state(tmp_path, monkeypatch):
    """A voice directory plus the knobs of the stubbed voice load."""
    (tmp_path / f"{VOICE}.onnx").write_bytes(b"")
    (tmp_path / f"{VOICE}.onnx.json").write_text(json.dumps(VOICE_CONFIG), encoding="utf-8")
    state = {
        "dir": tmp_path,
        "providers": ["CPUExecutionProvider"],
        "on_run": None,
        "on_load": None,
    }

    def fake_load(model_path, config_path=None, use_cuda=False, espeak_data_dir=None):
        if state["on_load"] is not None:
            state["on_load"]()
        config = json.loads(Path(f"{model_path}.json").read_text(encoding="utf-8"))
        return PiperVoice(session=FakeSession(state), config=PiperConfig.from_dict(config))

    monkeypatch.setattr(PiperVoice, "load", staticmethod(fake_load))
    return state


@pytest.fixture
def cgroup_root(tmp_path):
    root = tmp_path / "cgroup"
    root.mkdir()
    (root / "cpu.stat").write_text("usage_usec 610250000\nuser_usec 1\n", encoding="ascii")
    (root / "memory.current").write_text("900000000\n", encoding="ascii")
    (root / "memory.peak").write_text("1200000000\n", encoding="ascii")
    return root


def _argv(voice_state, *extra):
    return ["--model", VOICE, "--data-dir", str(voice_state["dir"]), *extra]


def _instrumented(voice_state, cgroup_root, nvml=None):
    metrics = server.PiperMetrics(cgroup_root=cgroup_root, nvml=nvml)
    app, _, _ = server.capture_package_app(_argv(voice_state))
    server.instrument(app, metrics)
    return app, metrics


def _value(metrics, name):
    return metrics.registry.get_sample_value(name)


def _families(text):
    """Exposition name -> TYPE, without the *_created families prometheus_client may add."""
    families = {}
    for family in text_string_to_metric_families(text):
        if family.name.endswith("_created"):
            continue
        name = f"{family.name}_total" if family.type == "counter" else family.name
        families[name] = family.type
    return families


def _sample_values(text):
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(text)
        for sample in family.samples
    }


def _rules(app):
    return {
        (rule.rule, tuple(sorted(rule.methods)), rule.endpoint) for rule in app.url_map.iter_rules()
    }


def test_wrapper_imports_package_app_and_adds_metrics_route(voice_state, monkeypatch, caplog):
    served = []
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append((app, a, kw)))
    nvml = FakeNvml(used=1_000_000_000)

    def voice_load_takes_gpu_memory():
        nvml.used += 536_870_912

    voice_state["on_load"] = voice_load_takes_gpu_memory
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (nvml, None)))
    argv = _argv(voice_state, "--host", "127.0.0.1", "--port", "5099")
    monkeypatch.setattr(sys, "argv", ["/app/piper_server.py", *argv])

    assert server.package_shape_problem() is None
    server.main()

    # The package's own app, served with the arguments its main() parsed from the entrypoint.
    assert len(served) == 1
    app, args, kwargs = served[0]
    assert (args, kwargs) == ((), {"host": "127.0.0.1", "port": 5099})
    assert isinstance(app, flask.Flask) and app.import_name == "piper.http_server"
    assert piper_http_server.Flask is flask.Flask
    assert sys.argv == ["/app/piper_server.py", *argv]

    response = app.test_client().get("/metrics")
    assert response.status_code == 200
    assert response.content_type.startswith("text/plain; version=0.0.4")
    values = _sample_values(response.get_data(as_text=True))
    assert values[("tts_requests_total", ())] == 0
    assert values[("tts_gpu_memory_startup_delta_bytes", ())] == 536_870_912
    assert values[("gpu_memory_used_bytes", (("uuid", CARD_UUID),))] == nvml.used

    def access_line(request_line):
        args = (request_line, "200", "-")
        return logging.LogRecord("werkzeug", logging.INFO, "", 0, '"%s" %s %s', args, None)

    assert not server.not_a_metrics_scrape(access_line("GET /metrics HTTP/1.1"))
    assert server.not_a_metrics_scrape(access_line("POST / HTTP/1.1"))

    # CPU image: no pynvml, so every NVML family is absent instead of 0.
    served.clear()
    voice_state["on_load"] = None
    missing = (None, "ModuleNotFoundError: No module named 'pynvml'")
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: missing))
    with caplog.at_level(logging.INFO, logger="piper_server"):
        server.main()
    assert "NVML unavailable" in caplog.text
    names = {name for name, _ in _sample_values(
        served[0][0].test_client().get("/metrics").get_data(as_text=True)
    )}
    assert "tts_requests_total" in names
    assert not {n for n in names if n.startswith("gpu_") or "startup_delta" in n}


def test_synthesis_call_is_timed_and_counted(voice_state, cgroup_root):
    app, metrics = _instrumented(voice_state, cgroup_root)
    assert getattr(PiperVoice.synthesize, "synthesis_timed", False)
    during_synthesis = []
    voice_state["on_run"] = lambda: during_synthesis.append(
        (_value(metrics, "tts_inflight"), _value(metrics, "tts_queue_depth"))
    )
    client = app.test_client()

    response = client.post("/", data=json.dumps({"text": "hallo welt"}))
    assert response.status_code == 200
    with wave.open(io.BytesIO(response.get_data()), "rb") as wav:
        assert wav.getnframes() / wav.getframerate() == SENTENCE_SECONDS
    assert during_synthesis == [(1.0, 0.0)]
    assert _value(metrics, "tts_requests_total") == 1
    assert _value(metrics, "tts_errors_total") == 0
    assert _value(metrics, "tts_request_seconds_count") == 1
    synthesis = _value(metrics, "tts_synthesis_seconds_total")
    assert 0 < synthesis <= _value(metrics, "tts_request_seconds_sum")
    assert _value(metrics, "tts_audio_seconds_total") == SENTENCE_SECONDS
    assert _value(metrics, "tts_gpu_seconds_total") == 0
    assert _value(metrics, "tts_inflight") == 0
    assert _value(metrics, "tts_queue_depth") == 0

    # The package answers an empty text with 500 before any synthesis.
    response = client.post("/", data=json.dumps({"text": "  "}))
    assert response.status_code == 500
    assert _value(metrics, "tts_requests_total") == 2
    assert _value(metrics, "tts_errors_total") == 1
    assert _value(metrics, "tts_request_seconds_count") == 2
    assert _value(metrics, "tts_synthesis_seconds_total") == synthesis
    assert _value(metrics, "tts_audio_seconds_total") == SENTENCE_SECONDS
    assert _value(metrics, "tts_inflight") == 0
    assert _value(metrics, "tts_queue_depth") == 0

    # Synthesis outside a request (the class-level timer is process-wide) counts nothing.
    voice = PiperVoice.load(voice_state["dir"] / f"{VOICE}.onnx")
    assert len(list(voice.synthesize("hallo"))) == 1
    assert _value(metrics, "tts_synthesis_seconds_total") == synthesis

    # A voice whose onnxruntime session runs on CUDA books its synthesis time as GPU time too.
    voice_state["providers"] = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    voice_state["on_run"] = None
    gpu_app, gpu_metrics = _instrumented(voice_state, cgroup_root)
    assert gpu_app.test_client().post("/", data=json.dumps({"text": "hallo"})).status_code == 200
    gpu_seconds = _value(gpu_metrics, "tts_gpu_seconds_total")
    assert gpu_seconds > 0
    assert gpu_seconds == _value(gpu_metrics, "tts_synthesis_seconds_total")


def test_original_routes_unchanged(voice_state, cgroup_root):
    plain, _, _ = server.capture_package_app(_argv(voice_state))
    wrapped, _ = _instrumented(voice_state, cgroup_root)

    metrics_rule = ("/metrics", ("GET", "HEAD", "OPTIONS"), "service_metrics")
    config_rule = (
        "/config/max-loaded-voices",
        ("GET", "HEAD", "OPTIONS", "PUT"),
        "max_loaded_voices",
    )
    assert _rules(wrapped) - _rules(plain) == {metrics_rule, config_rule}
    assert _rules(plain) <= _rules(wrapped)
    assert {rule for rule, _, _ in _rules(plain)} >= {"/", "/voices", "/all-voices", "/download"}

    plain_client, wrapped_client = plain.test_client(), wrapped.test_client()
    voices = plain_client.get("/voices")
    assert voices.status_code == 200 and VOICE in voices.get_json()
    assert wrapped_client.get("/voices").get_json() == voices.get_json()
    for body in ({"text": "hallo welt"}, {"text": ""}):
        before = plain_client.post("/", data=json.dumps(body))
        after = wrapped_client.post("/", data=json.dumps(body))
        assert (after.status_code, after.get_data()) == (before.status_code, before.get_data())
    assert plain_client.get("/metrics").status_code == 404


def _contract():
    """Exposition name -> (TYPE, contract class) from the fixture's comment lines."""
    text = CONTRACT_FIXTURE.read_text(encoding="utf-8")
    classes, pending = {}, None
    for line in text.splitlines():
        if line.startswith("# contract:"):
            pending = line.split(":", 1)[1].strip()
        elif line.startswith("# HELP ") and pending is not None:
            classes[line.split()[2]] = pending
            pending = None
    types = _families(text)
    assert set(types) == set(classes)
    return {name: (types[name], classes[name]) for name in types}


def test_names_match_the_service_contract(voice_state, cgroup_root):
    contract = _contract()
    required = {name for name, (_, cls) in contract.items() if cls == "required"}
    nvml_only = {name for name, (_, cls) in contract.items() if cls == "nvml"}

    # GPU image with NVML answering, after one synthesis: every family of the contract.
    nvml = FakeNvml(used=1_000_000_000)
    app, metrics = _instrumented(voice_state, cgroup_root, nvml=nvml)
    metrics.set_startup_delta(1_000_000_000, 1_536_870_912)
    client = app.test_client()
    assert client.post("/", data=json.dumps({"text": "hallo"})).status_code == 200
    served = _families(client.get("/metrics").get_data(as_text=True))
    service = {name: kind for name, kind in served.items() if name.startswith(SERVICE_PREFIXES)}
    assert required <= set(service)
    assert set(service) <= set(contract)
    assert set(service) == set(contract), "the GPU case serves every family, optional included"
    assert service == {name: contract[name][0] for name in service}

    # CPU image: the required families stay, the nvml ones are absent.
    app, _ = _instrumented(voice_state, cgroup_root)
    served = _families(app.test_client().get("/metrics").get_data(as_text=True))
    service = {name for name in served if name.startswith(SERVICE_PREFIXES)}
    assert required <= service
    assert not service & nvml_only


def test_contract_families_carry_only_the_service_prefixes():
    families = _families(CONTRACT_FIXTURE.read_text(encoding="utf-8"))
    assert families
    assert [name for name in families if not name.startswith(SERVICE_PREFIXES)] == []


def test_every_served_family_carries_a_service_or_voice_cache_prefix(voice_state, cgroup_root):
    """Read off the exposition, not the contract: a family under any other prefix
    would slip past the contract case, which filters by these prefixes."""

    nvml = FakeNvml(used=1_000_000_000)
    app, metrics = _instrumented(voice_state, cgroup_root, nvml=nvml)
    metrics.set_startup_delta(1_000_000_000, 1_536_870_912)
    client = app.test_client()
    assert client.post("/", data=json.dumps({"text": "hallo"})).status_code == 200
    served = _families(client.get("/metrics").get_data(as_text=True))
    assert served
    assert [name for name in served if not name.startswith(SERVICE_PREFIXES + VOICE_CACHE_PREFIXES)] == []


def _add_voices(voice_state, *names):
    for name in names:
        (voice_state["dir"] / f"{name}.onnx").write_bytes(b"")
        (voice_state["dir"] / f"{name}.onnx.json").write_text(
            json.dumps(VOICE_CONFIG), encoding="utf-8"
        )


def _say(client, voice):
    return client.post("/", data=json.dumps({"text": "hallo", "voice": voice})).status_code


def test_voice_cache_caps_lru_and_pins_startup_voice(voice_state, cgroup_root):
    _add_voices(voice_state, "a", "b", "c", "d")
    loads = []
    voice_state["on_load"] = lambda: loads.append(1)
    metrics = server.PiperMetrics(cgroup_root=cgroup_root)
    app, _, _ = server.capture_package_app(_argv(voice_state))
    server.instrument(app, metrics, cap=3)
    cache = metrics.voice_cache.cache
    client = app.test_client()
    loads.clear()

    for voice in ("a", "b"):
        assert _say(client, voice) == 200
    assert list(cache) == [VOICE, "a", "b"]
    assert _say(client, "a") == 200  # a is now the most recent
    assert _say(client, "c") == 200  # evicts b, the least recent; the startup voice stays
    assert list(cache) == [VOICE, "a", "c"]
    assert cache.evictions == 1 and len(loads) == 3
    assert _say(client, "b") == 200  # reloaded, evicts a
    assert list(cache) == [VOICE, "c", "b"] and len(loads) == 4

    values = _sample_values(client.get("/metrics").get_data(as_text=True))
    assert values[("piper_loaded_voices", ())] == 3
    assert values[("piper_max_loaded_voices", ())] == 3
    assert values[("piper_voice_evictions_total", ())] == 2


def test_eviction_drops_the_session(voice_state, cgroup_root):
    import weakref

    _add_voices(voice_state, "a", "b")
    metrics = server.PiperMetrics(cgroup_root=cgroup_root)
    app, _, _ = server.capture_package_app(_argv(voice_state))
    server.instrument(app, metrics, cap=2)
    client = app.test_client()
    assert _say(client, "a") == 200
    session = weakref.ref(metrics.voice_cache.cache.get("a").session)
    assert _say(client, "b") == 200
    assert "a" not in metrics.voice_cache.cache
    assert session() is None, "an evicted voice must leave no reference to its session"


def test_config_route_reads_and_resizes(voice_state, cgroup_root):
    _add_voices(voice_state, "a", "b", "c")
    metrics = server.PiperMetrics(cgroup_root=cgroup_root)
    app, _, _ = server.capture_package_app(_argv(voice_state))
    server.instrument(app, metrics, cap=5)
    client = app.test_client()
    for voice in ("a", "b", "c"):
        assert _say(client, voice) == 200

    got = client.get("/config/max-loaded-voices").get_json()
    assert got == {
        "max_loaded_voices": 5, "loaded_voices": 4, "pinned_voice": VOICE, "evictions": 0
    }
    # Shrinking evicts at once, least recent first, the startup voice never.
    put = client.put("/config/max-loaded-voices", json={"max_loaded_voices": 2})
    assert put.status_code == 200
    assert put.get_json()["loaded_voices"] == 2
    assert list(metrics.voice_cache.cache) == [VOICE, "c"]
    # Cap 1 keeps only the pinned voice; another voice is loaded, served, then dropped.
    assert client.put("/config/max-loaded-voices", json={"max_loaded_voices": 1}).status_code == 200
    assert _say(client, "a") == 200
    assert list(metrics.voice_cache.cache) == [VOICE]
    # Idempotent repeat, then a string number.
    assert client.put("/config/max-loaded-voices", json={"max_loaded_voices": "1"}).status_code == 200
    for bad in (0, -1, "x", True, 2.5, None):
        response = client.put("/config/max-loaded-voices", json={"max_loaded_voices": bad})
        assert response.status_code == 400, bad
    assert client.put("/config/max-loaded-voices", data="no json").status_code == 400
    assert metrics.voice_cache.cache.cap == 1


def test_cap_from_env():
    assert server.cap_from_env({}) == 5
    assert server.cap_from_env({"PIPER_MAX_LOADED_VOICES": "8"}) == 8
    assert server.cap_from_env({"PIPER_MAX_LOADED_VOICES": " 1 "}) == 1
    for bad in ("0", "-2", "many", "2.5", "\u00b2"):
        assert server.cap_from_env({"PIPER_MAX_LOADED_VOICES": bad}) == 5


def test_main_reads_cap_from_env(voice_state, monkeypatch):
    served = []
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append(app))
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (None, "none")))
    monkeypatch.setattr(server.piper_voice, "onnxruntime", server.piper_voice.onnxruntime)
    monkeypatch.setenv("PIPER_MAX_LOADED_VOICES", "7")
    monkeypatch.setattr(sys, "argv", ["x", *_argv(voice_state)])
    server.main()
    got = served[0].test_client().get("/config/max-loaded-voices").get_json()
    assert got["max_loaded_voices"] == 7
    assert getattr(server.piper_voice.onnxruntime, "arena_options_wrapper", False)


def test_cuda_sessions_get_arena_options():
    created = []
    fake_ort = SimpleNamespace(
        InferenceSession=lambda *a, **kw: created.append(kw) or "session", other=1
    )
    shim = server._OnnxruntimeWithArenaOptions(fake_ort)
    assert shim.other == 1
    shim.InferenceSession(
        "m.onnx",
        providers=[("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"})],
    )
    shim.InferenceSession("m.onnx", providers=["CUDAExecutionProvider"])
    shim.InferenceSession("m.onnx", providers=["CPUExecutionProvider"])
    assert created[0]["providers"] == [
        (
            "CUDAExecutionProvider",
            {"cudnn_conv_algo_search": "HEURISTIC", "arena_extend_strategy": "kSameAsRequested"},
        )
    ]
    assert created[1]["providers"] == [
        ("CUDAExecutionProvider", {"arena_extend_strategy": "kSameAsRequested"})
    ]
    assert created[2]["providers"] == ["CPUExecutionProvider"]


def test_package_shape_problem_names_a_lost_voice_dict(monkeypatch):
    def main_without_cache():
        return None

    monkeypatch.setattr(piper_http_server, "main", main_without_cache)
    assert "loaded_voices" in server.package_shape_problem()


def test_no_route_reaches_the_internet(voice_state, monkeypatch):
    served = []
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append(app))
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (None, "none")))
    monkeypatch.setattr(server.piper_voice, "onnxruntime", server.piper_voice.onnxruntime)
    for name in ("urlopen", "download_voice"):
        monkeypatch.setattr(piper_http_server, name, getattr(piper_http_server, name))
    monkeypatch.setattr(sys, "argv", ["x", *_argv(voice_state)])
    server.main()

    client = served[0].test_client()
    assert client.get("/all-voices").status_code == 410
    assert client.post("/download", data=json.dumps({"voice": VOICE})).status_code == 410
    with pytest.raises(server.InternetDisabled):
        piper_http_server.urlopen("https://huggingface.co/")
    with pytest.raises(server.InternetDisabled):
        piper_http_server.download_voice(VOICE, Path("/nonexistent"))


def test_the_unchanged_fallback_still_cannot_download(monkeypatch):
    for name in ("urlopen", "download_voice"):
        monkeypatch.setattr(piper_http_server, name, getattr(piper_http_server, name))
    monkeypatch.setattr(server, "package_shape_problem", lambda: "shape changed")
    monkeypatch.setattr(piper_http_server, "main", lambda: None)
    server.main()
    with pytest.raises(server.InternetDisabled):
        piper_http_server.urlopen("https://huggingface.co/")


def test_main_synthesizes_once_before_it_serves(voice_state, monkeypatch, caplog):
    """The warm-up calls the startup voice directly, not the synthesis route, before app.run()
    and outside the counters."""
    runs = []
    served = []
    voice_state["on_run"] = lambda: runs.append(len(served))
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append(app))
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (None, "none")))
    monkeypatch.setattr(server.piper_voice, "onnxruntime", server.piper_voice.onnxruntime)
    monkeypatch.setattr(sys, "argv", ["x", *_argv(voice_state)])
    with caplog.at_level(logging.INFO, logger="piper_server"):
        server.main()

    # One sentence, synthesized while nothing was served yet.
    assert runs == [0]
    assert "warm-up synthesis took" in caplog.text
    assert "still running" not in caplog.text
    values = _sample_values(served[0].test_client().get("/metrics").get_data(as_text=True))
    assert values[("tts_requests_total", ())] == 0


def test_a_failed_warm_up_still_starts_the_server(voice_state, monkeypatch, caplog):
    served = []

    def broken_run():
        raise RuntimeError("CUDA failure")

    voice_state["on_run"] = broken_run
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append(app))
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (None, "none")))
    monkeypatch.setattr(server.piper_voice, "onnxruntime", server.piper_voice.onnxruntime)
    monkeypatch.setattr(sys, "argv", ["x", *_argv(voice_state)])
    with caplog.at_level(logging.INFO, logger="piper_server"):
        server.main()

    assert len(served) == 1
    assert "warm-up synthesis" in caplog.text
    assert "warm-up synthesis took" not in caplog.text


def test_warmup_timeout_from_env():
    assert server.warmup_timeout_from_env({}) == 180
    assert server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": ""}) == 180
    assert server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": "300"}) == 300
    assert server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": " 2.5 "}) == 2.5
    for bad in ("0", "-1", "soon", "nan", "inf"):
        assert server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": bad}) == 180


def test_an_invalid_warm_up_limit_logs_one_warning(caplog):
    with caplog.at_level(logging.WARNING, logger="piper_server"):
        server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": "soon"})
    assert len(caplog.records) == 1
    assert "PIPER_WARMUP_TIMEOUT_SECONDS='soon'" in caplog.records[0].getMessage()


def test_an_oversized_warm_up_limit_is_capped_and_joinable(caplog):
    """Thread.join() overflows above threading.TIMEOUT_MAX; the start must not crash."""
    for huge in ("1e10", "99999999999"):
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="piper_server"):
            value = server.warmup_timeout_from_env({"PIPER_WARMUP_TIMEOUT_SECONDS": huge})
        assert value == threading.TIMEOUT_MAX
        assert len(caplog.records) == 1
        thread = threading.Thread(target=lambda: None)
        thread.start()
        thread.join(value)
        assert not thread.is_alive()


def test_a_hanging_warm_up_gives_up_and_the_server_starts(voice_state, monkeypatch, caplog):
    """A synthesis that never returns is abandoned after the limit; main() goes on serving."""
    release = threading.Event()
    served = []
    # Bounded wait, so the test ends even where no limit exists - and then fails on the time.
    voice_state["on_run"] = lambda: release.wait(10)
    monkeypatch.setattr(flask.Flask, "run", lambda app, *a, **kw: served.append(app))
    monkeypatch.setattr(server.GpuReader, "load", staticmethod(lambda: (None, "none")))
    monkeypatch.setattr(server.piper_voice, "onnxruntime", server.piper_voice.onnxruntime)
    monkeypatch.setenv("PIPER_WARMUP_TIMEOUT_SECONDS", "0.3")
    monkeypatch.setattr(sys, "argv", ["x", *_argv(voice_state)])
    started = time.monotonic()
    try:
        with caplog.at_level(logging.INFO, logger="piper_server"):
            server.main()
        elapsed = time.monotonic() - started
        # Only a daemon thread lets the process exit while the warm-up still hangs.
        warm = [t for t in threading.enumerate() if t.name == "warm-up"]
        assert warm and all(t.daemon for t in warm)
    finally:
        release.set()

    assert elapsed < 5
    assert len(served) == 1
    warnings = [
        r for r in caplog.records if r.name == "piper_server" and r.levelno == logging.WARNING
    ]
    assert [r.getMessage() for r in warnings] == [
        "warm-up synthesis still running after 0.3 s (PIPER_WARMUP_TIMEOUT_SECONDS);"
        " serving without it"
    ]
    values = _sample_values(served[0].test_client().get("/metrics").get_data(as_text=True))
    assert values[("tts_requests_total", ())] == 0
