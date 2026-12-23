# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.0] - Unreleased

Minor feature release: game audio.

### Added

- `assetrizz_audio` tool with these ops: `doctor`, `sfx_recipes`, `sfx_render`, `sfx_export`, `music_validate`, `music_midi` and `music_render`. It runs in-process with NumPy, and its outputs stay under the plugin data directory and the Export directory.
- Vendored MIT skills [owoevan-dev/sfx-skill](https://github.com/owoevan-dev/sfx-skill) (`skills/sound-effects`, 0.4.0 at `03c0d295`) and [owoevan-dev/music-skill](https://github.com/owoevan-dev/music-skill) (`skills/music-production`, 0.13.0 at `31d6949a`), registered as Hermes skills. music-skill's GPL Surge XT hosts are not vendored.
- Optional `audio` extra (NumPy) and the settings `music_config` and `sfx_library`.
- `THIRD_PARTY_NOTICES.md` and `skills/VENDORED.md`.
- A rewritten README with a quickstart, a copy-paste agent prompt, a tool reference generated from the registered schemas (`scripts/gen_readme_tables.py`, checked by `tests/test_readme.py`), configuration, an offline and security model, troubleshooting and a FAQ.
- [docs/demo.md](docs/demo.md): a real, step-by-step run of an agent adding sprites, a composed scene, five synthesized sound effects and a MIDI loop to the small game in `examples/demo-game/`, with before and after screenshots and spectrograms. About 0.7 MB of examples and images, all committed. `examples/demo-game/tools/run_demo.py` regenerates it.

### Fixed

- `music_render` failed on every song with `FileNotFoundError: .../surge_host.py`, because the vendored music skill hashes its two GPL Surge XT host files, which this MIT plugin leaves out. A missing host is now hashed as `absent` (see [skills/VENDORED.md](skills/VENDORED.md)), so songs that use the built-in synths render once `music_config` is set.
- The demo loop `examples/demo-game/project/song.json` now uses `clock.tail_seconds: 4` (was 1), so an audio render of it passes music-skill's `tail_quiet` delivery check. The exported MIDI is unchanged.

### Changed

- Plugin, package, and dashboard manifest versions are `0.3.0`.
- README: the disclosure no longer says no subprocesses are spawned. FFmpeg (Ogg, MP3, FLAC export) and a configured music renderer are separate processes you opt into.

## [0.2.0] - 2026-11-11

Minor feature release: compose-v2.

### Added

- `assetrizz_scene` `op=compose` compiles a compact signed scene spec into a placed scene.
- Four gameplay templates: `topdown_farming`, `topdown_shooter`, `dungeon_crawler`, and `side_platformer`.
- Layer lint for collisions, HUD/playfield overlap, off-canvas placement, and related layout issues, so a spec can be revised instead of placed blindly.
- Canvas HUD / playfield guides in the Desktop compose pane (`ctx.rest`).

### Changed

- Combined tool-schema cost is **970** tokens on `o200k_base` (was 931; +39, within the +80 cap).
- Plugin, package, and dashboard manifest versions are `0.2.0`.

The bundled catalog is still the scannable `db/assets.jsonl` introduced in 0.1.1. Library PNGs stay pinned to [mojomast/assetrizz](https://github.com/mojomast/assetrizz) tag `v0.1.0` (`05339c228f55ac95ad21b5c947db0c6e36207cd4`).

## [0.1.1] - 2026-11-11

Review fix for the catalog listing ([NousResearch/hermes-agent#152771](https://github.com/NousResearch/hermes-agent/pull/152771)).

### Changed

- Replaced the unscannable `db/assets.db.xz` snapshot with a UTF-8 `db/assets.jsonl` catalog (14,773 rows; only the fields search and compose use).
- The plugin builds a lean SQLite + FTS5 index in the plugin data directory on first search.

## [0.1.0] - 2026-11-10

Initial public plugin release: search, scene tools, on_demand / local / offline asset modes, and a Desktop compose pane.

[0.2.0]: https://github.com/mojomast/assetrizz-hermes/releases/tag/v0.2.0
[0.1.1]: https://github.com/mojomast/assetrizz-hermes/releases/tag/v0.1.1
[0.1.0]: https://github.com/mojomast/assetrizz-hermes/releases/tag/v0.1.0
