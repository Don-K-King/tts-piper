"""The images install their Python packages from hashed locks out of the artefact store.

Neither image reaches PyPI: every ``pip install`` reads a hashed lock from
docker/ with ``--no-index`` against the piper-wheels context, one wheel per
locked package (tools/artifact-store/lock-piper.sh compiles the locks).
tests/test_python_locks.py checks the wheelhouse against these locks; this file
checks the Dockerfiles and the locks themselves. Dependency-free: pytest only.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Dockerfile -> the locks it installs, in order.
DOCKERFILE_LOCKS = {
    "Dockerfile.gpu": ["/tmp/requirements.txt", "/tmp/requirements-gpu.txt"],
    "Dockerfile.cpu": ["/tmp/requirements.txt"],
}
LOCKS = ("docker/requirements.txt", "docker/requirements-gpu.txt")


def _instructions(text: str) -> list[str]:
    joined, current = [], ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#") or (not current and not line):
            continue
        if line.endswith("\\"):
            current += line[:-1] + " "
            continue
        joined.append(current + line)
        current = ""
    return joined


def _pins(lock: str) -> dict[str, list[str]]:
    pins: dict[str, list[str]] = {}
    for line in (ROOT / lock).read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", line)
        if match:
            pins.setdefault(match.group(1).lower(), []).append(match.group(2))
    return pins


@pytest.mark.parametrize("dockerfile", sorted(DOCKERFILE_LOCKS))
def test_every_pip_install_reads_a_lock_out_of_the_wheelhouse(dockerfile):
    text = (ROOT / dockerfile).read_text(encoding="utf-8")
    assert re.search(r"(?m)^FROM scratch AS piper-wheels\s*$", text)
    installs = [i for i in _instructions(text) if "pip install" in i]
    assert len(installs) == 1, installs
    (instruction,) = installs
    assert instruction.startswith("RUN --mount=type=bind,from=piper-wheels,target=/wheels "), instruction
    locks = []
    for command in re.findall(r"pip install\s+(.*?)(?=&&|;|$)", instruction):
        words = command.split()
        assert words[:6] == ["--no-cache-dir", "--no-index", "--find-links", "/wheels", "--require-hashes", "-r"], command
        assert len(words) == 7, command
        locks.append(words[6])
    assert locks == DOCKERFILE_LOCKS[dockerfile]
    assert "ARG PIPER_TTS_VERSION" not in text and "ARG NUMPY_VERSION" not in text


@pytest.mark.parametrize("lock", LOCKS)
def test_every_lock_entry_is_pinned_and_hashed(lock):
    text = (ROOT / lock).read_text(encoding="utf-8")
    entries = re.split(r"\n(?=[A-Za-z0-9])", text.split("\n", 2)[2].strip())
    assert len(entries) >= 2, lock
    for entry in entries:
        requirement = entry.splitlines()[0]
        assert re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*==\S+", requirement), requirement
        assert "--hash=sha256:" in entry, requirement
        assert "://" not in requirement and " @ " not in requirement, requirement


def test_the_locks_hold_the_releases_the_images_are_tuned_to():
    base, gpu = _pins("docker/requirements.txt"), _pins("docker/requirements-gpu.txt")

    assert base["piper-tts"] == ["1.3.0"] and base["numpy"] == ["1.26.4"]
    assert gpu["onnxruntime-gpu"] == ["1.23.2"]
    assert gpu["nvidia-ml-py"] == ["12.570.86"]
    # The GPU lock is compiled under the base lock: a shared package never moves.
    moved = {name: (base[name], versions) for name, versions in gpu.items() if name in base and not set(versions) & set(base[name])}
    assert moved == {}
    assert "onnxruntime" not in gpu
