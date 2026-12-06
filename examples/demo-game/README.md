# Meadow Ranger

A tiny top-down collect-the-coins game for the [assetrizz demo](../../docs/demo.md). It is plain HTML, CSS and JavaScript with no dependencies.

- With no `assets/manifest.json` (or with `?assets=none`) it runs on placeholder boxes and is silent. That's the "before".
- With the manifest an agent writes in the demo, it draws the composed scene and sprites, plays five sound events and loops a MIDI score. That's the "after". The committed `assets/` folder is the demo's output.

```bash
python3 -m http.server -d examples/demo-game 8000    # then open http://127.0.0.1:8000
```

Click the page or press Enter to start (browsers only allow sound after a key press). Move with WASD or the arrow keys.

| File | What it is |
|---|---|
| `index.html`, `game.js` | The game. `?shot=N&until=K` runs a scripted bot for a deterministic screenshot. |
| `midi.js` | A small MIDI parser and Web Audio oscillator player (about 50 lines). |
| `project/` | The inputs the agent passed to the tools: `meadow-spec.json`, `sfx.json`, `song.json`. |
| `assets/` | What the tools produced, plus `manifest.json`. About 200 KB. |
| `tools/run_demo.py` | Replays the tool calls through the plugin and regenerates `assets/` and `docs/demo/`. |
| `tools/render_demo_md.py` | Writes `docs/demo.md` from the run. |

The sprites and scene are from the assetrizz catalog ([library license](https://github.com/mojomast/assetrizz/blob/v0.1.0/pipeline/LICENSE.txt)). The sounds and the MIDI loop are synthesized and written by the demo, so they have no third-party source.
