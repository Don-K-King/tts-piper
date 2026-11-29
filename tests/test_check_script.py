"""The repository gate tools/check.sh and the pre-push hook that runs it.

Tests, ruff and gitleaks read an export of HEAD, never the checkout: there they
would see the artefact store and local files. The tests run in a throwaway venv
of the CPU image's interpreter, installed from the locked wheelhouse of the
store, so the server test imports the real piper package instead of skipping.
The store is verified without network through ARTIFACT_STORE. The store never
leaves the build host: only on a GitHub runner without one does the gate install
the same hash lock from the package index and skip the verify.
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


def test_the_test_venv_installs_the_cpu_lock_from_the_store():
    """The packages the tests import are the image's: the CPU lock with its
    hashes out of piper-wheels-cp311. The first install line is the store's."""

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


def _function(name: str) -> str:
    text = CHECK.read_text(encoding="utf-8")
    return re.search(rf"(?ms)^{name}\(\) \{{\n.*?^\}}\n", text).group(0)


def _store_mode(tmp_path: Path, store: Path, github_actions: str | None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
    if github_actions is not None:
        env["GITHUB_ACTIONS"] = github_actions
    script = f'set -euo pipefail\nSTORE="{store}"\n{_function("store_mode")}MODE="$(store_mode)"\necho "$MODE"\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, check=False)


def test_a_present_store_is_used_everywhere(tmp_path):
    store = tmp_path / "artifact-store"
    store.mkdir()
    for value in (None, "true"):
        done = _store_mode(tmp_path, store, value)
        assert (done.returncode, done.stdout) == (0, "store\n"), (value, done.stderr)


def test_a_missing_store_stops_the_gate_outside_ci(tmp_path):
    for value in (None, "", "false", "1"):
        done = _store_mode(tmp_path, tmp_path / "absent", value)
        assert done.returncode == 2, (value, done.stdout, done.stderr)
        assert done.stdout == ""
        assert "artefact store missing" in done.stderr


def test_only_a_github_runner_without_a_store_installs_from_the_index(tmp_path):
    done = _store_mode(tmp_path, tmp_path / "absent", "true")
    assert (done.returncode, done.stdout) == (0, "index\n"), done.stderr


def test_the_index_install_keeps_the_hashes_and_the_lock_and_is_the_only_other_branch():
    """No --no-index there, but still --require-hashes on the same lock; the
    store install is taken whenever the mode is store."""

    code = "\n".join(_code_lines(CHECK)).replace("\\\n", " ")
    installs = re.findall(r"uv pip install[^\n]*requirements\.txt\"", code)
    assert len(installs) == 2, installs
    store, index = installs
    assert "--no-index" in store.split() and "--no-index" not in index.split()
    for line in installs:
        assert "--require-hashes" in line.split()
        assert line.split()[-1] == '"$EXPORT/docker/requirements.txt"'
    assert re.search(r'if \[ "\$MODE" = store \]; then\n\s*VIRTUAL_ENV="\$VENV" uv pip install --quiet --no-index', code)


def test_the_verify_is_skipped_only_in_index_mode():
    code = "\n".join(_code_lines(CHECK)).replace("\\\n", " ")
    block = re.search(r'(?ms)^echo "== artefact store, offline"\n(.*?)^echo "== gitleaks', code).group(1)
    assert block.lstrip().startswith('if [ "$MODE" = store ]; then')
    assert block.index('fetch.py" verify') < block.index("verify skipped")


def test_the_store_mode_is_decided_before_any_work():
    code = "\n".join(_code_lines(CHECK))
    assert code.index('MODE="$(store_mode)"') < code.index('EXPORT="$(mktemp')
