# Upstream

Two upstreams: the repository this one was forked from, and the library the images run.

## The fork's upstream

| Item | Value |
|---|---|
| Project | Piper (rhasspy), archived; development continues in OHF-Voice/piper1-gpl |
| Repository | https://github.com/rhasspy/piper |
| Fork point | `73c04d81d5590ecc46e522de3601ce7fb29fc2be` (branch `master`, committed 2025-08-26, the last commit of the archived repository) |
| Fork point in this history | `a3e8360515d18048d97b4a282429f211d5ec561d`: the same commit with the author e-mail address removed, as every commit here carries none - hence another hash than upstream's |
| Licence | MIT, Copyright (c) 2022 Michael Hansen; text in `LICENSES/MIT-upstream.txt` (the upstream `LICENSE.md` at the fork point, byte for byte) |

The upstream's C++ and training code is not part of this repository.

## Files carried from the fork's upstream

Unchanged since the fork point, under the upstream's MIT licence:

- `VOICES.md`
- `VERSION`
- `.projectile`
- `script/generate_supported_languages.py`
- `script/generate_voices_md.py`

## The library the images run

| Item | Value |
|---|---|
| Project | piper-tts (OHF-Voice) |
| Repository | https://github.com/OHF-Voice/piper1-gpl |
| Tag | `v1.3.0` |
| Commit | `fee9b9cefae4ebf9e196cfe994dea418f051506c` (committed 2025-07-10) |
| Licence | GPL-3.0-or-later (the wheel's `COPYING`) |
| Pinned in | `docker/requirements.in` (`piper-tts[http]==1.3.0`), installed from the hash locks under `docker/` |

The repository holds no copy of the library's source tree. A version change edits
`docker/requirements.in`, recompiles the locks (`tools/artifact-store/lock-piper.sh`) and updates
tag and commit here in the same change; `tests/test_licence_files.py` refuses a tag that differs
from the pin. The commit of a tag: `gh api repos/OHF-Voice/piper1-gpl/commits/<tag> --jq .sha`.

The voices the images bake are not part of this repository; `NOTICE.md` names their source and
pinned revision.
