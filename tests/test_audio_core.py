"""audio_core: names, path confinement, project parsing, settings, vendored tree."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from assetrizz_plugin import audio_core as core
from assetrizz_plugin.paths import PathError

ROOT = Path(__file__).resolve().parents[1]


class TestNames:
    @pytest.mark.parametrize("name", ["ui_set", "forest-loop", "a", "x" * 48])
    def test_good_names(self, name):
        assert core.validate_name(name) == name

    @pytest.mark.parametrize("name", ["", "../x", "UI", "1abc", "a/b", "a\\b", "x" * 49, None, ".hidden", "a b"])
    def test_bad_names(self, name):
        with pytest.raises(core.AudioError) as exc:
            core.validate_name(name)
        assert exc.value.code == "invalid_args"


class TestConfinement:
    def test_work_dir_under_data_home(self, plugin_env):
        work = core.work_dir("sfx", "ui_set")
        home = Path(os.environ["ASSETRIZZ_HOME"]).resolve()
        assert work.is_dir()
        assert work.relative_to(home).as_posix() == "audio/sfx/ui_set"

    def test_export_dir_under_export_root(self, plugin_env, tmp_path, monkeypatch):
        export = tmp_path / "exports-here"
        monkeypatch.setenv("ASSETRIZZ_EXPORT_DIR", str(export))
        out = core.export_dir("music", "loop")
        assert out.relative_to(export.resolve()).as_posix() == "audio/music/loop"

    def test_unknown_kind_refused(self, plugin_env):
        with pytest.raises(core.AudioError):
            core.work_dir("video", "x")

    def test_symlinked_project_dir_escape_refused(self, plugin_env, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        sfx_root = core.audio_home() / "sfx"
        sfx_root.mkdir(parents=True, exist_ok=True)
        (sfx_root / "evil").symlink_to(outside, target_is_directory=True)
        with pytest.raises(PathError):
            core.work_dir("sfx", "evil")

    def test_fresh_dir_never_reuses(self, plugin_env):
        work = core.work_dir("sfx", "ui_set")
        first = core.fresh_dir(work, "render")
        first.mkdir()
        second = core.fresh_dir(work, "render")
        assert first.name == "render_1" and second.name == "render_2"
        assert not second.exists()


class TestProjects:
    def test_parse_accepts_object_string(self):
        assert core.parse_project('{"a": 1}') == {"a": 1}

    @pytest.mark.parametrize("bad", ["", "[]", "not json", "  ", None, 5])
    def test_parse_refuses_non_objects(self, bad):
        with pytest.raises(core.AudioError):
            core.parse_project(bad)

    def test_parse_size_cap(self):
        big = json.dumps({"x": "y" * (core.MAX_PROJECT_BYTES + 10)})
        with pytest.raises(core.AudioError) as exc:
            core.parse_project(big)
        assert exc.value.code == "payload_too_large"

    def test_write_and_read_back(self, plugin_env):
        work = core.work_dir("sfx", "ui_set")
        path = core.write_project(work, '{"schema": "sound-effects/1"}', "project.json")
        assert path.parent == work
        assert json.loads(path.read_text())["schema"] == "sound-effects/1"
        assert core.existing_project(work, "project.json") == path

    def test_write_refuses_path_like_filename(self, plugin_env):
        work = core.work_dir("sfx", "ui_set")
        with pytest.raises(PathError):
            core.write_project(work, "{}", "../escape.json")

    def test_missing_project_is_not_found(self, plugin_env):
        work = core.work_dir("music", "nothing")
        with pytest.raises(core.AudioError) as exc:
            core.existing_project(work, "song.json")
        assert exc.value.code == "not_found"


class TestSettings:
    def test_music_config_unset(self, plugin_env, monkeypatch):
        monkeypatch.delenv(core.ENV_MUSIC_CONFIG, raising=False)
        assert core.music_config() is None

    def test_music_config_must_be_a_file(self, plugin_env, tmp_path, monkeypatch):
        monkeypatch.setenv(core.ENV_MUSIC_CONFIG, str(tmp_path / "missing.json"))
        with pytest.raises(core.AudioError) as exc:
            core.music_config()
        assert exc.value.code == "audio_tool_missing"

    def test_music_config_from_env_file(self, plugin_env, tmp_path, monkeypatch):
        cfg = tmp_path / "local-config.json"
        cfg.write_text("{}")
        monkeypatch.setenv(core.ENV_MUSIC_CONFIG, str(cfg))
        assert core.music_config() == cfg.resolve()

    def test_tool_status_reports_without_installing(self, plugin_env, monkeypatch):
        monkeypatch.delenv(core.ENV_MUSIC_CONFIG, raising=False)
        status = core.tool_status()
        assert status["music_config"] == "not set"
        assert status["skills"][core.SFX_SKILL]["present"] is True
        assert status["skills"][core.MUSIC_SKILL]["present"] is True
        assert status["skills"][core.SFX_SKILL]["pin"] == core.SFX_PIN
        assert any("GPL" in item for item in status["not_bundled"])


class TestVendoredTree:
    def test_both_skills_vendored_with_licenses(self):
        for skill in (core.SFX_SKILL, core.MUSIC_SKILL):
            base = ROOT / "skills" / skill
            assert (base / "SKILL.md").read_text().startswith("---")
            assert "MIT License" in (base / "LICENSE").read_text()
        assert (ROOT / "skills" / core.SFX_SKILL / "LICENSES" / "music-production-MIT.txt").is_file()
        assert (ROOT / "skills" / core.MUSIC_SKILL / "assets" / "sadie2-d1" / "LICENSE.txt").is_file()

    def test_no_gpl_code_vendored(self):
        music = ROOT / "skills" / core.MUSIC_SKILL
        assert not (music / "scripts" / "surge_host.py").exists()
        assert not (music / "scripts" / "surgefx_host.py").exists()
        assert not (music / "LICENSES" / "GPL-3.0-or-later.txt").exists()
        for path in (ROOT / "skills").rglob("*"):
            if path.is_file() and path.suffix in (".py", ".txt", ".md"):
                text = path.read_text(errors="ignore")
                assert "GNU GENERAL PUBLIC LICENSE" not in text, path

    def test_no_audio_media_vendored(self):
        heavy = {".wav", ".flac", ".ogg", ".mp3", ".sf2", ".sf3", ".sfz", ".zip"}
        found = [p for p in (ROOT / "skills").rglob("*") if p.suffix.lower() in heavy]
        assert found == []

    def test_vendored_md_names_the_pins(self):
        text = (ROOT / "skills" / "VENDORED.md").read_text()
        assert core.SFX_PIN in text and core.MUSIC_PIN in text
        assert core.SFX_UPSTREAM in text and core.MUSIC_UPSTREAM in text

    def test_third_party_notices_cover_both(self):
        text = (ROOT / "THIRD_PARTY_NOTICES.md").read_text()
        for needle in ("sfx-skill", "music-skill", "FSD50K", "GPL", "SADIE", "CC BY"):
            assert needle in text
