# AU00: audio skills contracts (feat/audio-skills)

Kyle approved this on 2026-12-06: build sfx-skill and music-skill into the
plugin on a feature branch, with a PR. A merge, tag, release, catalog
re-pin or deploy each needs Kyle's own typed yes.

## Already on the branch (coordinator, AU-A)

- `skills/sound-effects/` and `skills/music-production/` are vendored at
  pinned commits, without the GPL hosts (see `skills/VENDORED.md`).
- `assetrizz_plugin/audio_core.py` holds the path guards, project parsing,
  in-process runners `run_sfx(argv)` and `run_music(argv, config=None)`,
  `music_config()`, `sfx_library()`, `tool_status()` and `AudioError(code, fix)`.
  It is frozen for the bees: call it, don't edit it.
- The approved tests, which must not be edited:
  - `tests/test_audio_core.py`
  - `tests/test_audio_sfx.py`
  - `tests/test_audio_music.py`
  - `tests/test_audio_tool.py`
  - `tests/test_register.py`
  - `tests/audio_fixtures.py`
- Versions are 0.3.0. plugin.yaml lists `assetrizz_audio`, and README,
  CHANGELOG and THIRD_PARTY_NOTICES are written.

## Rules for every card

- Never take a filesystem path from tool arguments. Ignore unknown keys
  such as `path`, `output`, `config` or `library`.
- Every write goes through `audio_core.work_dir`, `audio_core.export_dir`
  or `audio_core.fresh_dir`, and every path in argv is absolute.
- Never download, never install, never call the skills' `samples` /
  `bootstrap.py` / `fetch_soundbanks.py` / `configure` / `add-soundfont`
  commands. Never run the generated `compose.py`.
- Return plain JSON-serialisable dicts. On failure, raise
  `audio_core.AudioError(message, code=..., fix=...)` with codes
  `invalid_args`, `not_found`, `audio_tool_missing` or
  `audio_render_failed`, or let a `PathError` propagate.
- Call `audio_core` functions through the module (`core.run_sfx(...)`,
  `core.run_music(...)`, `core.shutil.which` via `core.which`) so tests can
  monkeypatch them.

## AU-B: `assetrizz_plugin/audio_sfx.py` (new)

- `doctor() -> {"text": str}`: runs `sfx.py doctor` with no options. If
  `core.sfx_library()` is set, it adds `--library <path>`.
- `recipes(args) -> {"text": str}`:
  - optional `category`, which must match `^[a-z]+$`;
  - optional `recipe`, which must match `^[a-z]+\.[a-z0-9_]+$`;
  - anything else is `invalid_args`.
  - Runs `recipes [--category C] [--name R]`.
- `render(args) -> {"name", "render_dir", "masters", "exit", "summary"}`:
  - Requires `name`. `project` is an optional JSON string. When it is given,
    save it as `project.json` in `work_dir("sfx", name)`. Otherwise use the
    saved one, and if none exists raise `not_found`.
  - The output goes to `fresh_dir(work, "render")`.
  - Runs `render <project> --output <out>`, adding `--samples <lib>` when
    `sfx_library()` is set.
  - A non-zero exit is `audio_render_failed`, with the stdout and stderr
    tail in the message.
  - `masters` is a sorted list of the absolute paths of the
    `<out>/master/*.wav` files. `summary` is the stdout tail.
- `export(args) -> {"name", "target", "export_dir", "files"}`:
  - `target` must be one of godot, unity, unreal, roblox, web or generic,
    otherwise `invalid_args`.
  - `formats` is an optional comma string from wav, flac, ogg and mp3;
    anything else is `invalid_args`. Any format other than wav needs
    `core.which("ffmpeg")`, and without it the call raises
    `audio_tool_missing`.
  - It uses the newest `render_N` with a `master/` folder under the
    work dir, and raises `not_found` if there is none.
  - The output goes to `fresh_dir(export_dir("sfx", name), target)`. It runs
    `export <render> --target T --output <out> [--formats F]`.
  - `files` is a sorted list of POSIX paths relative to the output.

## AU-C: `assetrizz_plugin/audio_music.py` (new)

- `doctor() -> {"text", "music_config"}`:
  - When `core.music_config()` is None, `music_config` is "not set" and
    `text` explains how to set the `music_config` setting.
  - When it is set, it runs `studio.py doctor` with that config and returns
    `text` with `music_config` "set".
  - An invalid setting gives "invalid" and the AudioError message.
- `validate(args) -> {"name", "project", "summary"}`:
  - Takes `name` and an optional `project`, saved as `song.json` in
    `work_dir("music", name)`; with no project and none saved, it raises
    `not_found`.
  - Runs `validate <song>`. `summary` is the parsed JSON stdout.
  - A non-zero exit is `invalid_args`, with the stderr tail.
- `midi(args) -> {"name", "midi"}`:
  - Saves or loads the project as in validate, then validates it.
  - The output is `fresh_dir(export_dir("music", name), "midi")` (create
    that folder) plus `/song.mid`. It runs
    `export-midi <song> --output <mid>` with no config.
  - A non-zero exit is `audio_render_failed`.
- `render(args) -> {"name", "render_dir", "summary"}`:
  - `cfg = core.music_config()`. If it is None, raise `audio_tool_missing`
    with a fix that names the `music_config` setting and music-skill's own
    setup. Never read a config from args.
  - Saves or loads the project, then renders into
    `fresh_dir(work, "render")` with
    `core.run_music(["render", song, "--output", out], config=cfg)`.
  - A non-zero exit is `audio_render_failed`, with the stdout and stderr
    tail in the message.

## AU-D: `assetrizz_plugin/tools.py` (after B and C)

- `TOOL_NAMES = ("assetrizz_search", "assetrizz_scene", "assetrizz_audio")`.
- `AUDIO_OPS = ("doctor", "sfx_recipes", "sfx_render", "sfx_export",
  "music_validate", "music_midi", "music_render")`.
- `SCHEMA_AUDIO`:
  - Properties: `op` (an enum of AUDIO_OPS), `name`, `project` (a string),
    `category`, `recipe`, `target` (an enum), `formats` (a string).
  - `required` is `["op"]`, and `additionalProperties` is false.
  - The description is short. The schema budget is at most +450 o200k over
    970, and `measure_schemas` must count SCHEMA_AUDIO.
- `handle_audio` and `handle_audio_safe`:
  - op=doctor returns `{"status": core.tool_status(), "sfx": ..., "music": ...}`.
    A failing sub-doctor reports `{"error": msg}` instead of failing the call.
  - The other ops map to the B and C functions.
  - Errors use the existing envelope. Add `AudioError` to `_from_exc`, and
    add CODE_FIX entries for `audio_tool_missing` and `audio_render_failed`.
- Add the tool to `tool_specs()` and to registration.
- Add a short "Audio" section to `skills/assetrizz-composer/SKILL.md`.
