#!/usr/bin/env bash
# Repository gate, run by .githooks/pre-push: pytest and ruff on an export of HEAD,
# the artefact store verified without network, then gitleaks over that export and
# over the history. The export keeps the tests away from the checkout's ignored
# files (the store); the store is read through ARTIFACT_STORE only.
# The tests run in a throwaway venv of python 3.11 (the CPU image's interpreter)
# holding the CPU lock installed out of the store with its hashes, so the server
# test imports the real piper package; pytest comes from requirements-test.txt
# out of the uv cache (offline). A skipped test fails the gate: a missing
# prerequisite must fail, never skip.
# Never `gitleaks dir .` in the checkout - that ignores .gitignore and would read
# the store.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMPROOT="$(cd "${TMPDIR:-/tmp}" && pwd -P)"
PYTHON="${PYTHON:-python3}"
STORE="$ROOT/artifact-store"
EXPORT=""
VENV=""

rm_own() {
  [ -n "${1:-}" ] || return 0
  case "$1" in
    "$TMPROOT"/tts-piper-export.??????????|"$TMPROOT"/tts-piper-venv.??????????) rm -rf -- "$1" ;;
    *) echo "refusing to delete unexpected path: $1" >&2 ;;
  esac
}
trap 'rm_own "$EXPORT"; rm_own "$VENV"' EXIT

for tool in git ruff gitleaks uv "$PYTHON"; do
  command -v "$tool" >/dev/null || { echo "$tool not installed" >&2; exit 2; }
done

EXPORT="$(mktemp -d "$TMPROOT/tts-piper-export.XXXXXXXXXX")"
git -C "$ROOT" archive HEAD | tar -x -C "$EXPORT"
echo "== export of $(git -C "$ROOT" rev-parse --short=12 HEAD)"

echo "== test venv (python 3.11, CPU lock from the store)"
VENV="$(mktemp -d "$TMPROOT/tts-piper-venv.XXXXXXXXXX")"
export UV_OFFLINE=1 UV_NO_CONFIG=1
PY311="$(uv python find 3.11)" || { echo "python 3.11 missing: uv python install 3.11" >&2; exit 2; }
# The stdlib venv brings pip through ensurepip without network; fetch.py's
# pin-wheels cases import pip, and `uv venv --seed` would download it.
"$PY311" -m venv "$VENV"
VIRTUAL_ENV="$VENV" uv pip install --quiet --no-index --require-hashes \
  --find-links "$STORE/python/piper-wheels-cp311" -r "$EXPORT/docker/requirements.txt"
VIRTUAL_ENV="$VENV" uv pip install --quiet -r "$EXPORT/requirements-test.txt" || {
  echo "pytest is not in the uv cache: run once with network:" \
    "uv pip install --python 3.11 --target \"\$(mktemp -d)\" -r requirements-test.txt" >&2
  exit 2
}

echo "== pytest"
(cd "$EXPORT" && ARTIFACT_STORE="$STORE" PYTHONDONTWRITEBYTECODE=1 \
  "$VENV/bin/python" -m pytest -q -rs -p no:cacheprovider tests) | tee "$EXPORT/.pytest.out"
if grep -qE '[0-9]+ skipped' "$EXPORT/.pytest.out"; then
  echo "check: a test skipped - a missing prerequisite must fail, never skip" >&2
  exit 1
fi

echo "== ruff"
# src/ and notebooks/ are upstream training and C++ code the images never copy.
(cd "$EXPORT" && ruff check --no-cache --extend-exclude src --extend-exclude notebooks .)

echo "== artefact store, offline"
env ARTIFACT_STORE="$STORE" https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9 \
  HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 HF_HUB_OFFLINE=1 \
  PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -I "$EXPORT/tools/artifact-store/fetch.py" verify

echo "== gitleaks: export of HEAD"
# gitleaks dir resolves its path against the working directory: run it from inside.
(cd "$EXPORT" && gitleaks dir . --redact --no-banner --exit-code 1 --log-level warn)

echo "== gitleaks: history"
(cd "$ROOT" && gitleaks git . --redact --no-banner --exit-code 1 --log-level warn)

echo "check: ok"
