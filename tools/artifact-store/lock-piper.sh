#!/usr/bin/env bash
# Recompiles this repository's locks and pins one wheel per locked package into
# the artefact store for each of its two images: Dockerfile.gpu runs Ubuntu
# 22.04's python3 (3.10, glibc 2.35) and adds docker/requirements-gpu.txt
# (onnxruntime-gpu in place of onnxruntime), Dockerfile.cpu python:3.11-slim
# (glibc 2.36). One universal docker/requirements.txt serves both; where a
# package needs another release per interpreter it carries both under a
# python_full_version marker. Needs uv, pip and the network. Extra arguments go
# to every `uv pip compile` (e.g. --upgrade); --upgrade also records today as
# both wheelhouses' resolve day in the manifest. ARTIFACT_STORE names another
# store than ./artifact-store.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

UV_FLAGS=(--universal --python-version 3.10 --generate-hashes --quiet "$@")

# The day the six-month clock of tests/test_python_locks.py counts from: only a
# full --upgrade re-resolves every pin, so only it moves the recorded day.
RESOLVED=()
for arg in "$@"; do
    if [[ "${arg}" == "--upgrade" || "${arg}" == "-U" ]]; then
        RESOLVED=(--resolved "$(date +%F)")
    fi
done

# Compiled inside docker/ with relative paths, so the command each lock header
# records holds no checkout path.
(
    cd docker
    uv pip compile "${UV_FLAGS[@]}" requirements.in -o requirements.txt
    uv pip compile "${UV_FLAGS[@]}" -c requirements.txt requirements-gpu.in -o requirements-gpu.txt
)

python3 tools/artifact-store/fetch.py pin-wheels \
    --name piper-wheels-cp310 --dir python/piper-wheels-cp310 \
    --target piper-gpu --context piper-wheels \
    --lock docker/requirements.txt \
    --lock docker/requirements-gpu.txt \
    --python 3.10 --glibc 2.35 "${RESOLVED[@]}"

python3 tools/artifact-store/fetch.py pin-wheels \
    --name piper-wheels-cp311 --dir python/piper-wheels-cp311 \
    --target piper-cpu --context piper-wheels \
    --lock docker/requirements.txt \
    --python 3.11 --glibc 2.36 "${RESOLVED[@]}"
