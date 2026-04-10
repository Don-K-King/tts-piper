#!/usr/bin/env bash
# ============================================================================
# Piper HTTP-Service Entrypoint
# ----------------------------------------------------------------------------
# Startet `python -m piper.http_server` mit der Voice aus der Env-Variable
# PIPER_VOICE. Voraussetzung: das pip-Package piper-tts[http] ist installiert.
# Fehlende Voice-Modelle werden beim Start automatisch von Hugging Face
# heruntergeladen und ins PIPER_DATA_DIR abgelegt.
# ============================================================================
set -euo pipefail

VOICE="${PIPER_VOICE:-de_DE-thorsten-medium}"
PORT="${PIPER_PORT:-5000}"
HOST="${PIPER_HOST:-0.0.0.0}"
DATA_DIR="${PIPER_DATA_DIR:-/voices}"

mkdir -p "${DATA_DIR}"

echo "[piper-entrypoint] starting voice='${VOICE}' port=${PORT} data_dir=${DATA_DIR}"

exec python -m piper.http_server \
    --model "${VOICE}" \
    --host "${HOST}" \
    --port "${PORT}" \
    --data-dir "${DATA_DIR}" \
    --download-dir "${DATA_DIR}"
