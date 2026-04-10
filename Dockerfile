# ============================================================================
# Piper TTS Service Image — für den client-Stack
# ----------------------------------------------------------------------------
# Dieses Dockerfile baut einen lauffähigen HTTP-Service auf Basis des im Repo
# vorhandenen Python-Wrappers (`src/python_run/piper`). Die Inferenz läuft
# über onnxruntime (CPU), das C++-Binary wird hier nicht benötigt.
#
# Den ursprünglichen Release-Build (C++-Binary als tar.gz für Bare-Metal-
# Installationen) findest du in `Dockerfile.cppbuild`.
#
# Bauen:
#   docker build -t registry.example/piper:latest .
#
# Siehe `docker-service-integration.md` für die Hintergründe.
# ============================================================================

FROM python:3.11-slim

ARG PIPER_ENABLE_GPU_RUNTIME=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        espeak-ng \
        libespeak-ng-dev \
        libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Non-Root User analog zu den anderen client-Services (UID/GID 1000)
RUN groupadd -g 1000 appuser \
    && useradd -m -u 1000 -g 1000 -s /bin/bash appuser

WORKDIR /app

# Python-Package aus diesem Repo installieren — inkl. Flask-Extras für den
# HTTP-Server. Das Package `piper-tts` v1.2.0 enthält den Inference-Code und
# das CLI `python -m piper.http_server`.
COPY src/python_run/ /tmp/piper-pkg/
RUN pip install --no-cache-dir "/tmp/piper-pkg[http]" \
    && if [ "${PIPER_ENABLE_GPU_RUNTIME}" = "1" ]; then \
        pip uninstall -y onnxruntime \
        && pip install --no-cache-dir "onnxruntime-gpu>=1.11.0,<2"; \
    fi \
    && rm -rf /tmp/piper-pkg

# Voice-Cache und Default-Datenverzeichnis vorbereiten
RUN mkdir -p /home/appuser/.cache/piper /voices \
    && chown -R appuser:appuser /home/appuser /voices

# Entrypoint-Wrapper, der die Voice-Auswahl aus der Env-Variable übernimmt
COPY --chown=appuser:appuser docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

USER appuser

ENV PIPER_VOICE=de_DE-thorsten-medium \
    PIPER_PORT=5000 \
    PIPER_HOST=0.0.0.0 \
    PIPER_DATA_DIR=/voices \
    PIPER_USE_CUDA=auto

EXPOSE 5000

CMD ["/app/entrypoint.sh"]
