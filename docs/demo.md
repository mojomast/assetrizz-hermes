# Demo: an agent adds assets to a game

This page walks through one real run. An agent is given a tiny working game, [Meadow Ranger](../examples/demo-game/), that draws coloured rectangles and makes no sound. It uses the three assetrizz tools to give the game sprites, a composed background, five sound effects and a music loop, then wires them in. Every tool call below is the real call with the real result (long values trimmed with `…`). The run is scripted by [`examples/demo-game/tools/run_demo.py`](../examples/demo-game/tools/run_demo.py) through a stand-in for the Hermes plugin context, so you can regenerate all of it. See [Run it yourself](#run-it-yourself).

## Before

The starting game has placeholder boxes and no audio. The bot plays the same scripted route in both screenshots, three coins in.

![Meadow Ranger before: dark grid with flat boxes for trees and a purple rectangle for the player](demo/game-before.png)

## The prompt

```text
The game in examples/demo-game works but looks and sounds like a prototype. Use the assetrizz tools to
fix that, and keep it small:
  1. Search the sprite catalog for a hero, a coin pickup, a tree, a chest, a rock and ground tiles. Use the
     pixel_32 style, and don't download anything.
  2. Compose one 640x360 meadow scene with a dirt path and put the props on it.
  3. Check what the audio tool can do on this machine first.
  4. Make five synthesized sound effects (start, step, coin, bump, win). Synthesis only. No sample libraries.
     Export them for the web as Ogg.
  5. Write an 8-bar loop as MIDI. Render it to audio only if the machine can.
  6. Copy the files into the project, write assets/manifest.json, and check the result.
```

## Tool calls

The skills the plugin registers (`assetrizz-composer`, `sound-effects`, `music-production`) are loaded by the agent first, so it already knows which recipe ids and compose rules exist. Calls below use the three registered tools: `assetrizz_audio`, `assetrizz_scene`, `assetrizz_search`.

### 1. Find the art

The agent knows the game needs a hero with a few facings, a pickup, scenery and ground tiles. It searches the catalog, then inspects one asset (size, pivot) before relying on it. These calls read the local library only: nothing is downloaded.

**How big is the catalog?**

`assetrizz_search` `{"op": "stats"}`

Result (trimmed):

```json
{
  "ok": true,
  "asset_mode": "on_demand",
  "catalog": "local",
  "total_ok": 14641,
  "styles": [
    {"name": "flat_vector_ui", "n": 937},
    {"name": "dark_scifi", "n": 883},
    {"name": "pixel_16bit", "n": 882},
    "…"
  ]
}
```

**Search: a hero with four facings**

`assetrizz_search` `{"op": "search", "q": "ranger", "limit": 4, "style": "pixel_32"}`

Result (trimmed):

```json
{
  "ok": true,
  "total": 4,
  "items": [
    {"id": 4105, "slug": "pixel_32/characters/humanoid/ranger_front", "width": 64, "height": 96},
    {
      "id": 4106,
      "slug": "pixel_32/characters/humanoid/ranger_three_quarter",
      "width": 64,
      "height": 96
    },
    {"id": 4107, "slug": "pixel_32/characters/humanoid/ranger_side", "width": 64, "height": 96},
    {"id": 4108, "slug": "pixel_32/characters/humanoid/ranger_back", "width": 64, "height": 96}
  ]
}
```

**Search: a pickup**

`assetrizz_search` `{"op": "search", "q": "coin", "limit": 4, "style": "pixel_32"}`

Result (trimmed):

```json
{
  "ok": true,
  "total": 6,
  "items": [
    {"id": 2014, "slug": "pixel_32/icons/valuable/gold_coin_plain", "width": 64, "height": 64},
    {"id": 2015, "slug": "pixel_32/icons/valuable/gold_coin_ornate", "width": 64, "height": 64},
    {"id": 2016, "slug": "pixel_32/icons/valuable/gold_coin_worn", "width": 64, "height": 64},
    {"id": 2017, "slug": "pixel_32/icons/valuable/silver_coin_plain", "width": 64, "height": 64}
  ]
}
```

**Search: scenery**

`assetrizz_search` `{"op": "search", "q": "oak tree", "limit": 4, "style": "pixel_32"}`

Result (trimmed):

```json
{
  "ok": true,
  "total": 1,
  "items": [{"id": 2474, "slug": "pixel_32/props/object/oak_tree_plain", "width": 64, "height": 64}]
}
```

**Search: ground tiles**

`assetrizz_search` `{"op": "search", "q": "grass", "limit": 4, "style": "pixel_32", "category": "tiles"}`

Result (trimmed):

```json
{
  "ok": true,
  "total": 6,
  "items": [
    {"id": 536, "slug": "pixel_32/tiles/floor/grass_base", "width": 32, "height": 32},
    {"id": 938, "slug": "pixel_32/tiles/floor/grass_variant_a", "width": 32, "height": 32},
    {"id": 1596, "slug": "pixel_32/tiles/floor/grass_variant_b", "width": 32, "height": 32},
    {"id": 2297, "slug": "pixel_32/tiles/floor/tall_grass_base", "width": 32, "height": 32}
  ]
}
```

**Search: a path**

`assetrizz_search` `{"op": "search", "q": "dirt path", "limit": 4, "style": "pixel_32", "category": "tiles"}`

Result (trimmed):

```json
{
  "ok": true,
  "total": 3,
  "items": [
    {"id": 3972, "slug": "pixel_32/tiles/floor/dirt_path_base", "width": 32, "height": 32},
    {"id": 4013, "slug": "pixel_32/tiles/floor/dirt_path_variant_a", "width": 32, "height": 32},
    {"id": 4099, "slug": "pixel_32/tiles/floor/dirt_path_variant_b", "width": 32, "height": 32}
  ]
}
```

**Inspect one asset before using it**

`assetrizz_search` `{"op": "get", "slug": "pixel_32/characters/humanoid/ranger_side"}`

Result (trimmed):

```json
{
  "ok": true,
  "asset": {
    "id": 4107,
    "slug": "pixel_32/characters/humanoid/ranger_side",
    "width": 64,
    "height": 96,
    "has_alpha": true,
    "pivot": {"x": 0.5, "y": 1.0}
  }
}
```

### 2. Compose the scene

`assetrizz_scene` takes a compose spec: terrain rectangles, props with positions, and a template that fixes the grid. The first attempt uses a tile the catalog had flagged, and the compiler says so instead of drawing a bad scene. The agent reads the `issues`, swaps in the variant tile and retries.

**Compose the meadow (first try)**

_The compiler refuses a tile the catalog flagged and says what to use instead._

`assetrizz_scene`

<details><summary>arguments</summary>

```json
{
  "op": "compose",
  "spec": {
    "template": "topdown_farming",
    "style": "pixel_32",
    "name": "meadow",
    "terrain": [
      {"tile": "tiles/floor/grass_base", "rect": [0, 0, 20, 12]},
      {"tile": "tiles/floor/dirt_path_base", "rect": [9, 0, 2, 12]}
    ],
    "place": [
      {"slug": "props/object/oak_tree_plain", "at": [3, 3]},
      {"slug": "props/object/oak_tree_plain", "at": [16, 2.5]},
      {"slug": "props/object/pine_tree_plain", "at": [15, 8]},
      {"slug": "props/object/small_rock_plain", "at": [6, 6]},
      {"slug": "props/object/chest_closed", "at": [12, 4.5]}
    ]
  }
}
```

</details>

Result (an error envelope, which is what the model sees):

```json
{
  "ok": false,
  "error": "Compose spec has errors: Terrain uses a flagged tile pixel_32/tiles/floor/dirt_path_base",
  "code": "invalid_args",
  "fix": "Fix the spec issues and call op=compose again.",
  "issues": [
    {
      "severity": "error",
      "code": "skipped_asset",
      "message": "Terrain uses a flagged tile pixel_32/tiles/floor/dirt_path_base",
      "subject": "pixel_32/tiles/floor/dirt_path_base",
      "fix": "Pick a clean variant (often *_variant_a)."
    }
  ]
}
```

**Compose the meadow (fixed)**

`assetrizz_scene`

<details><summary>arguments</summary>

```json
{
  "op": "compose",
  "spec": {
    "template": "topdown_farming",
    "style": "pixel_32",
    "name": "meadow",
    "terrain": [
      {"tile": "tiles/floor/grass_base", "rect": [0, 0, 20, 12]},
      {"tile": "tiles/floor/dirt_path_variant_a", "rect": [9, 0, 2, 12]}
    ],
    "place": [
      {"slug": "props/object/oak_tree_plain", "at": [3, 3]},
      {"slug": "props/object/oak_tree_plain", "at": [16, 2.5]},
      {"slug": "props/object/pine_tree_plain", "at": [15, 8]},
      {"slug": "props/object/small_rock_plain", "at": [6, 6]},
      {"slug": "props/object/chest_closed", "at": [12, 4.5]}
    ]
  }
}
```

</details>

Result (trimmed):

```json
{
  "ok": true,
  "png": "<export dir>/scene.png",
  "width": 640,
  "height": 360,
  "layers": 7,
  "issues": []
}
```

**List the layers**

`assetrizz_scene` `{"op": "list"}`

Result (trimmed):

```json
{
  "ok": true,
  "layer_count": 7,
  "layers": [
    {"id": "L1", "slug": "pixel_32/tiles/floor/grass_base", "x": 0, "y": 0, "z": 1000},
    {
      "id": "L2",
      "slug": "pixel_32/tiles/floor/dirt_path_variant_a",
      "x": 288,
      "y": 0,
      "z": 1000
    },
    {"id": "L4", "slug": "pixel_32/props/object/oak_tree_plain", "x": 480, "y": 16, "z": 3080},
    "…"
  ]
}
```

### 3. Ask what audio can do here

`doctor` reports what this machine can do before anything is rendered. Synthesis only needs NumPy, and the web export to Ogg needs FFmpeg. FluidSynth is missing, which matters in step 5. The agent then reads recipe details for the sounds it wants rather than guessing parameter names.

**What can the audio tool use here?**

`assetrizz_audio` `{"op": "doctor"}`

Result (trimmed):

```json
{
  "ok": true,
  "status": {
    "numpy": "2.1.2",
    "ffmpeg": "found",
    "fluidsynth": null,
    "music_config": "not set",
    "sfx_library": "not set"
  },
  "sfx": {
    "text": "Python 3.13.5: OK\nNumPy 2.1.2: OK\nsynthesis: OK\nmusic-production: <plugin>/skills/music-production\n…"
  },
  "music": {"music_config": "not set"}
}
```

**Read the ui.confirm recipe**

`assetrizz_audio` `{"op": "sfx_recipes", "recipe": "ui.confirm"}`

Result (trimmed):

```json
{
  "ok": true,
  "text": "ui.confirm (ui, trim +0 dB): a positive confirmation: two notes rising\n    base_hz = 660 Hz (300 to 2000, varies 30 cents): the main pitch\n    interval = 7 semitones (2 to 12): the step from the first note to the second\n    note_length = 0.07 s (0.04 to 0.2, varies 6 pct): length of the first note; the last is 1.6 times as long\n    brightness = 0.5  (0 to 1, varies 0.06 abs): harmonic content: 0 nearly a sine, 1 bright\n    rule: upward motion for starting, opening and positive results [Material Design 2, \"Sound att…"
}
```

**Read the retro.coin recipe**

`assetrizz_audio` `{"op": "sfx_recipes", "recipe": "retro.coin"}`

Result (trimmed):

```json
{
  "ok": true,
  "text": "retro.coin (retro, trim +0 dB): a pickup: three quick notes up, root, fifth and octave\n    base_hz = 1046.5 Hz (400 to 2500, varies 20 cents): the main pitch\n    note = 0.045 s (0.03 to 0.1, varies 6 pct): length of each of the first two notes\n    tail = 0.25 s (0.1 to 0.6, varies 6 pct): ring of the last note\n    duty = 0.25  (0.125 to 0.75): pulse duty, snapped to 12.5, 25, 50 or 75 %\n    console = 2  (0 to 2): output filter: 0 none, 1 NES (high-pass at 90 and 440 Hz: thinner and peakier), 2 Famicom (high-pass at…"
}
```

**List the impact recipes**

`assetrizz_audio` `{"op": "sfx_recipes", "category": "impact"}`

Result (trimmed):

```json
{
  "ok": true,
  "recipes": [
    "impact.glass_tink",
    "impact.metal_clang",
    "impact.metal_hit",
    "impact.punch",
    "impact.swing",
    "impact.thud",
    "impact.wood_knock"
  ]
}
```

### 4. Render and export the sound effects

One project JSON describes all five events (start, step, coin, bump, win) with a seed so the result is repeatable. `sfx_render` writes masters under the plugin data directory, and `sfx_export` rewrites them for the web as Ogg Vorbis.

**Render five game sounds (synthesis only)**

`assetrizz_audio`

<details><summary>arguments</summary>

```json
{
  "op": "sfx_render",
  "name": "meadow_sfx",
  "project": {
    "schema": "sound-effects/1",
    "title": "Meadow Ranger SFX",
    "variants": 2,
    "seed": 7,
    "style": {"space": {"size": 0.3, "decay": 0.4, "mix": 0.08}},
    "sounds": [
      {
        "id": "start",
        "category": "ui",
        "recipe": "ui.confirm",
        "params": {"base_hz": 523, "interval": 7, "brightness": 0.4},
        "notes": "press Enter on the title card"
      },
      {
        "id": "step",
        "category": "impact",
        "recipe": "impact.thud",
        "params": {"base_hz": 150, "length": 0.12, "hardness": 0.15},
        "vary": {"base_hz": 25},
        "variants": 3,
        "trim_db": -8,
        "notes": "soft footfall on grass"
      },
      {
        "id": "coin",
        "category": "retro",
        "recipe": "retro.coin",
        "params": {"base_hz": 1318, "tail": 0.3, "console": 0},
        "notes": "coin collected"
      },
      {
        "id": "bump",
        "category": "impact",
        "recipe": "impact.wood_knock",
        "params": {"base_hz": 160, "length": 0.18, "hardness": 0.35, "hollow_db": -8},
        "trim_db": -3,
        "notes": "walked into a tree or rock"
      },
      {
        "id": "win",
        "category": "retro",
        "recipe": "retro.extra_life",
        "params": {"base_hz": 440, "tail": 0.4, "console": 0},
        "notes": "all coins found"
      }
    ]
  }
}
```

</details>

Result (trimmed):

```json
{
  "ok": true,
  "name": "meadow_sfx",
  "render_dir": "<plugin data>/audio/sfx/meadow_sfx/render_1",
  "masters": [
    "bump_01.wav",
    "bump_02.wav",
    "coin_01.wav",
    "coin_02.wav",
    "start_01.wav",
    "start_02.wav",
    "step_01.wav",
    "step_02.wav",
    "step_03.wav",
    "win_01.wav",
    "win_02.wav"
  ],
  "exit": 0,
  "summary": "Meadow Ranger SFX: 11 files in <plugin data>/audio/sfx/meadow_sfx/render_1 (4.45 s)\nlevel: target -18.1 LUFS of the loudest 200 ms, set by start_02\n  optional: lowering start's trim_db by 3.6 brings everything else up 3.6 dB against it (bump_01 then sets the level). Leave it if start should stand out; level.target_lufs holds the set where you put it\n…"
}
```

**Export for the web as Ogg**

`assetrizz_audio` `{"op": "sfx_export", "name": "meadow_sfx", "target": "web", "formats": "ogg"}`

Result (trimmed):

```json
{
  "ok": true,
  "name": "meadow_sfx",
  "target": "web",
  "export_dir": "<export dir>/audio/sfx/meadow_sfx/web_1",
  "files": [
    "files.json",
    "manifest.json",
    "sfx/bump_01.ogg",
    "sfx/bump_02.ogg",
    "sfx/coin_01.ogg",
    "sfx/coin_02.ogg",
    "sfx/start_01.ogg",
    "sfx/start_02.ogg",
    "sfx/step_01.ogg",
    "sfx/step_02.ogg",
    "sfx/step_03.ogg",
    "sfx/win_01.ogg",
    "sfx/win_02.ogg"
  ]
}
```

### 5. Write the music as MIDI

The agent validates a small three-track project, then exports it as a Standard MIDI file. `music_render` would turn it into audio through FluidSynth and a SoundFont, which this machine has not been set up for. The plugin says so with a stable code and a fix. It never installs anything. The game plays the MIDI itself, so the loop still works.

**Validate the loop**

_Project trimmed here; the full file is examples/demo-game/project/song.json_

`assetrizz_audio`

<details><summary>arguments</summary>

```json
{
  "op": "music_validate",
  "name": "meadow_loop",
  "project": {
    "schema": "music-production/v1",
    "title": "Meadow Loop",
    "version": "1.0",
    "clock": {"bars": 8, "meter": [4, 4], "tail_seconds": 1, "tempo": [[0, 112.0]]},
    "sections": [
      {
        "id": "loop",
        "start_bar": 0,
        "bars": 8,
        "intent": "a warm, steady walking loop that can repeat under exploration"
      }
    ],
    "tracks": [
      {
        "id": "lead",
        "role": "melody",
        "engine": "synth",
        "synth": {"preset": "pluck"},
        "range": [24, 96],
        "notes": [
          {"id": "lead_000", "on": 0, "duration": 1, "pitch": 69},
          {"id": "lead_001", "on": 1, "duration": 0.5, "pitch": 72},
          {"id": "lead_002", "on": 1.5, "duration": 0.5, "pitch": 76},
          {"id": "lead_003", "on": 2, "duration": 1, "pitch": 74},
          {"id": "lead_004", "on": 3, "duration": 1, "pitch": 72},
          {"id": "lead_005", "on": 4, "duration": 1, "pitch": 72},
          {"id": "lead_006", "on": 5, "duration": 0.5, "pitch": 69},
          {"id": "lead_007", "on": 5.5, "duration": 0.5, "pitch": 72},
          {"id": "lead_008", "on": 6, "duration": 2, "pitch": 77},
          {"id": "lead_009", "on": 8, "duration": 1, "pitch": 76},
          {"id": "lead_010", "on": 9, "duration": 0.5, "pitch": 74},
          {"id": "lead_011", "on": 9.5, "duration": 0.5, "pitch": 72},
          {"id": "lead_012", "on": 10, "duration": 1, "pitch": 74},
          {"id": "lead_013", "on": 11, "duration": 1, "pitch": 67},
          {"id": "lead_014", "on": 12, "duration": 1.5, "pitch": 71},
          {"id": "lead_015", "on": 13.5, "duration": 0.5, "pitch": 74},
          {"id": "lead_016", "on": 14, "duration": 2, "pitch": 79},
          {"id": "lead_017", "on": 16, "duration": 1, "pitch": 69},
          {"id": "lead_018", "on": 17, "duration": 0.5, "pitch": 72},
          {"id": "lead_019", "on": 17.5, "duration": 0.5, "pitch": 76},
          {"id": "lead_020", "on": 18, "duration": 1, "pitch": 81},
          {"id": "lead_021", "on": 19, "duration": 1, "pitch": 79},
          {"id": "lead_022", "on": 20, "duration": 1, "pitch": 77},
          {"id": "lead_023", "on": 21, "duration": 0.5, "pitch": 76},
          {"id": "lead_024", "on": 21.5, "duration": 0.5, "pitch": 72},
          {"id": "lead_025", "on": 22, "duration": 2, "pitch": 69},
          {"id": "lead_026", "on": 24, "duration": 1, "pitch": 74},
          {"id": "lead_027", "on": 25, "duration": 1, "pitch": 71},
          {"id": "lead_028", "on": 26, "duration": 1, "pitch": 67},
          {"id": "lead_029", "on": 27, "duration": 1, "pitch": 71},
          {"id": "lead_030", "on": 28, "duration": 1, "pitch": 68},
          {"id": "lead_031", "on": 29, "duration": 1, "pitch": 71},
          {"id": "lead_032", "on": 30, "duration": 2, "pitch": 76}
        ],
        "performance": {
          "notes": {
            "lead_000": {"velocity": 88},
            "lead_001": {"velocity": 88},
            "lead_002": {"velocity": 76},
            "lead_003": {"velocity": 88},
            "lead_004": {"velocity": 88},
            "lead_005": {"velocity": 88},
            "lead_006": {"velocity": 88},
            "lead_007": {"velocity": 76},
            "lead_008": {"velocity": 88},
            "lead_009": {"velocity": 88},
            "lead_010": {"velocity": 88},
            "lead_011": {"velocity": 76},
            "lead_012": {"velocity": 88},
            "lead_013": {"velocity": 88},
            "lead_014": {"velocity": 88},
            "lead_015": {"velocity": 76},
            "lead_016": {"velocity": 88},
            "lead_017": {"velocity": 88},
            "lead_018": {"velocity": 88},
            "lead_019": {"velocity": 76},
            "lead_020": {"velocity": 88},
            "lead_021": {"velocity": 88},
            "lead_022": {"velocity": 88},
            "lead_023": {"velocity": 88},
            "lead_024": {"velocity": 76},
            "lead_025": {"velocity": 88},
            "lead_026": {"velocity": 88},
            "lead_027": {"velocity": 88},
            "lead_028": {"velocity": 88},
            "lead_029": {"velocity": 88},
            "lead_030": {"velocity": 88},
            "lead_031": {"velocity": 88},
            "lead_032": {"velocity": 88}
          },
          "cc": []
        },
        "mix": {"level_dbfs": -20, "reverb_db": -18}
      },
      {
        "id": "bass",
        "role": "bass",
        "engine": "synth",
        "synth": {"preset": "synthwave_bass"},
        "range": [24, 96],
        "notes": [
          {"id": "bass_000", "on": 0, "duration": 1.5, "pitch": 45},
          {"id": "bass_001", "on": 1.5, "duration": 0.5, "pitch": 52},
          {"id": "bass_002", "on": 2, "duration": 1.5, "pitch": 45},
          {"id": "bass_003", "on": 3.5, "duration": 0.5, "pitch": 52},
          {"id": "bass_004", "on": 4, "duration": 1.5, "pitch": 41},
          {"id": "bass_005", "on": 5.5, "duration": 0.5, "pitch": 48},
          {"id": "bass_006", "on": 6, "duration": 1.5, "pitch": 41},
          {"id": "bass_007", "on": 7.5, "duration": 0.5, "pitch": 48},
          {"id": "bass_008", "on": 8, "duration": 1.5, "pitch": 36},
          {"id": "bass_009", "on": 9.5, "duration": 0.5, "pitch": 43},
          {"id": "bass_010", "on": 10, "duration": 1.5, "pitch": 36},
          {"id": "bass_011", "on": 11.5, "duration": 0.5, "pitch": 43},
          {"id": "bass_012", "on": 12, "duration": 1.5, "pitch": 43},
          {"id": "bass_013", "on": 13.5, "duration": 0.5, "pitch": 50},
          {"id": "bass_014", "on": 14, "duration": 1.5, "pitch": 43},
          {"id": "bass_015", "on": 15.5, "duration": 0.5, "pitch": 50},
          {"id": "bass_016", "on": 16, "duration": 1.5, "pitch": 45},
          {"id": "bass_017", "on": 17.5, "duration": 0.5, "pitch": 52},
          {"id": "bass_018", "on": 18, "duration": 1.5, "pitch": 45},
          {"id": "bass_019", "on": 19.5, "duration": 0.5, "pitch": 52},
          {"id": "bass_020", "on": 20, "duration": 1.5, "pitch": 41},
          {"id": "bass_021", "on": 21.5, "duration": 0.5, "pitch": 48},
          {"id": "bass_022", "on": 22, "duration": 1.5, "pitch": 41},
          {"id": "bass_023", "on": 23.5, "duration": 0.5, "pitch": 48},
          {"id": "bass_024", "on": 24, "duration": 1.5, "pitch": 43},
          {"id": "bass_025", "on": 25.5, "duration": 0.5, "pitch": 50},
          {"id": "bass_026", "on": 26, "duration": 1.5, "pitch": 43},
          {"id": "bass_027", "on": 27.5, "duration": 0.5, "pitch": 50},
          {"id": "bass_028", "on": 28, "duration": 1.5, "pitch": 40},
          {"id": "bass_029", "on": 29.5, "duration": 0.5, "pitch": 47},
          {"id": "bass_030", "on": 30, "duration": 1.5, "pitch": 40},
          {"id": "bass_031", "on": 31.5, "duration": 0.5, "pitch": 47}
        ],
        "performance": {
          "notes": {
            "bass_000": {"velocity": 84},
            "bass_001": {"velocity": 84},
            "bass_002": {"velocity": 84},
            "bass_003": {"velocity": 84},
            "bass_004": {"velocity": 84},
            "bass_005": {"velocity": 84},
            "bass_006": {"velocity": 84},
            "bass_007": {"velocity": 84},
            "bass_008": {"velocity": 84},
            "bass_009": {"velocity": 84},
            "bass_010": {"velocity": 84},
            "bass_011": {"velocity": 84},
            "bass_012": {"velocity": 84},
            "bass_013": {"velocity": 84},
            "bass_014": {"velocity": 84},
            "bass_015": {"velocity": 84},
            "bass_016": {"velocity": 84},
            "bass_017": {"velocity": 84},
            "bass_018": {"velocity": 84},
            "bass_019": {"velocity": 84},
            "bass_020": {"velocity": 84},
            "bass_021": {"velocity": 84},
            "bass_022": {"velocity": 84},
            "bass_023": {"velocity": 84},
            "bass_024": {"velocity": 84},
            "bass_025": {"velocity": 84},
            "bass_026": {"velocity": 84},
            "bass_027": {"velocity": 84},
            "bass_028": {"velocity": 84},
            "bass_029": {"velocity": 84},
            "bass_030": {"velocity": 84},
            "bass_031": {"velocity": 84}
          },
          "cc": []
        },
        "mix": {"level_dbfs": -23, "reverb_db": -30}
      },
      {
        "id": "pad",
        "role": "harmony",
        "engine": "synth",
        "synth": {"preset": "warm_pad"},
        "range": [24, 96],
        "notes": [
          {"id": "pad_000", "on": 0, "duration": 3.9, "pitch": 69},
          {"id": "pad_001", "on": 0, "duration": 3.9, "pitch": 72},
          {"id": "pad_002", "on": 0, "duration": 3.9, "pitch": 76},
          {"id": "pad_003", "on": 4, "duration": 3.9, "pitch": 65},
          {"id": "pad_004", "on": 4, "duration": 3.9, "pitch": 69},
          {"id": "pad_005", "on": 4, "duration": 3.9, "pitch": 72},
          {"id": "pad_006", "on": 8, "duration": 3.9, "pitch": 60},
          {"id": "pad_007", "on": 8, "duration": 3.9, "pitch": 64},
          {"id": "pad_008", "on": 8, "duration": 3.9, "pitch": 67},
          {"id": "pad_009", "on": 12, "duration": 3.9, "pitch": 67},
          {"id": "pad_010", "on": 12, "duration": 3.9, "pitch": 71},
          {"id": "pad_011", "on": 12, "duration": 3.9, "pitch": 74},
          {"id": "pad_012", "on": 16, "duration": 3.9, "pitch": 69},
          {"id": "pad_013", "on": 16, "duration": 3.9, "pitch": 72},
          {"id": "pad_014", "on": 16, "duration": 3.9, "pitch": 76},
          {"id": "pad_015", "on": 20, "duration": 3.9, "pitch": 65},
          {"id": "pad_016", "on": 20, "duration": 3.9, "pitch": 69},
          {"id": "pad_017", "on": 20, "duration": 3.9, "pitch": 72},
          {"id": "pad_018", "on": 24, "duration": 3.9, "pitch": 67},
          {"id": "pad_019", "on": 24, "duration": 3.9, "pitch": 71},
          {"id": "pad_020", "on": 24, "duration": 3.9, "pitch": 74},
          {"id": "pad_021", "on": 28, "duration": 3.9, "pitch": 64},
          {"id": "pad_022", "on": 28, "duration": 3.9, "pitch": 68},
          {"id": "pad_023", "on": 28, "duration": 3.9, "pitch": 71}
        ],
        "performance": {
          "notes": {
            "pad_000": {"velocity": 60},
            "pad_001": {"velocity": 60},
            "pad_002": {"velocity": 60},
            "pad_003": {"velocity": 60},
            "pad_004": {"velocity": 60},
            "pad_005": {"velocity": 60},
            "pad_006": {"velocity": 60},
            "pad_007": {"velocity": 60},
            "pad_008": {"velocity": 60},
            "pad_009": {"velocity": 60},
            "pad_010": {"velocity": 60},
            "pad_011": {"velocity": 60},
            "pad_012": {"velocity": 60},
            "pad_013": {"velocity": 60},
            "pad_014": {"velocity": 60},
            "pad_015": {"velocity": 60},
            "pad_016": {"velocity": 60},
            "pad_017": {"velocity": 60},
            "pad_018": {"velocity": 60},
            "pad_019": {"velocity": 60},
            "pad_020": {"velocity": 60},
            "pad_021": {"velocity": 60},
            "pad_022": {"velocity": 60},
            "pad_023": {"velocity": 60}
          },
          "cc": []
        },
        "mix": {"level_dbfs": -30, "reverb_db": -14}
      }
    ],
    "mix": {"chain": "bus", "rules": 2, "target_lufs": -16},
    "performance": {"version": 2}
  }
}
```

</details>

Result (trimmed):

```json
{
  "ok": true,
  "name": "meadow_loop",
  "project": "<plugin data>/audio/music/meadow_loop/song.json",
  "summary": {"tracks": 3, "notes": 89, "bars": 8, "seconds": 18.143, "sections": 1, "warnings": []}
}
```

**Export the loop as MIDI (project already saved under that name)**

`assetrizz_audio` `{"op": "music_midi", "name": "meadow_loop"}`

Result (trimmed):

```json
{
  "name": "meadow_loop",
  "midi": "<export dir>/audio/music/meadow_loop/midi_1/song.mid",
  "ok": true
}
```

**Try an audio render (this machine has no FluidSynth setup)**

`assetrizz_audio` `{"op": "music_render", "name": "meadow_loop"}`

Result (an error envelope, which is what the model sees):

```json
{
  "ok": false,
  "error": "Rendering music needs the user's music-skill renderer configuration.",
  "code": "audio_tool_missing",
  "fix": "Set the music_config plugin setting to the configuration music-skill's own bootstrap.py wrote (references/setup.md). The plugin never installs FluidSynth or FFmpeg, and never takes a configuration from tool arguments."
}
```

### 6. Wire it in

The agent copies the produced files into the game, converts nothing, and writes one manifest that tells the game what exists. Missing manifest means the old placeholder game, so the change is safe to ship in steps.

```text
examples/demo-game/assets/
├── manifest.json
├── scene.png                composed by assetrizz_scene
├── sprites/{ranger_front,ranger_back,ranger_side,coin}.png
└── audio/
    ├── {start,step,coin,bump,win}_NN.ogg   exported by sfx_export (11 files)
    └── meadow-loop.mid                      exported by music_midi
```

<details><summary>assets/manifest.json</summary>

```json
{
  "scene": "assets/scene.png",
  "sprites": {
    "ranger_front": "assets/sprites/ranger_front.png",
    "ranger_back": "assets/sprites/ranger_back.png",
    "ranger_side": "assets/sprites/ranger_side.png",
    "coin": "assets/sprites/coin.png"
  },
  "sounds": {
    "bump": ["assets/audio/bump_01.ogg", "assets/audio/bump_02.ogg"],
    "coin": ["assets/audio/coin_01.ogg", "assets/audio/coin_02.ogg"],
    "start": ["assets/audio/start_01.ogg", "assets/audio/start_02.ogg"],
    "step": ["assets/audio/step_01.ogg", "assets/audio/step_02.ogg", "assets/audio/step_03.ogg"],
    "win": ["assets/audio/win_01.ogg", "assets/audio/win_02.ogg"]
  },
  "music": "assets/audio/meadow-loop.mid",
  "level": {
    "start": [320, 300],
    "solids": [
      [499, 66, 26, 12],
      [83, 82, 26, 12],
      [371, 130, 26, 12],
      [179, 178, 26, 12],
      [467, 242, 26, 12]
    ],
    "coins": [[130, 300], [210, 120], [330, 60], [500, 190], [560, 310]]
  }
}
```

</details>

`game.js` reads that file at start-up. Sound events pick a random variant, and `midi.js` plays the `.mid` loop with Web Audio oscillators, so no SoundFont is needed in the browser. The code is plain JavaScript with no dependencies.

## After

![Meadow Ranger after: grass scene with a dirt path, oak and pine trees, a chest, a rock, coins and the ranger sprite](demo/game-after.png)

The title card, with the same assets:

![Title card over the composed scene](demo/game-after-title.png)

The composed scene on its own, straight from `assetrizz_scene`:

![The composed 640x360 scene](demo/composed-scene.png)

## What the sounds look like

`sfx.py spectrogram` (bundled with the sound-effects skill) draws the loudness envelope and a log-frequency spectrogram for each sound. A `bump` is a short, low, noisy thump, and a `coin` is three quick rising notes with their overtones. This is how an agent can check a sound without listening to it.

![Spectrograms for the bump and coin sounds](demo/spectrograms.png)

## Checked in a headless browser

The harness loads the game in headless Chrome (dark mode) and reads the state the bot reaches. The same route finishes the game with and without assets, and the assets load without errors:

| Run | Coins | Mode | Images loaded |
|---|---|---|---|
| before, 3 coins in | 3 of 5 | playing | 0 of 0 (no manifest) |
| before, run to the end | 5 of 5 | won | none |
| after, 3 coins in | 3 of 5 | playing | 5 of 5 |
| after, run to the end | 5 of 5 | won | 5 of 5 |

Audio can't be heard headlessly. Ogg files decode (FFmpeg exports them), and the MIDI file parses in the game's own parser. Run the game in a browser to hear it: press Enter on the title card to start the sound.

## Run it yourself

You need a checkout of the [sprite library](https://github.com/mojomast/assetrizz), Python 3.10 or newer with `pip install -e ".[audio]"` (NumPy), FFmpeg with libvorbis for Ogg and Google Chrome for the screenshots.

```bash
ASSETRIZZ_LIBRARY=/path/to/assetrizz python3 examples/demo-game/tools/run_demo.py --keep
python3 examples/demo-game/tools/render_demo_md.py        # rewrites this page
python3 -m http.server -d examples/demo-game 8000        # then open http://127.0.0.1:8000
```

The harness sets `ASSETRIZZ_OFFLINE=1` and writes its temporary data and export folders under the system temp directory, which it removes at the end. It rewrites `examples/demo-game/assets/`, `docs/demo/` and the audio files, which are committed so you can open the game without running anything.

## What this shows

- The tools return plain JSON envelopes, so a failure (a flagged tile, a missing renderer) tells the agent what to do next.
- Everything ran offline. Rendering is synthesis in-process, and nothing was downloaded.
- The agent picks recipes and parameters from the skills' own docs, and doesn't have to invent sound design.
- The only step the machine could not do was audio from MIDI. The plugin reports that with the code `audio_tool_missing`, and the music still ships as MIDI.
