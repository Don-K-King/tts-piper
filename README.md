# Piper TTS

HTTP speech synthesis on top of [Piper](https://github.com/OHF-Voice/piper1-gpl) (`piper-tts[http]` 1.3.0), packaged as a container image:

- two variants: `Dockerfile.gpu` (CUDA 12.8.1, `onnxruntime-gpu`) and `Dockerfile.cpu` (`python:3.11-slim`)
- the voices are baked into the image at build time; nothing is downloaded during the build or at run time
- the package's routes unchanged except `GET /all-voices` and `POST /download`, which answer `410` (no downloads at run time); in addition `GET /metrics` (Prometheus) and `GET`/`PUT /config/max-loaded-voices` (the limit of loaded voices)

## Build

The build needs the named build contexts `piper-wheels` and `piper-voices` (from the artefact store: `tools/artifact-store/fetch.py contexts piper-gpu` or `piper-cpu` prints both as `name=path` lines) and `piper-voice-list` (a folder holding `voices.txt`, one voice per line):

```bash
docker buildx build --load -f Dockerfile.gpu \
  --build-context piper-wheels=<folder> \
  --build-context piper-voices=<folder> \
  --build-context piper-voice-list=<folder with voices.txt> \
  -t piper-gpu:local .
```

The build argument `BAKED_VOICES` is `all` by default (every voice of the list); a space-separated selection bakes only those. A voice missing from `piper-voices` stops the build with its name. Details, run-time variables and routes: [docs/betrieb.md](docs/betrieb.md) (German).

## Start

With Compose, one service on an internal network ([compose.example.yml](compose.example.yml)):

```bash
docker compose -f compose.example.yml up -d
```

Or directly:

```bash
docker run --rm --gpus all -e PIPER_VOICE=de_DE-thorsten-high piper-gpu:local
```

The service listens on port `5000` inside the container. Run it on an internal container network without a host port: `/config/max-loaded-voices` has no authentication.

```bash
curl -s -X POST http://piper-tts:5000/ -H 'Content-Type: application/json' \
  -d '{"text": "Hello.", "voice": "de_DE-thorsten-high"}' -o test.wav
```

The synthesis path is `/`, not `/tts`; without a `voice` field the start voice speaks. `GET /voices` lists the voices the running service carries.

## Contract

Routes, health check, metrics and the content of the image are described under [`contract/`](contract/): [`http.md`](contract/http.md), [`metrics.txt`](contract/metrics.txt), [`baked.json`](contract/baked.json).

## Tests and repository gate

`tools/check.sh` runs the tests and ruff on an export of `HEAD`, verifies the artefact store without network, and runs gitleaks over the export and over the history. It needs `git`, `ruff`, `gitleaks`, `uv` with python 3.11 (`uv python install 3.11`), and the artefact store (`tools/artifact-store/fetch.py ensure`). The test venv takes the CPU lock `docker/requirements.txt` out of the store's wheelhouse and `requirements-test.txt` out of the uv cache, both offline; a skipped test fails the gate. Expected end: `check: ok`.

The pre-push hook runs it: `git config core.hooksPath .githooks`.

CI (`.github/workflows/tests.yml`) runs the same script on every push to `main`. The runner has no artefact store, so there the script installs the same hash lock from the package index and skips only the store verification.

## Language catalogue

The officially available Piper languages, language codes and quality levels are listed in [PIPER_LANGUAGE_CATALOG.md](PIPER_LANGUAGE_CATALOG.md) (German), the voices with download addresses in [VOICES.md](VOICES.md).

## Licence

GPL-3.0-or-later ([LICENSE](LICENSE)); the files carried from the fork's upstream rhasspy/piper stay under its MIT licence ([LICENSES/MIT-upstream.txt](LICENSES/MIT-upstream.txt)). Copyright holders, third-party software and the voices: [NOTICE.md](NOTICE.md); upstreams: [UPSTREAM.md](UPSTREAM.md).
