"""mintbot Demo Hermes plugin. Installed by the mintbot.ai/mintbot-demo AXP
extension; guard.py and config.py are copies of the extension's own modules.
"""
import json
from pathlib import Path

from .guard import Guard


def register(ctx) -> None:
    settings = json.loads((Path(__file__).parent / "demo.json").read_text())
    guard = Guard(Path(settings["state_dir"]))
    ctx.register_hook("pre_tool_call", guard.before_tool)
    ctx.register_hook("pre_llm_call", guard.before_llm)
