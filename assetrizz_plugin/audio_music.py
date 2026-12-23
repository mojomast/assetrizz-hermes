"""The bundled music-production skill as plugin calls: validate, MIDI and render.

Every path comes from ``audio_core``; a tool names a project with a short
``name`` and passes the project JSON as a string. Rendering needs the user's
own music-skill configuration (setting ``music_config``, written by the
skill's ``bootstrap.py``), which names FluidSynth and FFmpeg: this module
never installs or downloads them and never takes a configuration from a tool
argument.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from assetrizz_plugin import audio_core as core

SONG_FILE = "song.json"

_MISSING_CONFIG_TEXT = (
    "The music_config setting is not set. Rendering music needs the renderer "
    "configuration written by music-skill's own bootstrap.py (references/setup.md); "
    "set the music_config plugin setting to that file. The plugin never installs "
    "FluidSynth or FFmpeg."
)


def _project(args: dict[str, Any]) -> tuple[str, Path, Path]:
    """The validated name, its work folder, and the saved song project."""
    name = core.validate_name(args.get("name"))
    work = core.work_dir("music", name)
    project = args.get("project")
    if project:
        song = core.write_project(work, project, SONG_FILE)
    else:
        song = core.existing_project(work, SONG_FILE)
    return name, work, song


def _validate_song(song: Path) -> dict[str, Any]:
    result = core.run_music(["validate", str(song)])
    if result["exit"] != 0:
        raise core.AudioError(
            f"music-skill refused the project: {result['stderr']}",
            code="invalid_args",
            fix="Correct the song fields validate names, then save the project again.",
        )
    return result


def doctor() -> dict[str, str]:
    """Report the user's music renderer setup, without installing anything."""
    try:
        cfg = core.music_config()
    except core.AudioError as exc:
        return {"text": str(exc), "music_config": "invalid"}
    if cfg is None:
        return {"text": _MISSING_CONFIG_TEXT, "music_config": "not set"}
    result = core.run_music(["doctor"], config=cfg)
    text = result["stdout"] if result["exit"] == 0 else (result["stderr"] or result["stdout"])
    return {"text": text.strip(), "music_config": "set"}


def validate(args: dict[str, Any]) -> dict[str, Any]:
    """Check a song project and return the size music-skill reports."""
    name, _, song = _project(args)
    result = _validate_song(song)
    try:
        summary = json.loads(result["stdout"])
    except json.JSONDecodeError as exc:
        raise core.AudioError(
            f"music-skill validate printed no JSON summary: {exc.msg}.",
            code="audio_render_failed",
            fix="Reinstall the assetrizz plugin; the bundled music skill is unexpected.",
        ) from exc
    return {"name": name, "project": str(song), "summary": summary}


def midi(args: dict[str, Any]) -> dict[str, Any]:
    """Validate a song and export its score as a standard MIDI file."""
    validation = validate(args)
    name = validation["name"]
    song = Path(validation["project"])
    out = core.fresh_dir(core.export_dir("music", name), "midi")
    out.mkdir()
    mid = out / "song.mid"
    result = core.run_music(["export-midi", str(song), "--output", str(mid)])
    if result["exit"] != 0:
        raise core.AudioError(
            f"music-skill export-midi failed: {result['stderr'] or result['stdout']}",
            code="audio_render_failed",
            fix="Validate the project first; the bundled music skill reported the failure above.",
        )
    return {"name": name, "midi": str(mid)}


def render(args: dict[str, Any]) -> dict[str, Any]:
    """Render a song to audio with the user's own renderer configuration."""
    cfg = core.music_config()
    if cfg is None:
        raise core.AudioError(
            "Rendering music needs the user's music-skill renderer configuration.",
            code="audio_tool_missing",
            fix=(
                "Set the music_config plugin setting to the configuration music-skill's own "
                "bootstrap.py wrote (references/setup.md). The plugin never installs FluidSynth "
                "or FFmpeg, and never takes a configuration from tool arguments."
            ),
        )
    name, work, song = _project(args)
    out = core.fresh_dir(work, "render")
    result = core.run_music(["render", str(song), "--output", str(out)], config=cfg)
    if result["exit"] != 0:
        detail = "\n".join(part for part in (result["stdout"], result["stderr"]) if part.strip())
        raise core.AudioError(
            f"music-skill render failed: {detail}" if detail else "music-skill render failed.",
            code="audio_render_failed",
            fix="Check the renderer configuration and the project; music-skill reported the failure above.",
        )
    return {"name": name, "render_dir": str(out), "summary": result["stdout"]}
