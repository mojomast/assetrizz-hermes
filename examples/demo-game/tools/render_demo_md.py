#!/usr/bin/env python3
"""Turn docs/demo/steps.json (written by run_demo.py --keep) into docs/demo.md.

Everything shown is the real call and the real, trimmed result of that run.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = json.load(open(ROOT / "docs" / "demo" / "steps.json"))
STEPS = DATA["steps"]

GROUPS = [
    (0, 6, "1. Find the art", "The agent knows the game needs a hero with a few facings, a pickup, scenery and ground tiles. It searches the catalog, then inspects one asset (size, pivot) before relying on it. These calls read the local library only: nothing is downloaded."),
    (7, 9, "2. Compose the scene", "`assetrizz_scene` takes a compose spec: terrain rectangles, props with positions, and a template that fixes the grid. The first attempt uses a tile the catalog had flagged, and the compiler says so instead of drawing a bad scene. The agent reads the `issues`, swaps in the variant tile and retries."),
    (10, 13, "3. Ask what audio can do here", "`doctor` reports what this machine can do before anything is rendered. Synthesis only needs NumPy, and the web export to Ogg needs FFmpeg. FluidSynth is missing, which matters in step 5. The agent then reads recipe details for the sounds it wants rather than guessing parameter names."),
    (14, 15, "4. Render and export the sound effects", "One project JSON describes all five events (start, step, coin, bump, win) with a seed so the result is repeatable. `sfx_render` writes masters under the plugin data directory, and `sfx_export` rewrites them for the web as Ogg Vorbis."),
    (16, 18, "5. Write the music as MIDI", "The agent validates a small three-track project, then exports it as a Standard MIDI file. `music_render` would turn it into audio through FluidSynth and a SoundFont, which this machine has not been set up for. The plugin says so with a stable code and a fix. It never installs anything. The game plays the MIDI itself, so the loop still works."),
]


def short(value, n=420):
    if isinstance(value, str):
        return value if len(value) <= n else value[:n] + "…"
    if isinstance(value, list):
        return [short(v, n) for v in value]
    if isinstance(value, dict):
        return {k: short(v, n) for k, v in value.items()}
    return value


def expand_args(args):
    out = {}
    for k, v in args.items():
        if k in ("spec", "project") and isinstance(v, str):
            try:
                out[k] = json.loads(v)
                continue
            except ValueError:
                pass
        out[k] = v
    return out


def pretty(obj, indent=0, width=96):
    """JSON with short lists and objects kept on one line."""
    flat = json.dumps(obj, ensure_ascii=False)
    if len(flat) + indent <= width or not isinstance(obj, (dict, list)):
        return flat
    pad = " " * (indent + 2)
    if isinstance(obj, dict):
        body = ",\n".join(f"{pad}{json.dumps(k)}: {pretty(v, indent + 2, width)}" for k, v in obj.items())
        return "{\n" + body + "\n" + " " * indent + "}"
    body = ",\n".join(pad + pretty(v, indent + 2, width) for v in obj)
    return "[\n" + body + "\n" + " " * indent + "]"


def block(obj, lang="json"):
    return f"```{lang}\n{pretty(obj)}\n```"


def compact(obj):
    return json.dumps(obj, ensure_ascii=False)


def step_md(n, s):
    lines = [f"**{s['title']}**", ""]
    if s.get("note"):
        lines += [f"_{s['note']}_", ""]
    args = expand_args(s["args"])
    big = len(compact(args)) > 260
    call = f"`{s['tool']}` " + (f"`{compact(args)}`" if not big else "")
    lines.append(call.strip())
    if big:
        lines += ["", "<details><summary>arguments</summary>", "", block(short(args, 300)), "", "</details>"]
    result = short(s["result"], 520)
    lines += ["", ("Result (trimmed):" if s["ok"] else "Result (an error envelope, which is what the model sees):"), "", block(result), ""]
    return "\n".join(lines)


def main():
    steps = [s for s in STEPS if s.get("args") is not None]
    manifest = next(s for s in STEPS if s.get("manifest"))["manifest"]
    check = next(s for s in STEPS if s.get("before"))
    out = []
    w = out.append
    w("# Demo: an agent adds assets to a game\n")
    w("This page walks through one real run. An agent is given a tiny working game, [Meadow Ranger](../examples/demo-game/), that draws coloured rectangles and makes no sound. It uses the three assetrizz tools to give the game sprites, a composed background, five sound effects and a music loop, then wires them in. Every tool call below is the real call with the real result (long values trimmed with `…`). The run is scripted by [`examples/demo-game/tools/run_demo.py`](../examples/demo-game/tools/run_demo.py) through a stand-in for the Hermes plugin context, so you can regenerate all of it. See [Run it yourself](#run-it-yourself).\n")
    w("## Before\n")
    w("The starting game has placeholder boxes and no audio. The bot plays the same scripted route in both screenshots, three coins in.\n")
    w("![Meadow Ranger before: dark grid with flat boxes for trees and a purple rectangle for the player](demo/game-before.png)\n")
    w("## The prompt\n")
    w("```text\nThe game in examples/demo-game works but looks and sounds like a prototype. Use the assetrizz tools to\nfix that, and keep it small:\n  1. Search the sprite catalog for a hero, a coin pickup, a tree, a chest, a rock and ground tiles. Use the\n     pixel_32 style, and don't download anything.\n  2. Compose one 640x360 meadow scene with a dirt path and put the props on it.\n  3. Check what the audio tool can do on this machine first.\n  4. Make five synthesized sound effects (start, step, coin, bump, win). Synthesis only. No sample libraries.\n     Export them for the web as Ogg.\n  5. Write an 8-bar loop as MIDI. Render it to audio only if the machine can.\n  6. Copy the files into the project, write assets/manifest.json, and check the result.\n```\n")
    w("## Tool calls\n")
    w("The skills the plugin registers (`assetrizz-composer`, `sound-effects`, `music-production`) are loaded by the agent first, so it already knows which recipe ids and compose rules exist. Calls below use the three registered tools: " + ", ".join(f"`{t}`" for t in DATA["tools"]) + ".\n")
    for lo, hi, title, text in GROUPS:
        w(f"### {title}\n")
        w(text + "\n")
        for i in range(lo, hi + 1):
            w(step_md(i + 1, steps[i]))
    w("### 6. Wire it in\n")
    w("The agent copies the produced files into the game, converts nothing, and writes one manifest that tells the game what exists. Missing manifest means the old placeholder game, so the change is safe to ship in steps.\n")
    w("```text\nexamples/demo-game/assets/\n├── manifest.json\n├── scene.png                composed by assetrizz_scene\n├── sprites/{ranger_front,ranger_back,ranger_side,coin}.png\n└── audio/\n    ├── {start,step,coin,bump,win}_NN.ogg   exported by sfx_export (11 files)\n    └── meadow-loop.mid                      exported by music_midi\n```\n")
    w("<details><summary>assets/manifest.json</summary>\n\n" + block(manifest) + "\n\n</details>\n")
    w("`game.js` reads that file at start-up. Sound events pick a random variant, and `midi.js` plays the `.mid` loop with Web Audio oscillators, so no SoundFont is needed in the browser. The code is plain JavaScript with no dependencies.\n")
    w("## After\n")
    w("![Meadow Ranger after: grass scene with a dirt path, oak and pine trees, a chest, a rock, coins and the ranger sprite](demo/game-after.png)\n")
    w("The title card, with the same assets:\n")
    w("![Title card over the composed scene](demo/game-after-title.png)\n")
    w("The composed scene on its own, straight from `assetrizz_scene`:\n")
    w("![The composed 640x360 scene](demo/composed-scene.png)\n")
    w("## What the sounds look like\n")
    w("`sfx.py spectrogram` (bundled with the sound-effects skill) draws the loudness envelope and a log-frequency spectrogram for each sound. A `bump` is a short, low, noisy thump, and a `coin` is three quick rising notes with their overtones. This is how an agent can check a sound without listening to it.\n")
    w("![Spectrograms for the bump and coin sounds](demo/spectrograms.png)\n")
    w("## Checked in a headless browser\n")
    w("The harness loads the game in headless Chrome (dark mode) and reads the state the bot reaches. The same route finishes the game with and without assets, and the assets load without errors:\n")
    w("| Run | Coins | Mode | Images loaded |\n|---|---|---|---|")
    w(f"| before, 3 coins in | {check['before']['coins']} of {check['before']['of']} | {check['before']['mode']} | {check['before']['images']} of {check['before']['imagesWanted']} (no manifest) |")
    w(f"| before, run to the end | {check['before_final']['coins']} of {check['before_final']['of']} | {check['before_final']['mode']} | none |")
    w(f"| after, 3 coins in | {check['after']['coins']} of {check['after']['of']} | {check['after']['mode']} | {check['after']['images']} of {check['after']['imagesWanted']} |")
    w(f"| after, run to the end | {check['final']['coins']} of {check['final']['of']} | {check['final']['mode']} | {check['final']['images']} of {check['final']['imagesWanted']} |")
    w("")
    w("Audio can't be heard headlessly. Ogg files decode (FFmpeg exports them), and the MIDI file parses in the game's own parser. Run the game in a browser to hear it: press Enter on the title card to start the sound.\n")
    w("## Run it yourself\n")
    w("You need a checkout of the [sprite library](https://github.com/mojomast/assetrizz), Python 3.10 or newer with `pip install -e \".[audio]\"` (NumPy), FFmpeg with libvorbis for Ogg and Google Chrome for the screenshots.\n")
    w("```bash\nASSETRIZZ_LIBRARY=/path/to/assetrizz python3 examples/demo-game/tools/run_demo.py --keep\npython3 examples/demo-game/tools/render_demo_md.py        # rewrites this page\npython3 -m http.server -d examples/demo-game 8000        # then open http://127.0.0.1:8000\n```\n")
    w("The harness sets `ASSETRIZZ_OFFLINE=1` and writes its temporary data and export folders under the system temp directory, which it removes at the end. It rewrites `examples/demo-game/assets/`, `docs/demo/` and the audio files, which are committed so you can open the game without running anything.\n")
    w("## What this shows\n")
    w("- The tools return plain JSON envelopes, so a failure (a flagged tile, a missing renderer) tells the agent what to do next.\n- Everything ran offline. Rendering is synthesis in-process, and nothing was downloaded.\n- The agent picks recipes and parameters from the skills' own docs, and doesn't have to invent sound design.\n- The only step the machine could not do was audio from MIDI. The plugin reports that with the code `audio_tool_missing`, and the music still ships as MIDI.\n")
    (ROOT / "docs" / "demo.md").write_text("\n".join(out))
    print("wrote docs/demo.md")


if __name__ == "__main__":
    main()
