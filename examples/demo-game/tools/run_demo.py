#!/usr/bin/env python3
"""Run the assetrizz demo for real and write docs/demo.md plus its pictures.

An "agent" (this script) calls the registered tools, exactly as Hermes would, through a fake plugin
context: assetrizz_search -> assetrizz_scene compose -> assetrizz_audio doctor / sfx_* / music_*, then wires
the produced files into examples/demo-game and takes before/after screenshots with headless Chrome.

Needs: a checkout of the assetrizz library (ASSETRIZZ_LIBRARY), NumPy + Pillow, ffmpeg with libvorbis,
and google-chrome. Nothing is downloaded. Usage:

    ASSETRIZZ_LIBRARY=/path/to/assetrizz python3 examples/demo-game/tools/run_demo.py [--keep]
"""

from __future__ import annotations

import argparse
import functools
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GAME = ROOT / "examples" / "demo-game"
DOCS = ROOT / "docs"
PICS = DOCS / "demo"
PROJECT = GAME / "project"
ASSETS = GAME / "assets"

TMP = Path(tempfile.mkdtemp(prefix="assetrizz-demo-"))
LIB = os.environ.get("ASSETRIZZ_LIBRARY", "")
if not LIB or not (Path(LIB) / "assets").is_dir():
    sys.exit("Set ASSETRIZZ_LIBRARY to a checkout of mojomast/assetrizz (it has an assets/ folder).")
os.environ.update(
    ASSETRIZZ_HOME=str(TMP / "data"), ASSETRIZZ_EXPORT_DIR=str(TMP / "export"), ASSETRIZZ_OFFLINE="1", ASSETRIZZ_ASSET_MODE="on_demand"
)
os.environ.pop("ASSETRIZZ_MUSIC_CONFIG", None)
sys.path.insert(0, str(ROOT))


class Ctx:
    """The slice of the Hermes plugin context the plugin uses."""

    def __init__(self):
        self.tools, self.skills = {}, {}

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = handler

    def register_skill(self, name, path):
        self.skills[name] = path

    def register_system_prompt_section(self, *a, **k):
        pass


def load_plugin() -> Ctx:
    spec = importlib.util.spec_from_file_location("assetrizz_entry", ROOT / "__init__.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ctx = Ctx()
    mod.register(ctx)
    return ctx


CTX = load_plugin()
STEPS: list[dict] = []


def scrub(text: str) -> str:
    for real, label in ((str(TMP / "data"), "<plugin data>"), (str(TMP / "export"), "<export dir>"), (str(Path(LIB).resolve()), "<library>"), (str(TMP), "<tmp>"), (str(ROOT), "<plugin>")):
        text = text.replace(real, label)
    return text


def call(tool: str, args: dict, title: str, note: str = "", trim=None, expect_fail: bool = False):
    raw = CTX.tools[tool](args)
    assert isinstance(raw, str), "handlers return JSON strings"
    result = json.loads(raw)
    if not result.get("ok") and not expect_fail:
        print("FAILED", tool, args.get("op"), result.get("code"), str(result.get("error"))[:300], file=sys.stderr)
    try:
        shown = trim(result) if trim else result
    except KeyError:
        shown = result
    STEPS.append({"tool": tool, "args": args, "result": json.loads(scrub(json.dumps(shown))), "ok": result.get("ok"), "title": title, "note": note})
    return result


# ---------------------------------------------------------------- headless browser
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(GAME))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


CHROME = ["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-dark-mode",
          "--blink-settings=preferredColorScheme=1", "--window-size=1320,840", "--virtual-time-budget=6000"]


def chrome_state(url: str) -> dict:
    out = subprocess.run(CHROME + ["--dump-dom", url], capture_output=True, text=True, timeout=90).stdout
    m = re.search(r'<pre id="state"[^>]*>(\{.*?\})</pre>', out)
    assert m, "game did not report a state: " + out[-300:]
    return json.loads(m.group(1))


