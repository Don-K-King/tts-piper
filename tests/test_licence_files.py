"""LICENSE, LICENSES/MIT-upstream.txt, NOTICE.md and UPSTREAM.md: present, exact and in step with the pins.

The repository is GPL-3.0-or-later: the service runs piper-tts, which is
GPL-3.0-or-later and bundles espeak-ng. The fork's upstream rhasspy/piper is
MIT; its licence text stays verbatim in LICENSES/MIT-upstream.txt for the files
carried from it. Both licence checks are checksums, not keyword searches: a
shortened or edited text would pass a keyword test, and a pushed licence cannot
be taken back. SPDX_GPL3_OR_LATER_SHA256 is the sha256 of
`text/GPL-3.0-or-later.txt` in spdx/license-list-data tag v3.29.0 (commit
31ba1a50e5397e00a304dbadc76531740e89ee48); UPSTREAM_MIT_SHA256 the sha256 of
`LICENSE.md` of rhasspy/piper at UPSTREAM_FORK_COMMIT. Stdlib only; the tests
read files and write nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LICENSE = ROOT / "LICENSE"
LICENSES = ROOT / "LICENSES"
UPSTREAM_MIT = LICENSES / "MIT-upstream.txt"
NOTICE = ROOT / "NOTICE.md"
UPSTREAM = ROOT / "UPSTREAM.md"
MANIFEST = ROOT / "tools" / "artifact-store" / "manifest.json"
REQUIREMENTS_IN = ROOT / "docker" / "requirements.in"

SPDX_GPL3_OR_LATER_SHA256 = "fb981668c18a279e285fc4d83fba1e836cc84dd4daa73c9697d3cfd2d8aca6e0"
UPSTREAM_MIT_SHA256 = "4cd71dece7037f1d6d93cce7570c57ab75ea9ac566fd4990be2f3ab08d15b47f"
UPSTREAM_FORK_COMMIT = "73c04d81d5590ecc46e522de3601ce7fb29fc2be"
UPSTREAM_MIT_HOLDER = "Copyright (c) 2022 Michael Hansen"
HOLDER = "the tts-piper authors"
SPDX_ID = "GPL-3.0-or-later"

COMMIT = re.compile(r"`([0-9a-f]{40})`")
CARRIED_HEADING = "## Files carried from the fork's upstream"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _carried_files() -> list[str]:
    """The paths UPSTREAM.md lists as taken unchanged from the fork's upstream."""

    text = UPSTREAM.read_text(encoding="utf-8")
    assert CARRIED_HEADING in text, f"UPSTREAM.md has no section {CARRIED_HEADING!r}"
    section = text.split(CARRIED_HEADING, 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^- `([^`]+)`", section, re.MULTILINE)


def _model_items() -> list[dict]:
    items = json.loads(MANIFEST.read_text(encoding="utf-8"))["items"]
    return [i for i in items if i["source"].startswith("https://huggingface.co/")]


def _pinned_version(package: str) -> str:
    for line in REQUIREMENTS_IN.read_text(encoding="utf-8").splitlines():
        m = re.match(rf"^{re.escape(package)}(?:\[[^\]]*\])?==(\S+)$", line.strip())
        if m:
            return m[1]
    raise AssertionError(f"{package} is not pinned in {REQUIREMENTS_IN.name}")


@pytest.mark.parametrize("path", [LICENSE, UPSTREAM_MIT, NOTICE, UPSTREAM], ids=lambda p: p.name)
def test_the_four_files_are_there(path):
    assert path.is_file()


def test_the_licence_is_the_spdx_gpl3_or_later_text():
    assert _sha256(LICENSE.read_text(encoding="utf-8")) == SPDX_GPL3_OR_LATER_SHA256


def test_the_upstream_mit_text_is_the_one_of_the_fork_point():
    text = UPSTREAM_MIT.read_text(encoding="utf-8")
    assert _sha256(text) == UPSTREAM_MIT_SHA256
    assert UPSTREAM_MIT_HOLDER in text


MUTATIONS = [
    lambda t: t.replace("WITHOUT", "WITH", 1),
    lambda t: t.rsplit("\n\n", 1)[0] + "\n",
    lambda t: t.replace("\n", "\r\n"),
    lambda t: t.rstrip("\n"),
    lambda t: "SPDX-License-Identifier: MIT\n\n" + t,
    lambda t: t + "\n",
]
MUTATION_IDS = ["edited", "shortened", "crlf", "no-final-newline", "header-added", "trailing-line"]


@pytest.mark.parametrize("mutate", MUTATIONS, ids=MUTATION_IDS)
@pytest.mark.parametrize(
    "path, sha256",
    [(LICENSE, SPDX_GPL3_OR_LATER_SHA256), (UPSTREAM_MIT, UPSTREAM_MIT_SHA256)],
    ids=["LICENSE", "MIT-upstream"],
)
def test_the_checksum_refuses_a_changed_text(path, sha256, mutate):
    text = path.read_text(encoding="utf-8")
    assert mutate(text) != text
    assert _sha256(mutate(text)) != sha256


def test_no_second_licence_file_competes_with_licence():
    """A root LICENSE.md with the MIT text would make the repository read as MIT."""

    root = sorted(
        p.name for p in ROOT.iterdir() if re.match(r"(?i)^(licen[cs]e|copying)(\.|$)", p.name) and p.is_file()
    )
    assert root == ["LICENSE"]
    assert sorted(p.name for p in LICENSES.iterdir()) == ["MIT-upstream.txt"]


def test_the_notice_names_holder_licence_and_the_upstream_mit_part():
    text = NOTICE.read_text(encoding="utf-8")
    for needle in (HOLDER, SPDX_ID, "`LICENSE`", UPSTREAM_MIT_HOLDER, "`LICENSES/MIT-upstream.txt`"):
        assert needle in text, needle


def test_the_notice_names_every_baked_model_item_with_its_pinned_revision():
    """A re-pin of the voices in the manifest must reach the notice in the same change."""

    text = NOTICE.read_text(encoding="utf-8")
    missing = [
        f"{i['source']}@{i['revision']}"
        for i in _model_items()
        if i["source"].removeprefix("https://huggingface.co/") not in text or i["revision"] not in text
    ]
    assert _model_items() and missing == []


def test_the_notice_carries_no_provenance_remark_and_no_voice_file():
    """Where a file came from privately is kept out of the repository."""

    text = NOTICE.read_text(encoding="utf-8").lower()
    assert re.search(r"provenance|ungeklärt|unclear", text) is None
    assert re.search(r"\.(wav|onnx)\b", text) is None


def test_upstream_names_the_fork_point_and_a_full_commit_per_upstream():
    commits = COMMIT.findall(UPSTREAM.read_text(encoding="utf-8"))
    assert UPSTREAM_FORK_COMMIT in commits
    assert len(set(commits)) >= 2


def test_upstream_names_the_piper_tts_release_the_images_pin():
    """UPSTREAM.md and docker/requirements.in move together."""

    version = _pinned_version("piper-tts")
    assert f"`v{version}`" in UPSTREAM.read_text(encoding="utf-8")


def test_every_file_upstream_lists_as_carried_is_in_the_tree():
    carried = _carried_files()
    assert carried, "UPSTREAM.md lists no carried file"
    assert [p for p in carried if not (ROOT / p).is_file()] == []
