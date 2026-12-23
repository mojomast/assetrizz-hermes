"""Shared plumbing for the vendored audio skills.

The plugin bundles two MIT-licensed agent skills by owoevan-dev, pinned to
exact upstream commits (see skills/VENDORED.md):

* ``skills/sound-effects`` (sfx-skill): synthesized game sound effects.
* ``skills/music-production`` (music-skill): instrumental music as notes.

This module runs their own command-line entry points in-process, keeps every
file it writes under the plugin data directory (``<data>/audio``) or the
export directory (``<export>/audio``), and never downloads anything. Sample
libraries, sound banks, FluidSynth, FFmpeg and Surge XT are the user's own
optional installs: the tools report them through op=doctor and never install
or fetch them. Paths never come from tool arguments: a tool names a project
with a short ``name`` and passes the project JSON as a string.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

from assetrizz_plugin.config import _hermes_setting, resolve_export_dir
from assetrizz_plugin.paths import PathError, confine, data_home, refuse_denied_write, require_non_root

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = PLUGIN_ROOT / "skills"

SFX_SKILL = "sound-effects"
MUSIC_SKILL = "music-production"
SFX_UPSTREAM = "owoevan-dev/sfx-skill"
MUSIC_UPSTREAM = "owoevan-dev/music-skill"
SFX_PIN = "03c0d295b3e7ed5e0b5d51a37b34d178cd4d3a31"
MUSIC_PIN = "31d6949a4856c6c8a98e735b5886e55dd0af7876"
KINDS = ("sfx", "music")

NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
MAX_PROJECT_BYTES = 512_000
MAX_OUTPUT_CHARS = 4000
ENV_MUSIC_CONFIG = "ASSETRIZZ_MUSIC_CONFIG"
ENV_SFX_LIBRARY = "ASSETRIZZ_SFX_LIBRARY"

_RUN_LOCK = threading.Lock()


class AudioError(ValueError):
    """A refused audio call: bad name or project, a missing optional tool, or a failed run."""

    def __init__(self, message: str, *, code: str = "invalid_args", fix: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.fix = fix


def validate_name(name: Any) -> str:
    """A project name: lower-case letter first, then letters, digits, _ or -, at most 48."""
    text = str(name or "").strip()
    if not NAME_RE.match(text):
        raise AudioError(
            f"name must match {NAME_RE.pattern} (got {text[:60]!r}).",
            code="invalid_args",
            fix="Pass a short lower-case name such as ui_set or forest_loop.",
        )
    return text


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise AudioError(f"Unknown audio kind {kind!r}.", code="invalid_args", fix="Use sfx or music.")
    return kind


def audio_home() -> Path:
    """``<plugin data>/audio``, created on demand and confined to the data root."""
    root = data_home()
    path = confine(root / "audio", root, label="audio home")
    path.mkdir(parents=True, exist_ok=True)
    return path


def work_dir(kind: str, name: str) -> Path:
    """Per-project working folder ``<data>/audio/<kind>/<name>``."""
    home = audio_home()
    path = confine(home / _kind(kind) / validate_name(name), home, label="audio project")
    refuse_denied_write(path, label="audio project")
    path.mkdir(parents=True, exist_ok=True)
    return path


def export_dir(kind: str, name: str) -> Path:
    """Per-project export folder ``<export_dir>/audio/<kind>/<name>``."""
    base = resolve_export_dir()
    path = confine(base / "audio" / _kind(kind) / validate_name(name), base, label="audio export")
    refuse_denied_write(path, label="audio export")
    path.mkdir(parents=True, exist_ok=True)
    return path


def fresh_dir(parent: Path, prefix: str) -> Path:
    """The first ``<prefix>_<n>`` under ``parent`` that does not exist yet (not created)."""
    parent = require_non_root(parent, label="audio folder")
    for index in range(1, 10_000):
        candidate = parent / f"{prefix}_{index}"
        if not candidate.exists() and not candidate.is_symlink():
            return confine(candidate, parent, label="audio output")
    raise AudioError(
        f"Too many {prefix} folders under {parent.name}.",
        code="invalid_args",
        fix="Start a new project name.",
    )


def parse_project(text: Any) -> dict[str, Any]:
    """Decode a project JSON string (an object, at most MAX_PROJECT_BYTES)."""
    if isinstance(text, dict):
        text = json.dumps(text)
    if not isinstance(text, str) or not text.strip():
        raise AudioError(
            "project must be a JSON object string.",
            code="invalid_args",
            fix="Pass the whole project file as one JSON string in project.",
        )
    if len(text.encode("utf-8")) > MAX_PROJECT_BYTES:
        raise AudioError(
            f"project is larger than {MAX_PROJECT_BYTES} bytes.",
            code="payload_too_large",
            fix="Split the set into smaller projects.",
        )
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AudioError(
            f"project is not valid JSON: {exc.msg}.",
            code="invalid_args",
            fix="Pass one JSON object string, not a path.",
        ) from exc
    if not isinstance(data, dict):
        raise AudioError("project must decode to a JSON object.", code="invalid_args", fix="Pass one JSON object.")
    return data


def write_project(work: Path, project: Any, filename: str) -> Path:
    """Write a parsed project into ``work/filename`` atomically and return its path."""
    data = parse_project(project)
    if "/" in filename or "\\" in filename or filename.startswith("."):
        raise PathError(f"Bad project file name {filename!r}.", code="path_escape")
    target = confine(work / filename, work, label="project file")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)
    return target


def existing_project(work: Path, filename: str) -> Path:
    """The project file saved earlier in ``work``, or AudioError not_found."""
    target = confine(work / filename, work, label="project file")
    if not target.is_file():
        raise AudioError(
            f"No saved project {filename} for this name yet.",
            code="not_found",
            fix="Pass project (the JSON string) to save it first.",
        )
    return target


def skill_scripts(skill: str) -> Path:
    """The vendored skill's scripts folder; AudioError audio_skill_missing if absent."""
    if skill not in (SFX_SKILL, MUSIC_SKILL):
        raise AudioError(f"Unknown skill {skill!r}.", code="invalid_args")
    path = SKILLS_DIR / skill / "scripts"
    if not path.is_dir():
        raise AudioError(
            f"The bundled {skill} skill is missing from this install.",
            code="audio_skill_missing",
            fix="Reinstall the assetrizz plugin.",
        )
    return path


