#!/usr/bin/env bash
set -euo pipefail

VOICE="${PIPER_VOICE:-de_DE-thorsten-high}"
PORT="${PIPER_PORT:-5000}"
HOST="${PIPER_HOST:-0.0.0.0}"
DATA_DIR="${PIPER_DATA_DIR:-/opt/baked-voices}"
USE_CUDA="${PIPER_USE_CUDA:-auto}"
STRICT_LOCAL_ONLY="${PIPER_STRICT_LOCAL_ONLY:-true}"
VERIFY_ALL_VOICES="${PIPER_VERIFY_ALL_VOICES:-false}"
REQUIRED_VOICES_MANIFEST="${PIPER_REQUIRED_VOICES_MANIFEST:-/app/required-voices.txt}"

# DATA_DIR ist normalerweise /opt/baked-voices (read-only aus dem Image-Layer)
# und enthält die beim Build gebakenen Voices. Wenn der Betreiber zur Laufzeit
# zusätzliche Voices über ein Volume mounten will, kann er DATA_DIR
# überschreiben — das Verzeichnis wird dann hier (best-effort) erzeugt.
mkdir -p "${DATA_DIR}" 2>/dev/null || true

if [ "${VERIFY_ALL_VOICES,,}" = "true" ] || [ "${VERIFY_ALL_VOICES}" = "1" ]; then
    python3 /app/manage_voices.py verify \
        --data-dir "${DATA_DIR}" \
        --manifest "${REQUIRED_VOICES_MANIFEST}" \
        --skip-hash-check
fi

python3 /app/manage_voices.py verify \
    --data-dir "${DATA_DIR}" \
    --voice "${VOICE}" \
    --skip-hash-check

CUDA_FLAG=""
AVAILABLE_PROVIDERS="$(python3 - <<'PY'
import onnxruntime as ort
print(",".join(ort.get_available_providers()))
PY
)"

case "${USE_CUDA,,}" in
    1|true|yes|on)
        if [[ "${AVAILABLE_PROVIDERS}" == *CUDAExecutionProvider* ]] && [ -c /dev/nvidiactl ]; then
            CUDA_FLAG="--cuda"
        else
            echo "[piper-entrypoint] PIPER_USE_CUDA=true but CUDAExecutionProvider is unavailable (${AVAILABLE_PROVIDERS})" >&2
            exit 12
        fi
        ;;
    0|false|no|off)
        ;;
    auto)
        if [ -c /dev/nvidiactl ] && [[ "${AVAILABLE_PROVIDERS}" == *CUDAExecutionProvider* ]]; then
            CUDA_FLAG="--cuda"
        fi
        ;;
    *)
        echo "[piper-entrypoint] invalid PIPER_USE_CUDA='${USE_CUDA}' (expected: auto|true|false)" >&2
        exit 2
        ;;
esac

# client_piper_server.py closes GET /all-voices and POST /download in every case; this
# variable cannot switch downloads on.
if [ "${STRICT_LOCAL_ONLY,,}" != "true" ] && [ "${STRICT_LOCAL_ONLY}" != "1" ]; then
    echo "[piper-entrypoint] PIPER_STRICT_LOCAL_ONLY='${STRICT_LOCAL_ONLY}' is ignored: only baked voices are served, nothing is downloaded" >&2
fi

echo "[piper-entrypoint] starting voice='${VOICE}' port=${PORT} data_dir=${DATA_DIR} cuda='${CUDA_FLAG:---cpu}' providers='${AVAILABLE_PROVIDERS}'"

cmd=(
    python3 /app/client_piper_server.py
    --model "${VOICE}"
    --host "${HOST}"
    --port "${PORT}"
    --data-dir "${DATA_DIR}"
)

if [ -n "${CUDA_FLAG}" ]; then
    cmd+=("${CUDA_FLAG}")
fi

exec "${cmd[@]}"
