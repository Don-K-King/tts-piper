## Piper TTS

HTTP-Sprachausgabe auf Basis von [Piper](https://github.com/rhasspy/piper) (`piper-tts[http]` 1.3.0) als Container-Abbild:

- zwei Varianten: `Dockerfile.gpu` (CUDA 12.8.1, `onnxruntime-gpu`) und `Dockerfile.cpu` (`python:3.11-slim`)
- Stimmen beim Bau ins Abbild gebacken, kein Download im Bau und im Betrieb
- die Routen des Pakets unverändert bis auf `GET /all-voices` und `POST /download`, die `410` antworten (kein Download im Betrieb); dazu `GET /metrics` (Prometheus) und `GET`/`PUT /config/max-loaded-voices` (Grenze der geladenen Stimmen)

### Bau

Der Bau braucht die benannten Build-Kontexte `piper-wheels` und `piper-voices` (aus dem Store, `tools/artifact-store/fetch.py contexts piper-gpu` bzw. `piper-cpu`) und `piper-voice-list` (ein Ordner mit `voices.txt`, eine Stimme je Zeile). Einzelheiten und ein Beispiel: [docs/betrieb.md](docs/betrieb.md).

### Start

```bash
docker run --rm --gpus all -e PIPER_VOICE=de_DE-thorsten-high piper-gpu:local
```

Der Dienst lauscht im Container auf Port `5000`; er gehört in ein internes Container-Netz, ohne Host-Port.

### Vertrag

Routen, Healthcheck, Messwerte und der Inhalt des Abbilds stehen unter [`contract/`](contract/): [`http.md`](contract/http.md), [`metrics.txt`](contract/metrics.txt), [`baked.json`](contract/baked.json). `tools/check.sh` prüft Tests, Store und gitleaks; der Pre-Push-Hook führt es aus.

### Sprachkatalog

Die Liste der offiziell verfügbaren Piper-Sprachen, Sprachcodes und Qualitätsstufen steht in [PIPER_LANGUAGE_CATALOG.md](PIPER_LANGUAGE_CATALOG.md), die Stimmen mit Download-Adressen in [VOICES.md](VOICES.md).