def numpy_version() -> str | None:
    try:
        import numpy  # type: ignore
    except Exception:
        return None
    return str(getattr(numpy, "__version__", "unknown"))


def require_numpy() -> None:
    if numpy_version() is None:
        raise AudioError(
            "NumPy is not installed, and the audio tools need it.",
            code="audio_tool_missing",
            fix='Install the audio extra: pip install "hermes-assetrizz[audio]" (or numpy).',
        )


def _import_entry(skill: str, module: str):
    scripts = str(skill_scripts(skill))
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module(module)


def _tail(text: str, limit: int | None = None) -> str:
    limit = MAX_OUTPUT_CHARS if limit is None else max(1, int(limit))
    text = text.strip()
    if len(text) <= limit:
        return text
    return "..." + text[-limit:]


def run_sfx(argv: list[str], max_chars: int | None = None) -> dict[str, Any]:
    """Run ``sfx.py <argv>`` in-process. Paths in argv must be absolute and already confined.

    ``max_chars`` caps the stdout/stderr tails (default MAX_OUTPUT_CHARS)."""
    require_numpy()
    with _RUN_LOCK:
        mod = _import_entry(SFX_SKILL, "sfx")
        out, err = io.StringIO(), io.StringIO()
        code: int = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                result = mod.main([str(a) for a in argv])
                code = int(result or 0)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
            except Exception as exc:  # a vendored script's failure must never take the host down
                print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
                code = 2
    return {"exit": code, "stdout": _tail(out.getvalue(), max_chars), "stderr": _tail(err.getvalue(), max_chars)}


def run_music(argv: list[str], config: Path | None = None) -> dict[str, Any]:
    """Run ``studio.py <argv>`` in-process. ``config`` is only ever music_config(), never a tool argument."""
    require_numpy()
    with _RUN_LOCK:
        mod = _import_entry(MUSIC_SKILL, "studio")
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                args = mod.build_parser().parse_args([str(a) for a in argv])
                if hasattr(args, "config"):
                    args.config = config
                mod.config_beside(args)
                mod.main(args)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
            except Exception as exc:  # a vendored script's failure must never take the host down
                print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
                code = 2
    return {"exit": code, "stdout": _tail(out.getvalue()), "stderr": _tail(err.getvalue())}


def _setting_path(env: str, key: str) -> Path | None:
    raw = os.environ.get(env)
    if not (raw and str(raw).strip()):
        raw = _hermes_setting(key)
    if not raw or str(raw).strip().lower() in ("", "none"):
        return None
    return require_non_root(Path(str(raw).strip()).expanduser(), label=key)


def music_config() -> Path | None:
    """The user's own music-skill renderer configuration (bootstrap.py output), or None.

    Set only by the user (plugin setting music_config or ASSETRIZZ_MUSIC_CONFIG). It names the
    FluidSynth and FFmpeg programs a music render starts, so a tool argument can never choose it.
    """
    path = _setting_path(ENV_MUSIC_CONFIG, "music_config")
    if path is not None and not path.is_file():
        raise AudioError(
            "The music_config setting does not name a file.",
            code="audio_tool_missing",
            fix="Point music_config at the configuration music-skill's bootstrap.py wrote, or clear it.",
        )
    return path


def sfx_library() -> Path | None:
    """The user's own sound-effects sample library folder (setting sfx_library), or None."""
    path = _setting_path(ENV_SFX_LIBRARY, "sfx_library")
    if path is not None and not path.is_dir():
        return None
    return path


def which(program: str) -> str | None:
    found = shutil.which(program)
    return "found" if found else None


def tool_status() -> dict[str, Any]:
    """What the audio tools can use right now. Reports only; installs and downloads nothing."""
    try:
        cfg = music_config()
        cfg_state = "set" if cfg else "not set"
    except AudioError:
        cfg_state = "invalid"
    return {
        "numpy": numpy_version(),
        "ffmpeg": which("ffmpeg"),
        "fluidsynth": which("fluidsynth"),
        "music_config": cfg_state,
        "sfx_library": "set" if sfx_library() else "not set",
        "skills": {
            SFX_SKILL: {"upstream": SFX_UPSTREAM, "pin": SFX_PIN, "present": (SKILLS_DIR / SFX_SKILL / "scripts").is_dir()},
            MUSIC_SKILL: {"upstream": MUSIC_UPSTREAM, "pin": MUSIC_PIN, "present": (SKILLS_DIR / MUSIC_SKILL / "scripts").is_dir()},
        },
        "not_bundled": [
            "Surge XT, Surge XT Effects and pedalboard (GPL; music-skill's own setup installs them)",
            "music-skill's GPL Surge hosts (scripts/surge_host.py, scripts/surgefx_host.py)",
            "sound banks, FSD50K recordings and any sample library",
        ],
    }


def rel(path: Path, root: Path) -> str:
    return confine(path, root).relative_to(root.resolve()).as_posix()
