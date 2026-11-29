"""The tools CI installs are pinned: gitleaks by version and SHA-256, ruff and uv by version.

The pins are declared once in the `env` of the job `check` in tests.yml; the
gitleaks archive is verified with `sha256sum -c` before it is extracted. uv
installs python 3.11 (the CPU image's interpreter) on the runner; tools/check.sh
then installs the service's hash lock docker/requirements.txt with
--require-hashes. Values were looked up at the source on TOOLS_RESOLVED:
gitleaks from `gh api repos/gitleaks/gitleaks/releases/latest` and that
release's gitleaks_<version>_checksums.txt, ruff and uv from PyPI. Watchers:
this calendar clock (183 days, as for the action pins) and the CI step that
warns when a newer gitleaks release exists. Re-pin: update the job env and
TOOL_PINS + TOOLS_RESOLVED together. The tests read files and write nothing.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"

TOOL_PINS = {
    "GITLEAKS_VERSION": "8.30.1",
    "GITLEAKS_SHA256": "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    "RUFF_VERSION": "0.17.6",
    "UV_VERSION": "0.13.10",
}
TOOLS_RESOLVED = date(2026, 11, 29)
PIN_MAX_AGE_DAYS = 183

ENV_LINE = re.compile(r'^      (?P<key>[A-Z0-9_]+): "(?P<value>[^"]*)"$')
TOOLS_STEP = "Install ruff, uv and python 3.11"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _job_env(text: str) -> dict[str, str]:
    """The `env:` mapping directly under the job `check` (4-space indent)."""

    lines = text.splitlines()
    start = lines.index("    env:")
    env = {}
    for line in lines[start + 1 :]:
        m = ENV_LINE.match(line)
        if not m:
            break
        env[m["key"]] = m["value"]
    return env


def _steps(text: str) -> list[str]:
    body = text.split("    steps:\n", 1)[1]
    return ["- " + chunk for chunk in re.split(r"(?m)^      - ", body) if chunk.strip()]


def _step(text: str, name: str) -> str:
    found = [s for s in _steps(text) if f"name: {name}\n" in s]
    assert len(found) == 1, name
    return found[0]


def _names(text: str) -> list[str]:
    return [re.search(r"name: (.*)", s)[1] for s in _steps(text) if "name: " in s]


def _pins_fresh(today: date) -> bool:
    age = (today - TOOLS_RESOLVED).days
    return -1 <= age <= PIN_MAX_AGE_DAYS


def test_the_job_env_declares_exactly_the_recorded_pins():
    assert _job_env(_text()) == TOOL_PINS


def test_no_version_is_typed_outside_the_job_env():
    text = _text()
    for value in TOOL_PINS.values():
        assert text.count(value) == 1, value


def test_the_gitleaks_download_is_verified_before_it_is_extracted():
    run = _step(_text(), "Install gitleaks")
    assert "gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" in run
    assert "releases/download/v${GITLEAKS_VERSION}/" in run
    assert "${GITLEAKS_SHA256}" in run
    assert run.index("sha256sum -c") < run.index("tar -x")


def test_ruff_and_uv_are_installed_at_their_pins_and_uv_brings_python_3_11():
    run = _step(_text(), TOOLS_STEP)
    assert '"ruff==$RUFF_VERSION"' in run
    assert '"uv==$UV_VERSION"' in run
    assert re.search(r'uv"? python install 3\.11\n', run)


def test_the_service_lock_is_left_to_the_gate():
    """tools/check.sh installs docker/requirements.txt with its hashes; a second
    install in the workflow would test a set the gate never sees."""

    assert "requirements.txt" not in _text()


def test_the_newer_release_notice_never_fails_the_run():
    step = _step(_text(), "Notice - newer gitleaks release")
    run = step.split("run: |\n", 1)[1]
    commands = [line.strip() for line in run.splitlines() if line.strip()]
    assert commands[0] == "set +e"
    assert commands[-1] == "exit 0"
    assert "releases/latest" in run
    assert "::warning::" in run
    assert "::notice::" in run
    assert "GH_TOKEN: ${{ github.token }}" in step


def test_the_gate_is_the_last_step_and_runs_after_both_installs():
    names = _names(_text())
    assert names[-1] == "Repository gate"
    assert _step(_text(), "Repository gate").rstrip().endswith("run: tools/check.sh")
    assert names.index("Install gitleaks") < names.index("Repository gate")
    assert names.index(TOOLS_STEP) < names.index("Repository gate")


def test_the_checkout_fetches_the_whole_history_for_gitleaks_git():
    assert re.search(r"uses: actions/checkout@[0-9a-f]{40} # v[\d.]+\n\s+with:\n\s+.*\n?\s*fetch-depth: 0", _text())


def test_no_run_line_expands_an_expression():
    """`${{ }}` inside run: is pasted into the shell before it runs."""

    runs = [s.split("run: ", 1)[1] for s in _steps(_text()) if "run: " in s]
    assert [r for r in runs if "${{" in r] == []


def test_the_tool_pins_are_not_older_than_the_clock_allows():
    age = (date.today() - TOOLS_RESOLVED).days
    assert _pins_fresh(date.today()), (
        f"tool pins resolved {TOOLS_RESOLVED} ({age} days ago, limit {PIN_MAX_AGE_DAYS}):"
        " look up gitleaks, ruff and uv at their source, update the job env and TOOL_PINS + TOOLS_RESOLVED"
    )


@pytest.mark.parametrize(
    "offset, fresh",
    [(-2, False), (-1, True), (0, True), (PIN_MAX_AGE_DAYS, True), (PIN_MAX_AGE_DAYS + 1, False)],
)
def test_the_clock_allows_one_day_behind_and_no_more(offset, fresh):
    assert _pins_fresh(TOOLS_RESOLVED + timedelta(days=offset)) is fresh
