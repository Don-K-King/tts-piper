# Betrieb

Betriebsleitfaden des Dienstes: Abbild, Stimmen, Laufzeitwerte, Routen und Netz. Die Routen im Einzelnen: [`contract/http.md`](../contract/http.md), die Messwerte: [`contract/metrics.txt`](../contract/metrics.txt).

## Abbild

- Zwei Varianten aus demselben Code: `Dockerfile.gpu` (CUDA 12.8.1, cuDNN 9, `onnxruntime-gpu`) und `Dockerfile.cpu` (`python:3.11-slim`, `onnxruntime` CPU). Beide starten `python3 /app/piper_server.py`: den HTTP-Server des Pakets `piper-tts[http]` mit denselben Routen bis auf `GET /all-voices` und `POST /download` (beide `410`, siehe «Offline»), dazu `GET /metrics` und `GET`/`PUT /config/max-loaded-voices`.
- Der Bau lädt nichts aus dem Internet. Er braucht drei benannte Build-Kontexte:

| Kontext | Inhalt |
|---|---|
| `piper-wheels` | ein Wheel je Paket der Hash-Locks unter `docker/` (`requirements.txt`, beim GPU-Abbild dazu `requirements-gpu.txt`); `pip` installiert mit `--no-index --require-hashes` |
| `piper-voices` | flacher Ordner mit `.onnx` und `.onnx.json` je Stimme (Eintrag `piper-voices` in `tools/artifact-store/manifest.json`, gepinnte Revision und sha256) |
| `piper-voice-list` | eine Datei `voices.txt`: die Stimmen, die das Abbild trägt, eine je Zeile, `#` leitet einen Kommentar ein; sie landet als `/app/required-voices.txt` im Abbild |

- `tools/artifact-store/fetch.py contexts <ziel>` nennt die Ordner der ersten beiden Kontexte (`ziel` = `piper-cpu` oder `piper-gpu`); die Stimmenliste kommt vom Bau selbst. Fehlt ein Kontext, bricht der Bau an dieser Stelle ab und nennt ihn.
- Bau-Argument `BAKED_VOICES`: `all` (Vorgabe) bäckt jede Stimme der Liste, eine durch Leerzeichen getrennte Auswahl nur diese. Fehlt eine Stimme im Kontext `piper-voices`, bricht der Bau mit ihrem Namen ab.

Beispiel (GPU-Variante; die ersten beiden Ordner sind die zwei Zeilen `name=pfad`, die `fetch.py contexts piper-gpu` ausgibt):

```bash
docker buildx build --load -f Dockerfile.gpu \
  --build-context piper-wheels=<ordner> \
  --build-context piper-voices=<ordner> \
  --build-context piper-voice-list=<ordner mit voices.txt> \
  -t piper-gpu:local .
```

## Laufzeitwerte

Vorgaben des Abbilds (`ENV` der Dockerfiles, sonst im Code); eine Compose-Datei überschreibt sie bei Bedarf.

| Variable | Vorgabe | Wirkung |
|---|---|---|
| `PIPER_VOICE` | `de_DE-thorsten-high` | Startstimme; sie muss gebacken sein, sonst startet der Container nicht |
| `PIPER_PORT` / `PIPER_HOST` | `5000` / `0.0.0.0` | Port und Bind-Adresse im Container |
| `PIPER_DATA_DIR` | `/opt/baked-voices` | Ordner der gebackenen Stimmen |
| `PIPER_USE_CUDA` | GPU `auto`, CPU `false` | `auto` nimmt die Karte, wenn der CUDA-Provider da ist; `true` bricht ohne ihn mit Exit 12 ab (für eine Abnahme einmal setzen: `auto` fällt still auf CPU zurück) |
| `PIPER_MAX_LOADED_VOICES` | `5` | höchstens so viele Stimmen bleiben geladen (je eine onnxruntime-Sitzung); die Startstimme zählt mit und wird nie verdrängt |
| `PIPER_VERIFY_ALL_VOICES` | `false` | `true` prüft beim Start zusätzlich jede Stimme von `PIPER_REQUIRED_VOICES_MANIFEST` auf Vorhandensein |
| `PIPER_REQUIRED_VOICES_MANIFEST` | `/app/required-voices.txt` | die Stimmenliste aus dem Bau |
| `PIPER_WARMUP_TIMEOUT_SECONDS` | `180` (im Code, kein `ENV`) | so viele Sekunden wartet der Start auf eine Aufwärm-Synthese der Startstimme, bevor der Port öffnet; danach startet der Dienst ohne sie (eine Warnzeile im Log). Leer, `0`, negativ oder keine Zahl ergibt `180`; einen Wert «ohne Limit» gibt es nicht, ein übergrosser Wert wird mit einer Warnung auf rund 292 Jahre gekappt |
| `PIPER_STRICT_LOCAL_ONLY` | `true` | ohne Wirkung: der Dienst lädt nie herunter; ein anderer Wert ergibt nur eine Warnung im Log |

Die Offline-Schalter `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, `HF_DATASETS_OFFLINE`, `HF_HUB_DISABLE_TELEMETRY` und `DO_NOT_TRACK` setzt das Abbild selbst auf `1`.

## Offline

- Der Dienst öffnet im Betrieb keine Internetverbindung. `GET /all-voices` und `POST /download` des Pakets antworten `410`, die Download-Helfer des Pakets sind vor dem Start ersetzt - in jedem Startpfad, unabhängig von `PIPER_STRICT_LOCAL_ONLY`.
- Stimmen ändern heisst: Liste ändern, Abbild neu bauen, Container mit dem neuen Abbild neu erstellen. Einen Laufzeit-Download gibt es nicht; weitere Stimmen kämen nur über einen eingehängten Ordner, auf den `PIPER_DATA_DIR` zeigt.

## Routen und Prüfung

- `GET /voices` - JSON-Objekt mit einem Eintrag je gebackener Stimme; die verbindliche Auskunft, welche Stimmen der laufende Dienst hat. Auch die Route der Healthchecks.
- `POST /` - Synthese; Antwort `audio/wav`. Ohne Feld `voice` spricht die Startstimme, ein leerer Text antwortet `500`. Der Pfad ist `/`, nicht `/tts`.

```bash
curl -s -X POST http://piper-tts:5000/ -H 'Content-Type: application/json' \
  -d '{"text": "Hallo Test.", "voice": "de_DE-thorsten-high"}' -o test.wav
```

- `GET /config/max-loaded-voices` - Grenze, Zahl der geladenen Stimmen, Startstimme, Verdrängungen; `PUT` mit `{"max_loaded_voices": n}` (n >= 1) ändert die Grenze zur Laufzeit, alles andere antwortet `400`. Gemessen: 49 geladene Stimmen füllten ohne Grenze eine Karte mit 32 GB.
- `GET /metrics` - Prometheus-Text, Familien und Einheiten in `contract/metrics.txt`. NVML-Familien fehlen ohne Treiber (nie `0`), die cgroup-Familien ohne lesbares cgroup v2.

## Netz und Sicherheit

- Nur im internen Container-Netz betreiben, kein Host-Port: `/config/max-loaded-voices` hat keine Anmeldung.
- Die Synthese entsteht im Speicher (der WAV-Puffer des Pakets ist ein `BytesIO`), es entstehen keine Audiodateien; der Container läuft als `appuser` (UID/GID 1000).
- Synthesetexte nicht ins Log schreiben lassen und die Aufbewahrung der Logs entsprechend begrenzen.