def shot(url: str, dest: Path):
    raw = TMP / "shot.png"
    subprocess.run(CHROME + [f"--screenshot={raw}", url], capture_output=True, timeout=90)
    from PIL import Image

    im = Image.open(raw).convert("RGB")
    im = im.crop((10, 0, 1310, 824)).resize((975, 618), Image.LANCZOS)
    im.quantize(colors=160, method=Image.MEDIANCUT, dither=Image.NONE).save(dest, optimize=True)


def pick(items, keys=("id", "slug", "width", "height")):
    return [{k: i.get(k) for k in keys} for i in items]


# ---------------------------------------------------------------- the run
def main(keep: bool):
    from PIL import Image

    PICS.mkdir(parents=True, exist_ok=True)
    if ASSETS.exists():
        shutil.rmtree(ASSETS)
    srv = serve()
    base = f"http://127.0.0.1:{srv.server_address[1]}/index.html"

    # 0. before: no assets.
    before_state = chrome_state(base + "?shot=3000&until=3")
    before_final = chrome_state(base + "?shot=6000&until=5")
    shot(base + "?shot=3000&until=3", PICS / "game-before.png")
    shot(base + "?shot=0&title=1", PICS / "game-before-title.png")

    # 1. search for sprites
    call("assetrizz_search", {"op": "stats"}, "How big is the catalog?", trim=lambda r: {"ok": r["ok"], "asset_mode": r["asset_mode"], "catalog": r["catalog"], "total_ok": r["total_ok"], "styles": r["styles"][:3] + ["…"]})
    found = {}
    for q, extra, label in (("ranger", {"style": "pixel_32"}, "a hero with four facings"), ("coin", {"style": "pixel_32"}, "a pickup"), ("oak tree", {"style": "pixel_32"}, "scenery"), ("grass", {"style": "pixel_32", "category": "tiles"}, "ground tiles"), ("dirt path", {"style": "pixel_32", "category": "tiles"}, "a path")):
        args = {"op": "search", "q": q, "limit": 4, **extra}
        r = call("assetrizz_search", args, f"Search: {label}", trim=lambda r: {"ok": r["ok"], "total": r["total"], "items": pick(r["items"])})
        found[q] = r["items"]
    call("assetrizz_search", {"op": "get", "slug": "pixel_32/characters/humanoid/ranger_side"}, "Inspect one asset before using it",
         trim=lambda r: {"ok": r["ok"], "asset": {k: r["asset"].get(k) for k in ("id", "slug", "width", "height", "has_alpha", "pivot")}})

    # 2. compose the scene (first attempt fails on purpose-found data: a flagged tile)
    spec = json.loads((PROJECT / "meadow-spec.json").read_text())
    bad = json.loads(json.dumps(spec))
    bad["terrain"][1]["tile"] = "tiles/floor/dirt_path_base"
    r = call("assetrizz_scene", {"op": "compose", "spec": json.dumps(bad, separators=(",", ":"))}, "Compose the meadow (first try)",
             "The compiler refuses a tile the catalog flagged and says what to use instead.", trim=lambda r: {k: r.get(k) for k in ("ok", "error", "code", "fix", "issues")}, expect_fail=True)
    assert r["ok"] is False
    scene = call("assetrizz_scene", {"op": "compose", "spec": json.dumps(spec, separators=(",", ":"))}, "Compose the meadow (fixed)",
                 trim=lambda r: {"ok": r["ok"], "png": r["png"], "width": r["width"], "height": r["height"], "layers": len(r.get("scene", {}).get("layers", [])) or r.get("layer_count"), "issues": r["issues"]})
    assert scene["ok"], scene
    scene_png = Path(scene["png"])
    listed = call("assetrizz_scene", {"op": "list"}, "List the layers", trim=lambda r: {"ok": r["ok"], "layer_count": r["scene"]["layer_count"], "layers": [{k: l[k] for k in ("id", "slug", "x", "y", "z")} for l in r["scene"]["layers"][:3]] + ["…"]})
    layers = listed["scene"]["layers"]

    # 3. audio doctor
    call("assetrizz_audio", {"op": "doctor"}, "What can the audio tool use here?",
         trim=lambda r: {"ok": r["ok"], "status": {k: r["status"][k] for k in ("numpy", "ffmpeg", "fluidsynth", "music_config", "sfx_library")}, "sfx": {"text": "\n".join(r["sfx"].get("text", "").splitlines()[:4]) + "\n…"}, "music": {"music_config": r["music"].get("music_config")}})

    # 4. sound effects
    sfx_text = (PROJECT / "sfx.json").read_text()
    sfx_project = json.loads(sfx_text)
    for rec in ("ui.confirm", "retro.coin"):
        call("assetrizz_audio", {"op": "sfx_recipes", "recipe": rec}, f"Read the {rec} recipe", trim=lambda r: {"ok": r["ok"], "text": "\n".join(r["text"].splitlines()[:6]) + "\n…"})
    call("assetrizz_audio", {"op": "sfx_recipes", "category": "impact"}, "List the impact recipes", trim=lambda r: {"ok": r["ok"], "recipes": re.findall(r"^(\w+\.\w+) \(", r["text"], re.M)})
    r = call("assetrizz_audio", {"op": "sfx_render", "name": "meadow_sfx", "project": json.dumps(sfx_project, separators=(",", ":"))}, "Render five game sounds (synthesis only)",
             trim=lambda r: {"ok": r["ok"], "name": r["name"], "render_dir": r["render_dir"], "masters": [Path(m).name for m in r["masters"]], "exit": r["exit"], "summary": "\n".join(r["summary"].splitlines()[:3]) + "\n…"})
    assert r["ok"], r
    render_dir = Path(r["render_dir"])
    e = call("assetrizz_audio", {"op": "sfx_export", "name": "meadow_sfx", "target": "web", "formats": "ogg"}, "Export for the web as Ogg",
             trim=lambda r: {k: r.get(k) for k in ("ok", "name", "target", "export_dir", "files")})
    assert e["ok"], e
    export_dir = Path(e["export_dir"])
    from assetrizz_plugin import audio_core as core

    spec_run = core.run_sfx(["spectrogram", str(render_dir), "--output", str(TMP / "spec"), "--sound", "coin", "--sound", "bump"])
    assert spec_run["exit"] == 0, spec_run

    # 5. music
    song_text = (PROJECT / "song.json").read_text()
    song = json.loads(song_text)
    trimmed_song = json.loads(song_text)
    for t in trimmed_song["tracks"]:
        t["notes"] = t["notes"][:2] + ["…"]
        t["performance"] = "…"
    note = "Project trimmed here; the full file is examples/demo-game/project/song.json"
    call("assetrizz_audio", {"op": "music_validate", "name": "meadow_loop", "project": "<song.json: 3 tracks, 8 bars, 89 notes>"} if False else {"op": "music_validate", "name": "meadow_loop", "project": json.dumps(song, separators=(",", ":"))}, "Validate the loop",
         note, trim=lambda r: {"ok": r["ok"], "name": r["name"], "project": r["project"], "summary": r["summary"]})
    m = call("assetrizz_audio", {"op": "music_midi", "name": "meadow_loop"}, "Export the loop as MIDI (project already saved under that name)", trim=lambda r: r)
    assert m["ok"], m
    mr = call("assetrizz_audio", {"op": "music_render", "name": "meadow_loop"}, "Try an audio render (this machine has no FluidSynth setup)", trim=lambda r: r, expect_fail=True)
    assert mr["ok"] is False and mr["code"] == "audio_tool_missing"

    # 6. wire the assets into the game
    (ASSETS / "sprites").mkdir(parents=True)
    (ASSETS / "audio").mkdir()
    shutil.copy(scene_png, ASSETS / "scene.png")
    wanted = {"ranger_front": "pixel_32/characters/humanoid/ranger_front", "ranger_back": "pixel_32/characters/humanoid/ranger_back", "ranger_side": "pixel_32/characters/humanoid/ranger_side", "coin": "pixel_32/icons/valuable/gold_coin_plain"}
    for key, slug in wanted.items():
        shutil.copy(Path(LIB) / "assets" / f"{slug}.png", ASSETS / "sprites" / f"{key}.png")
    sounds: dict[str, list[str]] = {}
    for f in sorted((export_dir / "sfx").glob("*.ogg")):
        shutil.copy(f, ASSETS / "audio" / f.name)
        sounds.setdefault(re.sub(r"_\d+$", "", f.stem), []).append(f"assets/audio/{f.name}")
    shutil.copy(Path(m["midi"]), ASSETS / "audio" / "meadow-loop.mid")
    solids = []
    for lay in layers:
        if "/props/object/" in lay["slug"] or "/foliage/" in lay["slug"]:
            w = 64 * lay["scale"]
            h = 64 * lay["scale"]
            solids.append([round(lay["x"] + w * 0.3), round(lay["y"] + h - 14), round(w * 0.4), 12])
    coins = [[130, 300], [210, 120], [330, 60], [500, 190], [560, 310]]
    manifest = {"scene": "assets/scene.png", "sprites": {k: f"assets/sprites/{k}.png" for k in wanted}, "sounds": sounds, "music": "assets/audio/meadow-loop.mid",
                "level": {"start": [320, 300], "solids": solids, "coins": coins}}
    (ASSETS / "manifest.json").write_text(json.dumps(manifest, indent=1))
    STEPS.append({"tool": "(shell)", "title": "Copy the files and write the manifest", "manifest": manifest})

    after_state = chrome_state(base + "?shot=3000&until=3")
    final_state = chrome_state(base + "?shot=6000&until=5")
    shot(base + "?shot=3000&until=3", PICS / "game-after.png")
    shot(base + "?shot=0&title=1", PICS / "game-after-title.png")
    scene_img = Image.open(scene_png).convert("RGB")
    scene_img.quantize(colors=96, dither=Image.NONE).save(PICS / "composed-scene.png", optimize=True)
    # spectrograms: stack the two pictures, keep them small and dark
    pics = sorted((TMP / "spec").glob("*.png"))
    ims = [Image.open(p).convert("RGB") for p in pics]
    from PIL import ImageDraw
    big = [im.resize((im.width * 2, im.height * 2), Image.LANCZOS) for im in ims]
    gap, head = 24, 44
    fig = Image.new("RGB", (sum(b.width for b in big) + gap * (len(big) + 1), max(b.height for b in big) + head + gap), (10, 12, 24))
    d = ImageDraw.Draw(fig)
    x = gap
    for p, b in zip(pics, big):
        d.text((x, 14), f"{p.stem.split('_')[0]}  (level envelope above, log-frequency spectrogram below)", fill=(190, 200, 230))
        fig.paste(b, (x, head))
        x += b.width + gap
    fig.quantize(colors=128, dither=Image.NONE).save(PICS / "spectrograms.png", optimize=True)

    STEPS.append({"tool": "(headless Chrome)", "title": "Check the game", "before": before_state, "before_final": before_final, "after": after_state, "final": final_state})
    json.dump({"steps": STEPS, "tools": sorted(CTX.tools), "skills": sorted(CTX.skills)}, open(TMP / "steps.json", "w"), indent=1)
    shutil.copy(TMP / "steps.json", ROOT / "docs" / "demo" / "steps.json") if keep else None
    shutil.rmtree(TMP, ignore_errors=True)
    print(json.dumps({"before": before_state, "before_final": before_final, "after": after_state, "final": final_state}))
    srv.shutdown()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="also keep the raw steps JSON in docs/demo/")
    a = ap.parse_args()
    try:
        main(a.keep)
    finally:
        print("temp:", TMP, file=sys.stderr)
