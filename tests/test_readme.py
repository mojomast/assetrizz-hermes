"""The README must not drift from the code: tool tables, links, images and the demo's size budget."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from assetrizz_plugin.tools import tool_specs

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _gen():
    spec = importlib.util.spec_from_file_location("gen_readme_tables", ROOT / "scripts" / "gen_readme_tables.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_tool_tables_match_the_registered_schemas():
    gen = _gen()
    assert gen.current(README) == README, "README tool tables are stale: run python scripts/gen_readme_tables.py"


def test_every_registered_tool_and_op_is_in_the_readme():
    block = README.split("<!-- TOOLS:BEGIN", 1)[1].split("<!-- TOOLS:END -->", 1)[0]
    for spec in tool_specs():
        assert f"`{spec['name']}`" in block
        for op in spec["schema"]["parameters"]["properties"]["op"]["enum"]:
            assert f"| `{op}` |" in block


def test_skill_ids_in_the_readme_exist():
    for skill in re.findall(r"`assetrizz:([a-z-]+)`", README):
        assert (ROOT / "skills" / skill / "SKILL.md").is_file(), skill


def _local_targets(text: str):
    for target in re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        yield target.split("#", 1)[0]


def test_relative_links_and_images_resolve():
    for doc in (ROOT / "README.md", ROOT / "docs" / "demo.md", ROOT / "examples" / "demo-game" / "README.md"):
        text = doc.read_text(encoding="utf-8")
        for target in _local_targets(text):
            if not target:
                continue
            assert (doc.parent / target).exists(), f"{doc.name}: {target}"


def test_readme_has_no_private_hosts_or_paths():
    for doc in (ROOT / "README.md", ROOT / "docs" / "demo.md", ROOT / "docs" / "demo" / "steps.json"):
        text = doc.read_text(encoding="utf-8")
        assert not re.search(r"/home/[a-z]|/Users/[A-Za-z]|/workspace/|\b\d{1,3}(?:\.\d{1,3}){3}\b(?<!127\.0\.0\.1)", text.replace("127.0.0.1", "")), doc.name
        assert "/tmp/" not in text, doc.name


def test_stale_claims_are_gone():
    assert "No subprocesses are spawned" not in README
    assert "hermes-assetrizz[audio]" not in README


def test_demo_assets_stay_small():
    audio = sum(p.stat().st_size for p in (ROOT / "examples" / "demo-game" / "assets" / "audio").iterdir())
    assert audio < 400_000
    total = sum(p.stat().st_size for base in ("examples", "docs/demo") for p in (ROOT / base).rglob("*") if p.is_file())
    assert total < 1_500_000
