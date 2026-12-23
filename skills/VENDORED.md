# Vendored skills

Two of the skills in this folder are copied, unmodified except where listed
below, from MIT-licensed upstream repositories by owoevan-dev. The assetrizz
plugin registers them as Hermes skills and drives them through the
`assetrizz_audio` tool. `assetrizz-composer` is this plugin's own skill.

| Folder | Upstream | Pinned commit | Upstream version |
|---|---|---|---|
| `sound-effects/` | [owoevan-dev/sfx-skill](https://github.com/owoevan-dev/sfx-skill) (`skills/sound-effects`) | `03c0d295b3e7ed5e0b5d51a37b34d178cd4d3a31` | 0.4.0 |
| `music-production/` | [owoevan-dev/music-skill](https://github.com/owoevan-dev/music-skill) (`skills/music-production`) | `31d6949a4856c6c8a98e735b5886e55dd0af7876` | 0.13.0 |

## What was left out, and why

- `music-production/scripts/surge_host.py` and `music-production/scripts/surgefx_host.py`
  are GPL-3.0-or-later (they load Surge XT through pedalboard), and so is
  `music-production/LICENSES/GPL-3.0-or-later.txt`, which only covers them.
  They are not shipped, so this plugin stays MIT. Parts and effects that
  need Surge XT report as unavailable.
- Local change to `music-production/scripts/musiclib/render.py`: upstream's
  `engine_hash()` hashes both GPL host files on every render, so with them
  left out every `music_render` stopped with `FileNotFoundError: .../surge_host.py`,
  even for songs that use only the built-in synths. A host file that is not
  present is now hashed as the marker `absent`. When both hosts are present
  the hash is unchanged. Install music-skill itself from
  upstream if you want the Surge hosts.
- The upstream repositories' tests, CI, translations, images and examples
  outside the skill folders are not copied.
- No recordings, sound banks, SoundFonts, sample libraries or binaries are
  vendored. FSD50K recordings and sound banks are separate downloads that only
  the user starts, with the upstream skills' own commands. The
  `assetrizz_audio` tool never downloads anything.

## What was added

- `sound-effects/UPSTREAM_THIRD_PARTY_NOTICES.md`: a copy of sfx-skill's root `THIRD_PARTY_NOTICES.md`.
- `music-production/UPSTREAM_THIRD_PARTY.md`: a copy of music-skill's root `THIRD_PARTY.md`.

Each skill's own `LICENSE` file stays in its folder. So do
`sound-effects/LICENSES/music-production-MIT.txt` and the Apache-2.0
`LICENSE.txt` and `NOTICE.txt` of `music-production/assets/sadie2-d1/`.
The music skill's `SKILL.md` frontmatter still names the two GPL hosts,
because it is copied unchanged. In this plugin those two files are absent,
as described above.

## Updating

Copy the two skill folders again at a new upstream commit. Remove the same
GPL files. Update the pins here and in `assetrizz_plugin/audio_core.py`
(`SFX_PIN`, `MUSIC_PIN`), then run the test suite.
