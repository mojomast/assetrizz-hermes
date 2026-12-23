"""audio_sfx: the sound-effects skill run in-process (synthesis only, tiny renders)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from assetrizz_plugin import audio_core as core
from tests.audio_fixtures import sfx_text

from assetrizz_plugin import audio_sfx as sfx


def _home() -> Path:
    return Path(os.environ["ASSETRIZZ_HOME"]).resolve()


class TestRecipes:
    def test_lists_ui_recipes(self, plugin_env):
        out = sfx.recipes({"category": "ui"})
        assert "ui.confirm" in out["text"]

    def test_one_recipe(self, plugin_env):
        out = sfx.recipes({"recipe": "ui.confirm"})
        assert "base_hz" in out["text"]

    @pytest.mark.parametrize("bad", [{"category": "../x"}, {"recipe": "rm -rf"}, {"category": "UI;"}])
    def test_bad_filters_refused(self, plugin_env, bad):
        with pytest.raises(core.AudioError) as exc:
            sfx.recipes(bad)
        assert exc.value.code == "invalid_args"


class TestRender:
    def test_smoke_render_one_recipe(self, plugin_env):
        out = sfx.render({"name": "smoke", "project": sfx_text()})
        assert out["name"] == "smoke"
        assert out["exit"] == 0
        render_dir = Path(out["render_dir"])
        assert render_dir.relative_to(_home()).as_posix() == "audio/sfx/smoke/render_1"
        masters = sorted(Path(p).name for p in out["masters"])
        assert masters == ["confirm_01.wav", "confirm_02.wav"]
        for path in out["masters"]:
            data = Path(path).read_bytes()
            assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
            Path(path).resolve().relative_to(render_dir)
        assert isinstance(out["summary"], str)

    def test_second_render_reuses_saved_project(self, plugin_env):
        sfx.render({"name": "smoke", "project": sfx_text()})
        out = sfx.render({"name": "smoke"})
        assert Path(out["render_dir"]).name == "render_2"

    def test_render_without_project_is_not_found(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            sfx.render({"name": "never_saved"})
        assert exc.value.code == "not_found"

    def test_invalid_project_fails_cleanly(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            sfx.render({"name": "broken", "project": '{"schema": "sound-effects/1", "title": "x", "sounds": []}'})
        assert exc.value.code == "audio_render_failed"

    def test_bad_name_refused(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            sfx.render({"name": "../../etc", "project": sfx_text()})
        assert exc.value.code == "invalid_args"

    def test_path_arguments_are_ignored(self, plugin_env, tmp_path):
        target = tmp_path / "elsewhere"
        out = sfx.render({"name": "smoke", "project": sfx_text(), "output": str(target), "path": str(target)})
        assert not target.exists()
        Path(out["render_dir"]).relative_to(_home())


class TestExport:
    def test_godot_export_under_export_dir(self, plugin_env):
        sfx.render({"name": "smoke", "project": sfx_text()})
        out = sfx.export({"name": "smoke", "target": "godot"})
        export_root = (_home() / "exports").resolve()
        folder = Path(out["export_dir"])
        assert folder.relative_to(export_root).as_posix().startswith("audio/sfx/smoke/godot")
        assert out["target"] == "godot"
        assert "sfx/confirm.tres" in out["files"]
        assert "sfx/confirm_01.wav" in out["files"]
        assert "manifest.json" in out["files"]

    def test_export_before_render_is_not_found(self, plugin_env):
        with pytest.raises(core.AudioError) as exc:
            sfx.export({"name": "nothing_here", "target": "godot"})
        assert exc.value.code == "not_found"

    def test_unknown_target_refused(self, plugin_env):
        sfx.render({"name": "smoke", "project": sfx_text()})
        with pytest.raises(core.AudioError) as exc:
            sfx.export({"name": "smoke", "target": "flash"})
        assert exc.value.code == "invalid_args"

    def test_compressed_formats_need_ffmpeg(self, plugin_env, monkeypatch):
        sfx.render({"name": "smoke", "project": sfx_text()})
        monkeypatch.setattr(core.shutil, "which", lambda name, *a, **k: None)
        with pytest.raises(core.AudioError) as exc:
            sfx.export({"name": "smoke", "target": "web", "formats": "wav,ogg"})
        assert exc.value.code == "audio_tool_missing"

    def test_bad_format_refused(self, plugin_env):
        sfx.render({"name": "smoke", "project": sfx_text()})
        with pytest.raises(core.AudioError) as exc:
            sfx.export({"name": "smoke", "target": "web", "formats": "wav,exe"})
        assert exc.value.code == "invalid_args"


class TestDoctor:
    def test_doctor_reports_synthesis(self, plugin_env):
        out = sfx.doctor()
        assert "synthesis: OK" in out["text"]
