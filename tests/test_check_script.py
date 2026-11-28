"""The repository gate tools/check.sh and the pre-push hook that runs it.

Tests, ruff and gitleaks read an export of HEAD, never the checkout: there they
would see the artefact store and local files. The tests run in a throwaway venv
of the CPU image's interpreter, installed from the locked wheelhouse of the
store, so the server test imports the real piper package instead of skipping.
The store is verified without network through ARTIFACT_STORE.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "tools" / "check.sh"
HOOK = ROOT / ".githooks" / "pre-push"


def _code_lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]


def test_the_hook_and_the_gate_are_executable():
    assert os.access(HOOK, os.X_OK)
    assert os.access(CHECK, os.X_OK)


def test_the_hook_runs_the_gate():
    assert any("tools/check.sh" in line for line in _code_lines(HOOK))


def test_the_gate_runs_pytest_ruff_the_store_and_both_gitleaks_scans():
    code = "\n".join(_code_lines(CHECK))
    assert 'git -C "$ROOT" archive HEAD' in code
    assert re.search(r'cd "\$EXPORT" && ARTIFACT_STORE="\$STORE" .*\n?.*"\$VENV/bin/python" -m pytest', code)
    assert 'cd "$EXPORT" && ruff check' in code
    assert re.search(r"https_proxy=http://127\.0\.0\.1:9 .*\n?.*HF_HUB_OFFLINE=1", code)
    assert 'fetch.py" verify' in code
    assert re.search(r"gitleaks dir \. --redact", code)
    assert re.search(r"gitleaks git \. --redact", code)


def test_the_test_venv_installs_the_cpu_lock_from_the_store_only():
    """The packages the tests import are the image's: the CPU lock with its
    hashes out of piper-wheels-cp311, never an index."""

    code = "\n".join(_code_lines(CHECK)).replace("\\\n", " ")
    install = re.search(r"uv pip install[^\n]*", code)
    assert install, "the gate installs nothing into its venv"
    words = install.group(0).split()
    assert "--no-index" in words and "--require-hashes" in words
    assert words[words.index("--find-links") + 1] == '"$STORE/python/piper-wheels-cp311"'
    assert words[words.index("-r") + 1] == '"$EXPORT/docker/requirements.txt"'
    assert re.search(r'PY311="\$\(uv python find 3\.11\)"', code)
    assert '"$PY311" -m venv "$VENV"' in code


def test_a_skipped_test_fails_the_gate():
    """A missing prerequisite must fail, never skip: the gate reads the pytest
    summary and stops on any skip."""

    code = "\n".join(_code_lines(CHECK))
    assert re.search(r"grep -[a-zA-Z]*E[a-zA-Z]* '\[0-9\]\+ skipped'", code)


def test_gitleaks_dir_runs_only_inside_the_export():
    lines = [line for line in _code_lines(CHECK) if "gitleaks dir" in line]
    assert lines and all('cd "$EXPORT"' in line for line in lines)


def test_the_cleanup_deletes_only_its_own_export_and_venv(tmp_path):
    """What the EXIT trap removes when the run stops halfway: only folders that
    match the export and venv patterns under TMPDIR, never an empty or foreign path."""

    text = CHECK.read_text(encoding="utf-8")
    function = re.search(r"(?ms)^rm_own\(\) \{\n.*?^\}\n", text).group(0)
    foreign = tmp_path / "keep"
    foreign.mkdir()
    export = tmp_path / "tts-piper-export.abcdefghij"
    venv = tmp_path / "tts-piper-venv.abcdefghij"
    export.mkdir()
    venv.mkdir()
    for path in ("", str(foreign), str(export), str(venv)):
        script = f'TMPROOT="{tmp_path}"\n{function}rm_own "{path}"\n'
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    assert foreign.is_dir()
    assert not export.exists()
    assert not venv.exists()
