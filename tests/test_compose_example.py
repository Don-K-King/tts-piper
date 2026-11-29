"""compose.example.yml: the one-service example a reader copies to start the service.

One service on an internal network: no host port (`/config/max-loaded-voices`
has no authentication), a locally built image, the healthcheck on the route
contract/health.json names, and only variables the image reads - a misspelt
PIPER_* name is silently ignored by the container and would leave the reader
on a default. The tests read files and write nothing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "compose.example.yml"
HEALTH = ROOT / "contract" / "health.json"
READERS = [ROOT / "docker" / "entrypoint.sh", ROOT / "docker" / "piper_server.py"]
DOCKERFILES = [ROOT / "Dockerfile.gpu", ROOT / "Dockerfile.cpu"]


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def _service() -> dict:
    services = _compose()["services"]
    assert len(services) == 1, sorted(services)
    return next(iter(services.values()))


def _variables_the_image_reads() -> set[str]:
    """Every PIPER_* name the start script or the start module reads, plus the
    names the Dockerfiles set for the runtime (offline switches, NVIDIA)."""

    names: set[str] = set()
    for path in READERS:
        names |= set(re.findall(r"\b(PIPER_[A-Z0-9_]+)\b", path.read_text(encoding="utf-8")))
    for path in DOCKERFILES:
        names |= set(re.findall(r"^\s*(?:ENV\s+)?([A-Z][A-Z0-9_]+)=", path.read_text(encoding="utf-8"), re.MULTILINE))
    return names | {"NVIDIA_VISIBLE_DEVICES", "NVIDIA_DRIVER_CAPABILITIES"}


def test_the_example_runs_exactly_one_service():
    assert len(_compose()["services"]) == 1


def test_the_service_publishes_no_host_port():
    service = _service()
    assert "ports" not in service
    assert "network_mode" not in service


def test_the_network_is_internal():
    networks = _compose()["networks"]
    assert _service()["networks"] == list(networks)
    assert all(spec.get("internal") is True for spec in networks.values())


def test_the_image_is_a_local_build_without_a_registry_host():
    image = _service()["image"]
    first = image.split("/", 1)[0]
    assert "/" not in image or not re.search(r"[.:]", first), image
    assert image.endswith(":local"), image


def test_the_healthcheck_reads_the_contract_route():
    path = json.loads(HEALTH.read_text(encoding="utf-8"))["path"]
    test = " ".join(_service()["healthcheck"]["test"])
    assert f"'{path}'" in test, (path, test)


def test_every_variable_is_one_the_image_reads():
    environment = _service()["environment"]
    assert isinstance(environment, dict)
    assert sorted(set(environment) - _variables_the_image_reads()) == []


def test_the_reader_list_finds_the_known_names():
    """Guards the helper above: an empty or broken scan would pass any name."""

    names = _variables_the_image_reads()
    assert {"PIPER_VOICE", "PIPER_USE_CUDA", "PIPER_MAX_LOADED_VOICES", "HF_HUB_OFFLINE"} <= names
    assert "PIPER_VOCE" not in names


def test_the_container_gains_no_privileges():
    assert "no-new-privileges:true" in _service().get("security_opt", [])
