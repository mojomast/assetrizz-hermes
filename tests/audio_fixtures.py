"""Shared tiny audio projects for the audio tests (synthesis only, no downloads)."""

from __future__ import annotations

import json

SFX_PROJECT = {
    "schema": "sound-effects/1",
    "title": "Assetrizz Smoke",
    "variants": 2,
    "sounds": [{"id": "confirm", "category": "ui", "recipe": "ui.confirm", "params": {"base_hz": 700}}],
}

SONG = {
    "schema": "music-production/v1",
    "title": "Smoke Loop",
    "version": "1.0",
    "clock": {"bars": 2, "meter": [4, 4], "tail_seconds": 1, "tempo": [[0, 120.0]]},
    "sections": [{"id": "a", "start_bar": 0, "bars": 2, "intent": "loop"}],
    "tracks": [
        {
            "id": "lead",
            "role": "melody",
            "engine": "synth",
            "synth": {"preset": "pluck"},
            "notes": [
                {"id": "n1", "on": 0.0, "duration": 1, "pitch": 72},
                {"id": "n2", "on": 1.0, "duration": 1, "pitch": 76},
            ],
            "performance": {"notes": {"n1": {"velocity": 80}, "n2": {"velocity": 80}}, "cc": []},
            "mix": {"level_dbfs": -20, "reverb_db": -20},
        }
    ],
    "mix": {"chain": "bus", "rules": 2, "target_lufs": -14},
    "performance": {"version": 2},
}


def sfx_text() -> str:
    return json.dumps(SFX_PROJECT)


def song_text() -> str:
    return json.dumps(SONG)
