"""The image bakes its voices from the artefact store and never downloads.

The bake step's shell is lifted out of each Dockerfile and run against a
temporary store, so the test proves the script itself, not only its wording.
Dependency-free: pytest and bash.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILES = (ROOT / "Dockerfile.gpu", ROOT / "Dockerfile.cpu")


def _bake_script(dockerfile: Path) -> str:
    text = dockerfile.read_text(encoding="utf-8")
    match = re.search(
        r"RUN --mount=type=bind,from=piper-voices,target=/store/voices /bin/bash -c '(.*?)'\n",
        text,
        re.S,
    )
    assert match, f"{dockerfile.name}: no voice bake from the piper-voices context"
    return match.group(1).replace("\\\n", "\n")


def _run(dockerfile: Path, tmp_path: Path, baked: str, store_voices: list[str], manifest: list[str]):
    store = tmp_path / "store"
    target = tmp_path / "baked"
    store.mkdir()
    target.mkdir()
    for voice in store_voices:
        (store / f"{voice}.onnx").write_bytes(b"onnx")
        (store / f"{voice}.onnx.json").write_text("{}", encoding="utf-8")
    required = tmp_path / "required-voices.txt"
    required.write_text("# comment\n" + "\n".join(manifest) + "\n", encoding="utf-8")
    script = (
        _bake_script(dockerfile)
        .replace("/store/voices", str(store))
        .replace("/opt/baked-voices", str(target))
        .replace("/app/required-voices.txt", str(required))
        .replace("chown -R appuser:appuser", "true")
    )
    done = subprocess.run(
        ["bash", "-c", script],
        env={"PATH": "/usr/bin:/bin", "BAKED_VOICES": baked},
        capture_output=True,
        text=True,
    )
    return done, sorted(p.name for p in target.iterdir())


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_the_build_never_downloads_a_voice(dockerfile):
    text = dockerfile.read_text(encoding="utf-8")
    assert "huggingface.co" not in text
    assert "manage_voices.py seed" not in text
    assert "id=hf_token" not in text
    assert "FROM scratch AS piper-voices" in text


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_the_image_sets_every_offline_and_no_telemetry_switch(dockerfile):
    text = dockerfile.read_text(encoding="utf-8")
    for switch in (
        "HF_HUB_OFFLINE=1",
        "TRANSFORMERS_OFFLINE=1",
        "HF_DATASETS_OFFLINE=1",
        "HF_HUB_DISABLE_TELEMETRY=1",
        "DO_NOT_TRACK=1",
    ):
        assert switch in text, switch


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_all_copies_every_manifest_voice_from_the_store(dockerfile, tmp_path):
    done, baked = _run(dockerfile, tmp_path, "all", ["a_A-x-medium", "b_B-y-high", "c_C-z-medium"], ["a_A-x-medium", "b_B-y-high"])
    assert done.returncode == 0, done.stderr
    assert baked == ["a_A-x-medium.onnx", "a_A-x-medium.onnx.json", "b_B-y-high.onnx", "b_B-y-high.onnx.json"]


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_an_explicit_subset_copies_only_those_voices(dockerfile, tmp_path):
    done, baked = _run(dockerfile, tmp_path, "b_B-y-high", ["a_A-x-medium", "b_B-y-high"], ["a_A-x-medium"])
    assert done.returncode == 0, done.stderr
    assert baked == ["b_B-y-high.onnx", "b_B-y-high.onnx.json"]


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_a_voice_missing_from_the_store_fails_the_build_by_name(dockerfile, tmp_path):
    done, _ = _run(dockerfile, tmp_path, "all", [], ["a_A-x-medium"])
    assert done.returncode != 0
    assert "a_A-x-medium.onnx is not in the piper-voices context" in done.stderr


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_the_voice_list_comes_from_the_piper_voice_list_context(dockerfile):
    """The list of voices to bake is not part of this repository: the build
    passes it as the named context piper-voice-list (one file voices.txt). The
    empty scratch stage stands in without it, so such a build fails at the COPY
    naming voices.txt instead of pulling an image."""

    text = dockerfile.read_text(encoding="utf-8")
    assert "FROM scratch AS piper-voice-list" in text
    copies = [line for line in text.splitlines() if line.startswith("COPY") and "required-voices.txt" in line]
    assert copies == ["COPY --from=piper-voice-list voices.txt /app/required-voices.txt"]
    assert re.search(r"(?m)^\s*PIPER_REQUIRED_VOICES_MANIFEST=/app/required-voices.txt\b", text)


def test_the_voice_list_is_not_in_this_repository():
    assert not (ROOT / "docker" / "required-voices.txt").exists()
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!docker/required-voices.txt" not in lines


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_build_errors_name_the_context_not_who_fills_it(dockerfile):
    """A failing build names the named context it lacks; which tool or build
    system fills that context is not this repository's business."""

    errors = [line for line in dockerfile.read_text(encoding="utf-8").splitlines() if "ERROR" in line]
    assert errors, f"{dockerfile.name}: no build error text found"
    for line in errors:
        assert re.search(r"\bpiper-(voices|wheels)\b", line), line
        assert not re.search(r"\.sh\b|\.py\b|manifest\.json|deployment/", line), line
