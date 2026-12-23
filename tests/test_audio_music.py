"""audio_music: the music-production skill run in-process (validate and MIDI; render needs the user's own setup)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from assetrizz_plugin import audio_core as core
from tests.audio_fixtures import song_text

from assetrizz_plugin import audio_music as music


def _home() -> Path:
    return Path(os.environ["ASSETRIZZ_HOME"]).resolve()


class TestValidate:
    def test_validate_summary(self, plugin_env):
        out = music.validate({"name": "loop", "project": song_text()})
        assert out["name"] == "loop"
        assert out["summary"]["tracks"] == 1
        assert out["summary"]["notes"] == 2
        assert Path(out["project"]).relative_to(_home()).as_posix() == "audio/music/loop/song.json"

    def test_invalid_song_refused(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            music.validate({"name": "bad", "project": json.dumps({"schema": "music-production/v1"})})
        assert exc.value.code == "invalid_args"

    def test_validate_without_project_is_not_found(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            music.validate({"name": "never_saved"})
        assert exc.value.code == "not_found"


class TestMidi:
    def test_midi_smoke(self, plugin_env):
        out = music.midi({"name": "loop", "project": song_text()})
        path = Path(out["midi"])
        assert path.read_bytes()[:4] == b"MThd"
        assert path.suffix == ".mid"
        path.relative_to((_home() / "exports").resolve())

    def test_midi_twice_never_overwrites(self, plugin_env):
        first = Path(music.midi({"name": "loop", "project": song_text()})["midi"])
        second = Path(music.midi({"name": "loop"})["midi"])
        assert first != second and first.is_file() and second.is_file()

    def test_bad_name_refused(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            music.midi({"name": "/abs", "project": song_text()})
        assert exc.value.code == "invalid_args"


class TestRender:
    def test_render_without_user_setup_reports_missing(self, plugin_env, monkeypatch):
        monkeypatch.delenv(core.ENV_MUSIC_CONFIG, raising=False)
        with pytest.raises(core.AudioError) as exc:
            music.render({"name": "loop", "project": song_text()})
        assert exc.value.code == "audio_tool_missing"
        assert "music_config" in exc.value.fix

    def test_render_config_never_from_arguments(self, plugin_env, monkeypatch, tmp_path):
        monkeypatch.delenv(core.ENV_MUSIC_CONFIG, raising=False)
        planted = tmp_path / "planted.json"
        planted.write_text("{}")
        with pytest.raises(core.AudioError) as exc:
            music.render({"name": "loop", "project": song_text(), "config": str(planted)})
        assert exc.value.code == "audio_tool_missing"

    def test_render_uses_setting_and_confined_output(self, plugin_env, monkeypatch, tmp_path):
        cfg = tmp_path / "local-config.json"
        cfg.write_text("{}")
        monkeypatch.setenv(core.ENV_MUSIC_CONFIG, str(cfg))
        seen = {}

        def fake_run_music(argv, config=None):
            seen["argv"] = [str(a) for a in argv]
            seen["config"] = config
            out = Path(argv[argv.index("--output") + 1])
            out.mkdir(parents=True)
            (out / "master.wav").write_bytes(b"RIFF0000WAVE")
            return {"exit": 0, "stdout": "TECHNICAL_PASS_AUDITION_PENDING", "stderr": ""}

        monkeypatch.setattr(core, "run_music", fake_run_music)
        out = music.render({"name": "loop", "project": song_text()})
        assert seen["argv"][0] == "render"
        assert seen["config"] == cfg.resolve()
        render_dir = Path(out["render_dir"])
        assert render_dir.relative_to(_home()).as_posix() == "audio/music/loop/render_1"
        assert "TECHNICAL_PASS" in out["summary"]

    def test_render_failure_is_reported(self, plugin_env, monkeypatch, tmp_path):
        cfg = tmp_path / "local-config.json"
        cfg.write_text("{}")
        monkeypatch.setenv(core.ENV_MUSIC_CONFIG, str(cfg))
        monkeypatch.setattr(core, "run_music", lambda argv, config=None: {"exit": 2, "stdout": "", "stderr": "ERROR: fluidsynth missing"})
        with pytest.raises(core.AudioError) as exc:
            music.render({"name": "loop", "project": song_text()})
        assert exc.value.code == "audio_render_failed"
        assert "fluidsynth" in str(exc.value)


class TestDoctor:
    def test_doctor_without_config(self, plugin_env, monkeypatch):
        monkeypatch.delenv(core.ENV_MUSIC_CONFIG, raising=False)
        out = music.doctor()
        assert out["music_config"] == "not set"
        assert "music_config" in out["text"]


class TestVendoredEngineHashWithoutGplHosts:
    """The GPL Surge hosts are not vendored; hashing the engine must not need them."""

    def test_engine_hash_tolerates_absent_surge_hosts(self):
        import importlib.util

        scripts = Path(core.__file__).resolve().parents[1] / "skills" / "music-production" / "scripts"
        assert not (scripts / "surge_host.py").exists()
        assert not (scripts / "surgefx_host.py").exists()
        import sys

        sys.path.insert(0, str(scripts))
        try:
            from musiclib import render as vendored_render  # type: ignore

            digest = vendored_render.engine_hash()
        finally:
            sys.path.remove(str(scripts))
        assert isinstance(digest, str) and len(digest) == 64
