# Notice

Piper TTS service - an HTTP speech synthesis service on top of piper-tts, packaged as two
container images that carry their voices.

Copyright (c) 2026 the tts-piper authors. Licensed under the GNU General Public License, version 3 or (at your
option) any later version, SPDX identifier `GPL-3.0-or-later` (`LICENSE`).

The licence follows from what the images run: piper-tts is GPL-3.0-or-later and bundles espeak-ng,
which is GPL-3.0-or-later as well.

## The fork's upstream

This repository started as a fork of rhasspy/piper (`UPSTREAM.md`). The files `UPSTREAM.md` lists
as carried from it stay under the upstream's MIT licence, whose text is kept verbatim in
`LICENSES/MIT-upstream.txt`:

    Copyright (c) 2022 Michael Hansen

## What this repository adds

- The start module `docker/piper_server.py`: runs the HTTP server of `piper-tts[http]` with its
  routes, closes `GET /all-voices` and `POST /download` (`410`), replaces the package's download
  helpers, adds `GET /metrics` (Prometheus) and `GET`/`PUT /config/max-loaded-voices` with a bounded
  set of loaded voices.
- `docker/entrypoint.sh` and `script/manage_voices.py`: start-up voice check, CUDA selection.
- Offline operation: wheels and voices are baked into the images at build time from the
  repository's artefact store (`tools/artifact-store/`); neither the build nor the running service
  downloads anything.
- Two image recipes (`Dockerfile.cpu`, `Dockerfile.gpu`), hash-pinned Python locks under `docker/`,
  the service contract in `contract/` and the repository gate `tools/check.sh`.

## Third-party software

| Component | Licence | Use |
|---|---|---|
| piper-tts (OHF-Voice/piper1-gpl) | GPL-3.0-or-later | synthesis library and HTTP server, see `UPSTREAM.md` |
| espeak-ng (bundled in the piper-tts wheel) | GPL-3.0-or-later | phonemizer |
| ONNX Runtime (Microsoft) | MIT | inference engine (`onnxruntime`, `onnxruntime-gpu`) |
| Other Python packages | their own licences | installed from the locks under `docker/` |

## Voices

No voice file is stored in this repository. The images bake voices from this store item, pinned
to a revision in `tools/artifact-store/manifest.json`; which voices an image carries is the voice
list of its build (build context `piper-voice-list`).

| Store item | Source | Revision |
|---|---|---|
| `piper-voices` | `rhasspy/piper-voices` (Hugging Face) | `e9c8a39444359388adaa94255becb37a5a2b8e51` |

The voices do not share one licence: each voice has its own `MODEL_CARD` in that source, naming
its dataset and licence, and some name a dataset licence that restricts commercial use. Check the
model card of every voice at the pinned revision before you ship an image that carries it.
