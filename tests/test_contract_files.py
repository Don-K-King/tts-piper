"""The service contract under contract/: what the build host's contract check verifies.

http.json (routes with status and answer fields), health.json (health route),
metrics.txt (metric families) and baked.json (what the image must carry) are the
sources the build host judges a built image by. These cases hold them to the start
module, the Dockerfiles and the store manifest of this commit, so a contract
cannot promise what the service does not answer, and http.md stays the rendering
of http.json. The app is the real piper.http_server app composed as the start
module's main() composes it; only the voice load is stubbed (tmp_path voice,
silent fake session): no network, no model.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import piper.http_server as piper_http_server
import pytest
from piper import PiperVoice
from piper.config import PiperConfig

REPO = Path(__file__).resolve().parents[1]
CONTRACT = REPO / "contract"
RENDER = REPO / "tools" / "render-contract.py"
MANIFEST = REPO / "tools" / "artifact-store" / "manifest.json"
START_MODULE = REPO / "docker" / "client_piper_server.py"
DOCKERFILES = ("Dockerfile.cpu", "Dockerfile.gpu")
VOICE = "contract-test-voice"
VOICE_CONFIG = {
    "num_symbols": 32,
    "num_speakers": 1,
    "audio": {"sample_rate": 16000},
    "espeak": {"voice": "de"},
    "phoneme_type": "text",
    "phoneme_id_map": {c: [i] for i, c in enumerate("^_$ abcdefghijklmnopqrstuvwxyz.")},
}


def _json(name: str) -> dict:
    return json.loads((CONTRACT / name).read_text(encoding="utf-8"))


def _load_start_module():
    spec = importlib.util.spec_from_file_location("piper_start_module_for_contract", START_MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _SilentSession:
    def get_providers(self):
        return ["CPUExecutionProvider"]

    def run(self, output_names, inputs):
        return [np.zeros((1, 1, 8000), dtype=np.float32)]


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The app main() serves: package app, internet routes closed, instrumented."""

    (tmp_path / f"{VOICE}.onnx").write_bytes(b"")
    (tmp_path / f"{VOICE}.onnx.json").write_text(json.dumps(VOICE_CONFIG), encoding="utf-8")

    def fake_load(model_path, config_path=None, use_cuda=False, espeak_data_dir=None):
        config = json.loads(Path(f"{model_path}.json").read_text(encoding="utf-8"))
        return PiperVoice(session=_SilentSession(), config=PiperConfig.from_dict(config))

    monkeypatch.setattr(PiperVoice, "load", staticmethod(fake_load))
    # The start module patches process-wide state (the class-level synthesis timer,
    # the package's network helpers); re-set here so teardown restores it and the
    # server tests, which load their own module instance, see an untouched package.
    monkeypatch.setattr(PiperVoice, "synthesize", PiperVoice.synthesize)
    for name in ("urlopen", "download_voice"):
        if hasattr(piper_http_server, name):
            monkeypatch.setattr(piper_http_server, name, getattr(piper_http_server, name))
    server = _load_start_module()
    server.disable_package_internet()
    app, _, _ = server.capture_package_app(["--model", VOICE, "--data-dir", str(tmp_path)])
    server.close_internet_routes(app)
    server.instrument(app, server.PiperMetrics(cgroup_root=tmp_path / "no-cgroup", nvml=None))
    return app.test_client()


def _answer_fields(response) -> set[str]:
    document = response.get_json(silent=True)
    if isinstance(document, list):
        document = document[0] if document else {}
    return set(document or {})


def test_every_contract_file_is_present():
    for name in ("http.json", "http.md", "health.json", "metrics.txt", "baked.json"):
        assert (CONTRACT / name).is_file(), f"contract/{name} is missing"


def test_the_port_is_the_one_the_images_listen_on():
    port = _json("http.json")["port"]
    assert isinstance(port, int)
    for name in DOCKERFILES:
        assert re.search(rf"(?m)^\s*PIPER_PORT={port}\b", (REPO / name).read_text(encoding="utf-8")), name
        assert re.search(rf"(?m)^EXPOSE {port}$", (REPO / name).read_text(encoding="utf-8")), name


