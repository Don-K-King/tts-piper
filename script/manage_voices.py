#!/usr/bin/env python3
"""Seed, sync and verify Piper voice volumes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen


DEFAULT_CATALOG_URL = (
    "https://huggingface.co/rhasspy/piper-voices/raw/main/voices.json"
)
DEFAULT_MANIFEST = Path("/app/required-voices.txt")
SKIP_FILES = {"MODEL_CARD"}


def _hf_token() -> str:
    return os.environ.get("HF_TOKEN", "").strip()


def _open_url(url: str):
    """Open a URL, adding a Hugging Face bearer token when HF_TOKEN is set.

    With an empty/unset HF_TOKEN no header is added, so the request stays a
    byte-identical anonymous request (no spurious 401 against public voices).
    """
    request = Request(url)
    token = _hf_token()
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    return urlopen(request)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--data-dir",
            default="/voices",
            help="Directory with Piper voice files",
        )
        subparser.add_argument(
            "--manifest",
            default=None,
            help="Path to required voices manifest",
        )
        subparser.add_argument(
            "--voice",
            action="append",
            default=[],
            help="Specific voice to include in addition to manifest entries",
        )

    seed = subparsers.add_parser("seed", help="Download all required voices")
    add_common(seed)
    seed.add_argument(
        "--catalog-url",
        default=DEFAULT_CATALOG_URL,
        help="Voices catalog URL",
    )
    seed.add_argument(
        "--force-redownload",
        action="store_true",
        help="Redownload even when local files look valid",
    )

    sync = subparsers.add_parser("sync", help="Alias for seed")
    add_common(sync)
    sync.add_argument(
        "--catalog-url",
        default=DEFAULT_CATALOG_URL,
        help="Voices catalog URL",
    )
    sync.add_argument(
        "--force-redownload",
        action="store_true",
        help="Redownload even when local files look valid",
    )

    verify = subparsers.add_parser("verify", help="Verify required voices")
    add_common(verify)
    verify.add_argument(
        "--catalog-url",
        default=DEFAULT_CATALOG_URL,
        help="Voices catalog URL",
    )
    verify.add_argument(
        "--skip-hash-check",
        action="store_true",
        help="Only verify file presence, not size and md5",
    )

    return parser.parse_args()


def resolve_manifest_path(value: str | None) -> Path:
    if value:
        return Path(value)
    return Path(os.environ.get("PIPER_REQUIRED_VOICES_MANIFEST", str(DEFAULT_MANIFEST)))


def load_manifest(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Manifest not found: {path}")

    voices: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        voices.append(line)
    return voices


def load_catalog(catalog_url: str) -> dict[str, Any]:
    with _open_url(catalog_url) as response:
        return json.load(response)


def expected_files(voice_name: str, catalog: dict[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
    if voice_name not in catalog:
        raise KeyError(f"Voice '{voice_name}' not found in catalog")

    voice_info = catalog[voice_name]
    result: list[tuple[str, dict[str, Any], str]] = []
    for remote_path, file_info in voice_info["files"].items():
        file_name = Path(remote_path).name
        if file_name in SKIP_FILES:
            continue
        result.append((file_name, file_info, remote_path))
    return result


def md5_digest(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def needs_download(path: Path, file_info: dict[str, Any], force_redownload: bool) -> bool:
    if force_redownload or not path.exists():
        return True
    if path.stat().st_size != int(file_info["size_bytes"]):
        return True
    return md5_digest(path) != str(file_info["md5_digest"])


def download_file(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with _open_url(url) as response, target.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)


def resolve_requested_voices(args: argparse.Namespace) -> list[str]:
    requested: list[str] = []
    include_manifest = args.manifest is not None or not args.voice
    if include_manifest:
        manifest_path = resolve_manifest_path(args.manifest)
        if manifest_path.exists():
            requested.extend(load_manifest(manifest_path))
    requested.extend(args.voice)
    deduped = sorted({voice.strip() for voice in requested if voice and voice.strip()})
    if not deduped:
        raise ValueError("No voices requested. Provide a manifest or --voice.")
    return deduped


def run_seed_like(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    catalog = load_catalog(args.catalog_url)
    requested = resolve_requested_voices(args)

    print(f"[voice-manager] syncing {len(requested)} voices into {data_dir}")
    for voice_name in requested:
        for file_name, file_info, remote_path in expected_files(voice_name, catalog):
            target = data_dir / file_name
            if not needs_download(target, file_info, args.force_redownload):
                continue
            url = (
                "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
                f"{quote(remote_path)}?download=true"
            )
            print(f"[voice-manager] downloading {voice_name} -> {file_name}")
            download_file(url, target)
    print("[voice-manager] sync complete")
    return 0


def run_verify(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    requested = resolve_requested_voices(args)
    catalog = None if args.skip_hash_check else load_catalog(args.catalog_url)

    missing: list[str] = []
    invalid: list[str] = []

    for voice_name in requested:
        if catalog is None:
            for file_name in (f"{voice_name}.onnx", f"{voice_name}.onnx.json"):
                if not (data_dir / file_name).exists():
                    missing.append(file_name)
            continue

        for file_name, file_info, _remote_path in expected_files(voice_name, catalog):
            target = data_dir / file_name
            if not target.exists():
                missing.append(file_name)
                continue
            size_ok = target.stat().st_size == int(file_info["size_bytes"])
            hash_ok = md5_digest(target) == str(file_info["md5_digest"])
            if not size_ok or not hash_ok:
                invalid.append(file_name)

    if missing or invalid:
        if missing:
            print("[voice-manager] missing files:", file=sys.stderr)
            for item in missing:
                print(f"  - {item}", file=sys.stderr)
        if invalid:
            print("[voice-manager] invalid files:", file=sys.stderr)
            for item in invalid:
                print(f"  - {item}", file=sys.stderr)
        return 1

    print(f"[voice-manager] verified {len(requested)} voices in {data_dir}")
    return 0


def main() -> int:
    args = parse_args()
    if args.command in {"seed", "sync"}:
        return run_seed_like(args)
    if args.command == "verify":
        return run_verify(args)
    raise ValueError(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
