"""Tool-facing API for the vendored sound-effects skill.

Callers pass a short project name and an optional project JSON string; paths
never come from arguments, every write goes through ``audio_core`` and every
argv path is absolute. Nothing is downloaded, installed or run from the
skills' setup commands, and a failed run becomes an ``AudioError``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from assetrizz_plugin import audio_core as core

CATEGORY_RE = re.compile(r"^[a-z]+$")
RECIPE_RE = re.compile(r"^[a-z]+\.[a-z0-9_]+$")
RENDER_RE = re.compile(r"^render_(\d+)$")
TARGETS = ("godot", "unity", "unreal", "roblox", "web", "generic")
FORMATS = ("wav", "flac", "ogg", "mp3")
PROJECT_FILE = "project.json"
RECIPE_OUTPUT_CHARS = 100_000


def _text(result: dict[str, Any]) -> str:
    stdout = str(result.get("stdout") or "").strip()
    stderr = str(result.get("stderr") or "").strip()
    if stdout and stderr:
        return f"{stdout}\n{stderr}"
    return stdout or stderr


def _failure(action: str, result: dict[str, Any]) -> core.AudioError:
    detail = _text(result)
    return core.AudioError(
        f"sfx.py {action} failed (exit {result.get('exit')}): {detail}",
        code="audio_render_failed",
        fix="Fix the project JSON or the export options, then try again.",
    )


def _run_recipes(argv: list[str]) -> dict[str, Any]:
    """Recipe listings are long; keep the whole text instead of the global 4000-char tail."""
    original = core.MAX_OUTPUT_CHARS
    core.MAX_OUTPUT_CHARS = max(original, RECIPE_OUTPUT_CHARS)
    try:
        return core.run_sfx(argv)
    finally:
        core.MAX_OUTPUT_CHARS = original


def _samples() -> list[str]:
    library = core.sfx_library()
    return ["--samples", str(library)] if library else []


def doctor() -> dict[str, str]:
    """Report the sound-effects toolchain without changing anything."""
    result = core.run_sfx(["doctor"] + (["--library", str(core.sfx_library())] if core.sfx_library() else []))
    return {"text": _text(result)}


def recipes(args: dict[str, Any] | None) -> dict[str, str]:
    """List sound-effect recipes, optionally filtered by category and/or name."""
    args = args or {}
    argv = ["recipes"]
    category = args.get("category")
    if category is not None:
        if not isinstance(category, str) or not CATEGORY_RE.match(category):
            raise core.AudioError(
                "category must be lower-case letters only.",
                code="invalid_args",
                fix="Use a category such as ui, retro, scifi, magic, impact or ambience.",
            )
        argv += ["--category", category]
    recipe = args.get("recipe")
    if recipe is not None:
        if not isinstance(recipe, str) or not RECIPE_RE.match(recipe):
            raise core.AudioError(
                "recipe must look like category.name.",
                code="invalid_args",
                fix="Pass a recipe such as ui.confirm.",
            )
        argv += ["--name", recipe]
    return {"text": _text(_run_recipes(argv))}


def render(args: dict[str, Any] | None) -> dict[str, Any]:
    """Synthesize a project's sounds into a new render folder."""
    args = args or {}
    name = core.validate_name(args.get("name"))
    work = core.work_dir("sfx", name)
    project = args.get("project")
    if project is not None:
        path = core.write_project(work, project, PROJECT_FILE)
    else:
        path = core.existing_project(work, PROJECT_FILE)
    out = core.fresh_dir(work, "render")
    result = core.run_sfx(["render", str(path), "--output", str(out)] + _samples())
    if result.get("exit"):
        raise _failure("render", result)
    masters = sorted(str(p) for p in (out / "master").glob("*.wav"))
    return {
        "name": name,
        "render_dir": str(out),
        "masters": masters,
        "exit": result.get("exit"),
        "summary": str(result.get("stdout") or ""),
    }


def _target(args: dict[str, Any]) -> str:
    target = args.get("target")
    if target not in TARGETS:
        raise core.AudioError(
            f"target must be one of {', '.join(TARGETS)}.",
            code="invalid_args",
            fix="Pass a target such as godot or generic.",
        )
    return target


def _formats(args: dict[str, Any]) -> str:
    raw = args.get("formats")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise core.AudioError(
            "formats must be a comma-separated string.",
            code="invalid_args",
            fix="Use wav, flac, ogg or mp3.",
        )
    chosen = [part.strip() for part in raw.split(",")]
    if not chosen or any(part not in FORMATS for part in chosen):
        raise core.AudioError(
            f"formats must be a comma-separated subset of {', '.join(FORMATS)}.",
            code="invalid_args",
            fix="Use wav, flac, ogg or mp3.",
        )
    if any(part != "wav" for part in chosen) and not core.which("ffmpeg"):
        raise core.AudioError(
            "FFmpeg is needed for flac, ogg and mp3 exports.",
            code="audio_tool_missing",
            fix="Install FFmpeg or export only wav.",
        )
    return ",".join(chosen)


def _newest_render(work: Path) -> Path:
    best: tuple[int, Path] | None = None
    for child in work.iterdir():
        match = RENDER_RE.match(child.name)
        if not match or not (child / "master").is_dir():
            continue
        number = int(match.group(1))
        if best is None or number > best[0]:
            best = (number, child)
    if best is None:
        raise core.AudioError(
            "No render with a master folder exists for this name yet.",
            code="not_found",
            fix="Run sfx render for this name first.",
        )
    return best[1]


def export(args: dict[str, Any] | None) -> dict[str, Any]:
    """Export the newest render as files for a game engine."""
    args = args or {}
    name = core.validate_name(args.get("name"))
    target = _target(args)
    formats = _formats(args)
    work = core.work_dir("sfx", name)
    render_dir = _newest_render(work)
    out = core.fresh_dir(core.export_dir("sfx", name), target)
    argv = ["export", str(render_dir), "--target", target, "--output", str(out)]
    if formats:
        argv += ["--formats", formats]
    result = core.run_sfx(argv)
    if result.get("exit"):
        raise _failure("export", result)
    files = sorted(core.rel(path, out) for path in out.rglob("*") if path.is_file())
    return {
        "name": name,
        "target": target,
        "export_dir": str(out),
        "files": files,
    }
