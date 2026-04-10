FROM nvidia/cuda:11.8.0-cudnn8-runtime-ubuntu22.04

ARG PIPER_ENABLE_GPU_RUNTIME=1
ARG PIPER_TTS_VERSION=1.3.0
ARG ONNXRUNTIME_GPU_VERSION=1.18.0

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        espeak-ng \
        libespeak-ng-dev \
        libsndfile1 \
        python3 \
        python3-pip \
        tini \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -g 1000 appuser \
    && useradd -m -u 1000 -g 1000 -s /bin/bash appuser

WORKDIR /app

COPY docker/entrypoint.sh /app/entrypoint.sh
COPY docker/required-voices.txt /app/required-voices.txt
COPY script/manage_voices.py /app/manage_voices.py

RUN chmod +x /app/entrypoint.sh /app/manage_voices.py \
    && python3 -m pip install --no-cache-dir "piper-tts[http]==${PIPER_TTS_VERSION}" \
    && python3 -m pip install --no-cache-dir "numpy<2" \
    && if [ "${PIPER_ENABLE_GPU_RUNTIME}" = "1" ]; then \
        python3 -m pip uninstall -y onnxruntime \
        && python3 -m pip install --no-cache-dir "onnxruntime-gpu==${ONNXRUNTIME_GPU_VERSION}"; \
    fi \
    && mkdir -p /home/appuser/.cache/piper /voices \
    && chown -R appuser:appuser /home/appuser /voices /app

USER appuser

ENV PIPER_VOICE=de_DE-thorsten-medium \
    PIPER_PORT=5000 \
    PIPER_HOST=0.0.0.0 \
    PIPER_DATA_DIR=/voices \
    PIPER_REQUIRED_VOICES_MANIFEST=/app/required-voices.txt \
    PIPER_STRICT_LOCAL_ONLY=true \
    PIPER_VERIFY_ALL_VOICES=true \
    PIPER_USE_CUDA=auto

EXPOSE 5000

ENTRYPOINT ["/usr/bin/tini", "--", "/app/entrypoint.sh"]
