"""assetrizz_audio: the registered tool, its schema and envelope."""

from __future__ import annotations

import json
from pathlib import Path

from assetrizz_plugin import tools
from tests.audio_fixtures import sfx_text, song_text

AUDIO_OPS = ("doctor", "sfx_recipes", "sfx_render", "sfx_export", "music_validate", "music_midi", "music_render")


class TestSchema:
    def test_tool_names(self):
        assert tools.TOOL_NAMES == ("assetrizz_search", "assetrizz_scene", "assetrizz_audio")

    def test_schema_shape(self):
        schema = tools.SCHEMA_AUDIO
        assert schema["name"] == "assetrizz_audio"
        params = schema["parameters"]
        assert params["additionalProperties"] is False
        assert params["required"] == ["op"]
        assert tuple(params["properties"]["op"]["enum"]) == AUDIO_OPS == tools.AUDIO_OPS
        for forbidden in ("path", "output", "config", "url", "library"):
            assert forbidden not in params["properties"]

    def test_schema_budget(self):
        counts = tools.measure_schemas()
        # Baseline at v0.2.0 is 970 o200k tokens for search + scene; audio may add at most 450.
        assert counts["o200k_base"] <= 970 + 450


class TestHandler:
    def _call(self, payload):
        raw = tools.handle_audio_safe(payload)
        assert isinstance(raw, str)
        return json.loads(raw)

    def test_invalid_op(self, plugin_env):
        body = self._call({"op": "nope"})
        assert body["ok"] is False and body["code"] == "invalid_op" and body["fix"]

    def test_doctor(self, plugin_env):
        body = self._call({"op": "doctor"})
        assert body["ok"] is True
        assert body["status"]["skills"]["sound-effects"]["present"] is True
        assert "sfx" in body and "music" in body

    def test_sfx_render_and_export(self, plugin_env):
        body = self._call({"op": "sfx_render", "name": "smoke", "project": sfx_text()})
        assert body["ok"] is True and len(body["masters"]) == 2
        body = self._call({"op": "sfx_export", "name": "smoke", "target": "generic"})
        assert body["ok"] is True and body["target"] == "generic"

    def test_music_midi(self, plugin_env):
        body = self._call({"op": "music_midi", "name": "loop", "project": song_text()})
        assert body["ok"] is True and Path(body["midi"]).read_bytes()[:4] == b"MThd"

    def test_errors_use_the_envelope(self, plugin_env, monkeypatch):
        monkeypatch.delenv("ASSETRIZZ_MUSIC_CONFIG", raising=False)
        body = self._call({"op": "music_render", "name": "loop", "project": song_text()})
        assert body["ok"] is False and body["code"] == "audio_tool_missing" and body["fix"]
        body = self._call({"op": "sfx_render", "name": "../x", "project": sfx_text()})
        assert body["ok"] is False and body["code"] == "invalid_args"

    def test_string_args_accepted(self, plugin_env):
        body = self._call(json.dumps({"op": "sfx_recipes", "category": "ui"}))
        assert body["ok"] is True and "ui.confirm" in body["text"]