def test_every_route_answers_with_the_declared_status_and_fields(client):
    """Requested as the build host requests them: a JSON body where one is given."""

    routes = _json("http.json")["routes"]
    assert routes, "http.json lists no routes"
    for route in routes:
        method = route.get("method", "GET")
        body = route.get("body")
        response = client.open(route["path"], method=method, json=body)
        assert response.status_code == route.get("status", 200), (route, response.get_data()[:200])
        fields = route.get("fields", [])
        if fields:
            assert set(fields) <= _answer_fields(response), (route, response.get_data()[:200])


def test_the_health_route_answers_200_with_its_fields(client):
    health = _json("health.json")
    response = client.get(health["path"])
    assert response.status_code == 200
    assert set(health.get("fields", [])) <= _answer_fields(response)
    assert client.get(health["metrics_path"]).status_code == 200


def test_the_health_route_is_the_one_the_deployment_healthcheck_reads():
    """The compose healthcheck of every known deployment block reads /voices."""

    assert _json("health.json")["path"] == "/voices"


def test_the_metrics_contract_names_its_families_on_type_lines():
    """The build host reads family names from `# TYPE` lines only when there are any."""

    families = re.findall(r"(?m)^# TYPE (\S+) \S+$", (CONTRACT / "metrics.txt").read_text(encoding="utf-8"))
    assert len(families) == len(set(families)) >= 10


def _copied_files(name: str) -> dict[str, Path]:
    """Container path -> repository file, for every plain `COPY <file>... <dest>`
    of one Dockerfile (WORKDIR /app)."""

    copied: dict[str, Path] = {}
    for line in (REPO / name).read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts[:1] != ["COPY"] or any(p.startswith("--") for p in parts[1:]):
            continue
        *sources, dest = parts[1:]
        for source in sources:
            if (REPO / source).is_file():
                target = dest if dest.startswith("/") else f"/app/{dest.removeprefix('./')}"
                if target.endswith("/"):
                    target += Path(source).name
                copied[target] = REPO / source
    return copied


def _startup_voice() -> str:
    voices = set()
    for name in DOCKERFILES:
        voices |= set(re.findall(r"(?m)^\s*(?:ENV\s+)?PIPER_VOICE=(\S+)", (REPO / name).read_text(encoding="utf-8")))
    (voice,) = voices
    return voice


def test_every_baked_entry_is_checkable_and_true_for_this_commit():
    """A file entry holds for both images: copied by each Dockerfile with that
    sha256, or a voice file of the startup voice with the sha256 the store pins."""

    entries = _json("baked.json")["entries"]
    assert entries, "baked.json lists nothing"
    copied = [_copied_files(name) for name in DOCKERFILES]
    (voices,) = [i for i in json.loads(MANIFEST.read_text(encoding="utf-8"))["items"] if i["name"] == "piper-voices"]
    pinned = {f"/opt/baked-voices/{e['path']}": e["sha256"] for e in voices["files"]}
    for entry in entries:
        path = entry["path"]
        assert path.startswith("/"), entry
        assert ("sha256" in entry) != ("min_count" in entry), entry
        if "min_count" in entry:
            assert isinstance(entry["min_count"], int) and entry["min_count"] >= 1, entry
        elif path in pinned:
            assert entry["sha256"] == pinned[path], path
        else:
            for files in copied:
                assert path in files, f"{path}: not COPYed by every Dockerfile"
                assert entry["sha256"] == hashlib.sha256(files[path].read_bytes()).hexdigest(), path
    paths = {entry["path"] for entry in entries}
    voice = _startup_voice()
    assert {f"/opt/baked-voices/{voice}.onnx", f"/opt/baked-voices/{voice}.onnx.json"} <= paths
    assert "/opt/baked-voices" in paths


@pytest.mark.parametrize("name", DOCKERFILES)
def test_the_baked_voice_folder_is_the_one_the_dockerfile_bakes_and_serves(name):
    text = (REPO / name).read_text(encoding="utf-8")
    assert "cp \"/store/voices/${f}\" /opt/baked-voices/" in text
    assert re.search(r"(?m)^\s*PIPER_DATA_DIR=/opt/baked-voices\b", text)


def test_http_md_is_the_rendering_of_the_json_files():
    done = subprocess.run(
        [sys.executable, "-I", str(RENDER), "--stdout"], capture_output=True, text=True, check=False, timeout=60
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout == (CONTRACT / "http.md").read_text(encoding="utf-8"), (
        "contract/http.md is stale - run python3 tools/render-contract.py"
    )
