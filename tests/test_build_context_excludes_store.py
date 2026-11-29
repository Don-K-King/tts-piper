"""The artefact store never enters git or an image build context.

`artifact-store/` holds every voice and wheel the images bake (several GB,
fetched once, never pushed). Git must ignore it, and the Docker build context
must exclude it, or a plain `docker build .` would upload the whole store.
The allow-list re-includes exactly the files the Dockerfiles copy.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DOCKERFILES = (REPO / "Dockerfile.cpu", REPO / "Dockerfile.gpu")


def _check_ignore(root: Path, path: str) -> int:
    return subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-q", path], check=False
    ).returncode


def test_git_ignores_the_store(tmp_path):
    """Judged in a scratch repository holding only this `.gitignore`, so the
    check also runs on a commit export (tools/check.sh), which has no `.git`."""

    if shutil.which("git") is None:
        pytest.fail("git is not installed")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copyfile(REPO / ".gitignore", tmp_path / ".gitignore")
    assert _check_ignore(tmp_path, "artifact-store/x") == 0
    assert _check_ignore(tmp_path, "artifact-store/python/piper-wheels-cp310/a.whl") == 0
    # Anchored: a folder of that name below the root is not the store.
    assert _check_ignore(tmp_path, "docker/artifact-store/x") == 1


def test_the_docker_build_context_excludes_the_store():
    """.dockerignore here is an allow-list (`*`, then `!` lines): the store line
    must come after every `!` line, or a later re-include could let it back in."""

    lines = [
        line.strip()
        for line in (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert "artifact-store" in lines
    last_include = max((i for i, line in enumerate(lines) if line.startswith("!")), default=-1)
    assert lines.index("artifact-store") > last_include


def _context_sources() -> set[str]:
    """Sources of every COPY/ADD that reads the repository context; a named
    context (`--from=`) is not this repository."""

    sources: set[str] = set()
    for dockerfile in DOCKERFILES:
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            words = line.split()
            if not words or words[0] not in ("COPY", "ADD"):
                continue
            if any(word.startswith("--from=") for word in words):
                continue
            sources.update(word for word in words[1:-1] if not word.startswith("--"))
    return sources


def test_the_allow_list_re_includes_exactly_what_the_dockerfiles_copy():
    """A `!` line no COPY reads widens the context for nothing; a COPY source
    without its `!` line fails the build."""

    includes = {
        line.strip()[1:]
        for line in (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("!")
    }
    sources = _context_sources()
    assert sources, "no COPY from the repository context found"
    assert includes == sources
