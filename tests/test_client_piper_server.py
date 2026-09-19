"""docker/client_piper_server.py against the real piper-tts[http] package.

Only the voice is stubbed: PiperVoice.load returns a real PiperVoice whose onnxruntime session is
a fake that yields 0.5 s of silence per sentence, so the package's own view, phonemizer (text
phonemes, no espeak) and WAV writer run unchanged. No network, no GPU, no model download.
"""

import importlib.util
import io
import json
import logging
import os
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

piper_http_server = pytest.importorskip("piper.http_server")

import flask  # noqa: E402
import numpy as np  # noqa: E402
from piper import PiperVoice  # noqa: E402
from piper.config import PiperConfig  # noqa: E402
from prometheus_client.parser import text_string_to_metric_families  # noqa: E402

WRAPPER_PATH = Path(__file__).resolve().parents[1] / "docker" / "client_piper_server.py"
# The contract lives in the client repository; another checkout points here via the variable.
CONTRACT_FIXTURE = Path(
    os.environ.get(
        "CLIENT_PIPER_METRICS_FIXTURE",
        "/path/to/piper_metrics.txt",
    )
)

VOICE = "client-test-voice"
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


def _load_wrapper():
    spec = importlib.util.spec_from_file_location("client_piper_server", WRAPPER_PATH)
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
    monkeypatch.setattr(sys, "argv", ["/app/client_piper_server.py", *argv])

    assert server.package_shape_problem() is None
    server.main()

    # The package's own app, served with the arguments its main() parsed from the entrypoint.
    assert len(served) == 1
    app, args, kwargs = served[0]
    assert (args, kwargs) == ((), {"host": "127.0.0.1", "port": 5099})
    assert isinstance(app, flask.Flask) and app.import_name == "piper.http_server"
    assert piper_http_server.Flask is flask.Flask
    assert sys.argv == ["/app/client_piper_server.py", *argv]

    response = app.test_client().get("/metrics")
    assert response.status_code == 200
    assert response.content_type.startswith("text/plain; version=0.0.4")
    values = _sample_values(response.get_data(as_text=True))
    assert values[("client_tts_requests_total", ())] == 0
    assert values[("client_tts_gpu_memory_startup_delta_bytes", ())] == 536_870_912
    assert values[("client_gpu_memory_used_bytes", (("uuid", CARD_UUID),))] == nvml.used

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
    with caplog.at_level(logging.INFO, logger="client_piper_server"):
        server.main()
    assert "NVML unavailable" in caplog.text
    names = {name for name, _ in _sample_values(
        served[0][0].test_client().get("/metrics").get_data(as_text=True)
    )}
    assert "client_tts_requests_total" in names
    assert not {n for n in names if n.startswith("client_gpu_") or "startup_delta" in n}


def test_synthesis_call_is_timed_and_counted(voice_state, cgroup_root):
    app, metrics = _instrumented(voice_state, cgroup_root)
    during_synthesis = []
    voice_state["on_run"] = lambda: during_synthesis.append(
        (_value(metrics, "client_tts_inflight"), _value(metrics, "client_tts_queue_depth"))
    )
    client = app.test_client()

    response = client.post("/", data=json.dumps({"text": "hallo welt"}))
    assert response.status_code == 200
    with wave.open(io.BytesIO(response.get_data()), "rb") as wav:
        assert wav.getnframes() / wav.getframerate() == SENTENCE_SECONDS
    assert during_synthesis == [(1.0, 0.0)]
    assert _value(metrics, "client_tts_requests_total") == 1
    assert _value(metrics, "client_tts_errors_total") == 0
    assert _value(metrics, "client_tts_request_seconds_count") == 1
    synthesis = _value(metrics, "client_tts_synthesis_seconds_total")
    assert 0 < synthesis <= _value(metrics, "client_tts_request_seconds_sum")
    assert _value(metrics, "client_tts_audio_seconds_total") == SENTENCE_SECONDS
    assert _value(metrics, "client_tts_gpu_seconds_total") == 0
    assert _value(metrics, "client_tts_inflight") == 0
    assert _value(metrics, "client_tts_queue_depth") == 0

    # The package answers an empty text with 500 before any synthesis.
    response = client.post("/", data=json.dumps({"text": "  "}))
    assert response.status_code == 500
    assert _value(metrics, "client_tts_requests_total") == 2
    assert _value(metrics, "client_tts_errors_total") == 1
    assert _value(metrics, "client_tts_request_seconds_count") == 2
    assert _value(metrics, "client_tts_synthesis_seconds_total") == synthesis
    assert _value(metrics, "client_tts_audio_seconds_total") == SENTENCE_SECONDS
    assert _value(metrics, "client_tts_inflight") == 0
    assert _value(metrics, "client_tts_queue_depth") == 0

    # Synthesis outside a request (the class-level timer is process-wide) counts nothing.
    voice = PiperVoice.load(voice_state["dir"] / f"{VOICE}.onnx")
    assert len(list(voice.synthesize("hallo"))) == 1
    assert _value(metrics, "client_tts_synthesis_seconds_total") == synthesis

    # A voice whose onnxruntime session runs on CUDA books its synthesis time as GPU time too.
    voice_state["providers"] = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    voice_state["on_run"] = None
    gpu_app, gpu_metrics = _instrumented(voice_state, cgroup_root)
    assert gpu_app.test_client().post("/", data=json.dumps({"text": "hallo"})).status_code == 200
    gpu_seconds = _value(gpu_metrics, "client_tts_gpu_seconds_total")
    assert gpu_seconds > 0
    assert gpu_seconds == _value(gpu_metrics, "client_tts_synthesis_seconds_total")


def test_original_routes_unchanged(voice_state, cgroup_root):
    plain, _, _ = server.capture_package_app(_argv(voice_state))
    wrapped, _ = _instrumented(voice_state, cgroup_root)

    metrics_rule = ("/metrics", ("GET", "HEAD", "OPTIONS"), "client_metrics")
    assert _rules(wrapped) - _rules(plain) == {metrics_rule}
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


def test_names_match_backend_contract(voice_state, cgroup_root):
    if not CONTRACT_FIXTURE.is_file():
        pytest.skip(f"no contract fixture at {CONTRACT_FIXTURE}; set CLIENT_PIPER_METRICS_FIXTURE")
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
    client = {name: kind for name, kind in served.items() if name.startswith("client_")}
    assert required <= set(client)
    assert set(client) <= set(contract)
    assert set(client) == set(contract), "the GPU case serves every family, optional included"
    assert client == {name: contract[name][0] for name in client}

    # CPU image: the required families stay, the nvml ones are absent.
    app, _ = _instrumented(voice_state, cgroup_root)
    served = _families(app.test_client().get("/metrics").get_data(as_text=True))
    client = {name for name in served if name.startswith("client_")}
    assert required <= client
    assert not client & nvml_only
