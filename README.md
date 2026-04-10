## Client Piper TTS

Lokaler Piper-HTTP-Service fuer Client mit:

- internem Docker-Netz `speech-net`
- kompatiblem Service-Alias `client-piper-tts`
- GPU-optimierter Runtime mit sicherem CPU-Fallback
- strikt lokalem Voice-Betrieb ohne Runtime-Downloads
- manifestbasiertem Seed-/Sync-/Verify-Workflow fuer Voice-Volumes
- gepinnter CUDA-11.8/cuDNN-8-Basis passend zu `onnxruntime-gpu==1.18.0`

### Lokaler Start

```bash
cp client.env.example client.env
docker compose --env-file client.env -f docker-compose.yml -f docker-compose.gpu.yml up --build -d
```

### Voice-Volume befuellen

```bash
docker compose --env-file client.env --profile tools run --rm piper-voice-manager seed
```

### Voice-Volume pruefen

```bash
docker compose --env-file client.env --profile tools run --rm piper-voice-manager verify
```

### Voice-Katalog aktualisieren

```bash
docker compose --env-file client.env --profile tools run --rm piper-voice-manager sync
```

### Sprachkatalog

Die vollstaendige Liste der offiziell verfuegbaren Piper-Sprachen, Sprachcodes
und Qualitaetsstufen steht in
[PIPER_LANGUAGE_CATALOG.md](PIPER_LANGUAGE_CATALOG.md).

Der strenge Sprachcode-Abgleich zwischen Piper und Client steht in
[PIPER_CLIENT_LANGUAGE_COMPARISON.md](PIPER_CLIENT_LANGUAGE_COMPARISON.md).

Der Dienst bleibt intern unter `http://client-piper-tts:5000/` erreichbar.

Das Voice-Manifest deckt aktuell 157 offiziell aufloesbare Piper-Voices ab. Der upstream gelistete Eintrag `no_NO-nvcc-medium` liefert derzeit auf Hugging Face ein `404` und ist deshalb bewusst nicht im Pflicht-Manifest enthalten.
