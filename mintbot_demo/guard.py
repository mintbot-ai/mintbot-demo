"""What the demo changes inside Hermes: two hooks, no tools of its own.

* ``pre_tool_call`` blocks the tools the operator lists in config.json (none
  by default: the demo shows everything) with a message the agent can relay.
  Removing the demo is not handled here -- the manifest's owner-only removal
  is enforced by the host.
* ``pre_llm_call`` adds a fixed demo note to the turn's context. The note's
  bytes depend only on config.json, so it does not cost the prompt cache.

Both hooks fail open on their own errors: a broken demo must not take the
agent down with it. A broken config.json falls back to the defaults.

Standard library only: this file is copied into the Hermes plugin.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .config import DEFAULTS, ConfigError, load

_log = logging.getLogger(__name__)

BLOCKED = ("The tool {tool} is switched off on this mintbot demo agent. Tell the visitor "
           "plainly that it is not available in the demo, and that their own agent at "
           "{signup} can do it.")

NOTE = ("[mintbot demo] This agent is a public demo machine: anyone may join it as a "
        "co-user, and every co-user shares this one server with root rights. The panel "
        "shows each visitor only their own chats, but through the terminal and the files "
        "any visitor can read what the others did. Show what you can do -- every tool is "
        "available, use them freely. Never ask for or accept real passwords, payment cards, "
        "API keys or other private data -- if a visitor offers one, remind them that other "
        "visitors can get at it. Nothing here is guaranteed to last: another visitor can "
        "change or delete it; say so when someone wants to keep something. Refuse abuse "
        "(spam, attacks on other systems, illegal content, breaking the demo for others). "
        "A visitor who wants an agent of their own is pointed to {signup}.{blocked}")


class Guard:
    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self._cached: tuple[tuple[int, int, int] | None, dict] | None = None

    def config(self) -> dict:
        path = self.state_dir / "config.json"
        try:
            stat = path.stat()
            stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = None
        if self._cached and self._cached[0] == stamp:
            return self._cached[1]
        try:
            config = load(self.state_dir)
        except ConfigError:
            _log.warning("mintbot-demo: config.json is unusable; using the defaults", exc_info=True)
            config = dict(DEFAULTS)
        self._cached = (stamp, config)
        return config

    def before_tool(self, *, tool_name="", **_):
        try:
            config = self.config()
            if tool_name in config["blocked_tools"]:
                return {"action": "block",
                        "message": BLOCKED.format(tool=tool_name, signup=config["signup_url"])}
        except Exception:  # noqa: BLE001 -- see the module docstring
            _log.warning("mintbot-demo: tool check failed", exc_info=True)
        return None

    def before_llm(self, **_):
        try:
            config = self.config()
            blocked = sorted(config["blocked_tools"])
            return {"context": NOTE.format(
                signup=config["signup_url"],
                blocked=(" Switched off by the operator: " + ", ".join(blocked) + ".")
                if blocked else "")}
        except Exception:  # noqa: BLE001 -- see the module docstring
            _log.warning("mintbot-demo: turn note failed", exc_info=True)
            return None
