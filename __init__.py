"""Hermes plugin entrypoint for assetrizz. Registers the skill and tools."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from assetrizz_plugin import PLUGIN_ID, SKILL_ID  # noqa: E402

# Injected via ctx.register_system_prompt_section so the agent can find the
# tools when Hermes Tool Search defers them. Keep this short.
ASSETRIZZ_SYSTEM_PROMPT_SECTION = (
    "Assetrizz is a local 2D game-asset library. Drive it ONLY with "
    "assetrizz_search, assetrizz_scene and assetrizz_audio (toolset assetrizz). If those tools "
    "are not in your visible list, call "
    f'tool_search(["assetrizz"]) or skill_view("{SKILL_ID}"), then use them. '
    "Search first, then create a scene and place/tile assets by slug or id. "
    "render writes a PNG under the export dir — do not embed full images. "
    "The compose pane live-previews the current scene. For game audio use "
    "assetrizz_audio (sound effects and music as MIDI; skills sound-effects and "
    "music-production); it never downloads recordings or sound banks."
)


from hermes_sdk import Plugin

from assetrizz_plugin import hermes_adapter as _sdk
from assetrizz_plugin.tools import register_tools

plugin = Plugin()
_sdk.activate(plugin)
_sdk.register_skills(plugin, _ROOT)


class _Declarations:
    def register_tool(self, *, name, toolset, schema, handler, description=""):
        _sdk.add_tool(plugin, name=name, toolset=toolset, schema=schema,
                      handler=handler, description=description)


register_tools(_Declarations())
plugin.system_prompt_section("assetrizz-composer", ASSETRIZZ_SYSTEM_PROMPT_SECTION)
