# Third-party notices

assetrizz-hermes is MIT-licensed (see `LICENSE`). It also ships the
third-party material below.

## Vendored agent skills (MIT)

- **sfx-skill** (`skills/sound-effects/`), Copyright (c) 2026 sfx-skill contributors, MIT License.
  Source: https://github.com/owoevan-dev/sfx-skill at commit `03c0d295b3e7ed5e0b5d51a37b34d178cd4d3a31`.
  Licence: `skills/sound-effects/LICENSE`. It includes helpers adapted from
  music-skill under MIT (`skills/sound-effects/LICENSES/music-production-MIT.txt`).
  Its own notices: `skills/sound-effects/UPSTREAM_THIRD_PARTY_NOTICES.md`.
- **music-skill** (`skills/music-production/`), Copyright (c) 2026 music-skill contributors, MIT License.
  Source: https://github.com/owoevan-dev/music-skill at commit `31d6949a4856c6c8a98e735b5886e55dd0af7876`.
  Licence: `skills/music-production/LICENSE`. Its own notices: `skills/music-production/UPSTREAM_THIRD_PARTY.md`.

See `skills/VENDORED.md` for what was copied and what was left out.

## Data inside the vendored music skill

- **SADIE II Database** head-related impulse responses (subject D1, 72 directions), The Audio Lab,
  University of York, Apache License 2.0: `skills/music-production/assets/sadie2-d1/` with its
  `LICENSE.txt` and `NOTICE.txt`.
- **Groove MIDI Dataset** aggregate statistics (`references/drum-statistics.json`), Google LLC,
  CC BY 4.0. Copies of the statistics file keep its notice and `source` field.
- Reference text in the style maps, genre guides and vocabulary quotes facts from Wikipedia and
  open textbooks under CC BY-SA 4.0, and counts from corpora under CC BY 4.0 and MIT. Each source is
  named in `skills/music-production/UPSTREAM_THIRD_PARTY.md` and in the files themselves.
- A correction to one VCSL recording (`references/soundbanks/vcsl.patch.json`, CC0 1.0).

## Not bundled: optional installs the user makes

These are never shipped or installed by this plugin. `assetrizz_audio op=doctor`
only reports whether they are present.

| Software or data | Licence | Used for |
|---|---|---|
| NumPy | BSD-3-Clause | required by the audio tools; the optional `[audio]` extra installs it from PyPI |
| FFmpeg | LGPL or GPL, by build | optional; Ogg, MP3 and FLAC export, and music mixing and encoding; run as a separate program |
| FluidSynth | LGPL-2.1-or-later | music renders on sampled instruments; run as a separate program, set up by music-skill's own bootstrap |
| Surge XT, Surge XT Effects, pedalboard | GPL-3.0-or-later / GPL-3.0 | not supported in this plugin (the GPL hosts are not vendored) |
| Sound banks (VCSL, VSCO 2 CE, FreePats, Karoryfer, MuseScore MS Basic, University of Iowa MIS, and others) | CC0, MIT, Unlicense or free for any use, per bank | music renders; downloaded only by the user through music-skill's own setup |
| FSD50K selection (Freesound recordings dedicated to CC0; the dataset as a whole is CC BY 4.0) | CC0 per recording | recorded layers in sound effects; downloaded only by the user with sfx-skill's own `samples` command. Cite Fonseca et al., "FSD50K: An Open Dataset of Human-Labeled Sound Events", IEEE/ACM TASLP 30, 2022 |
