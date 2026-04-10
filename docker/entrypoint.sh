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
USE_CUDA="${PIPER_USE_CUDA:-auto}"

mkdir -p "${DATA_DIR}"

CUDA_FLAG=""
case "${USE_CUDA,,}" in
    1|true|yes|on)
        CUDA_FLAG="--cuda"
        ;;
    0|false|no|off)
        ;;
    auto)
        if [ -c /dev/nvidiactl ] && python - <<'PY'
import onnxruntime as ort
raise SystemExit(0 if "CUDAExecutionProvider" in ort.get_available_providers() else 1)
PY
        then
            CUDA_FLAG="--cuda"
        fi
        ;;
    *)
        echo "[piper-entrypoint] invalid PIPER_USE_CUDA='${USE_CUDA}' (expected: auto|true|false)" >&2
        exit 2
        ;;
esac

echo "[piper-entrypoint] starting voice='${VOICE}' port=${PORT} data_dir=${DATA_DIR} cuda='${CUDA_FLAG:---cpu}'"

cmd=(
    python -m piper.http_server
    --model "${VOICE}"
    --host "${HOST}"
    --port "${PORT}"
    --data-dir "${DATA_DIR}"
    --download-dir "${DATA_DIR}"
)

if [ -n "${CUDA_FLAG}" ]; then
    cmd+=("${CUDA_FLAG}")
fi

exec "${cmd[@]}"
