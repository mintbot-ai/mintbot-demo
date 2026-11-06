"""What the demo changes inside Hermes: two hooks, no tools of its own.

* ``pre_tool_call`` blocks the tools the operator lists in config.json (none
  by default: the demo shows everything) with a message the agent can relay.
  Removing the demo is not handled here -- the manifest's owner-only removal
  is enforced by the host.
* ``pre_llm_call`` records that a visitor is active (the reset timer reads
  the markers) and adds a fixed demo note to the turn's context. The note's
  bytes depend only on config.json, so it does not cost the prompt cache.

Both hooks fail open on their own errors: a broken demo must not take the
agent down with it. A broken config.json falls back to the defaults.

Standard library only: this file is copied into the Hermes plugin.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from .config import DEFAULTS, ConfigError, load

_log = logging.getLogger(__name__)

ACTIVITY = "activity"
FIRST_ACTIVITY = "first_activity"

BLOCKED = ("The tool {tool} is switched off on this mintbot demo agent. Tell the visitor "
           "plainly that it is not available in the demo, and that their own agent at "
           "{signup} can do it.")

NOTE = ("[mintbot demo] This agent is a public demo machine: every visitor signs in as a "
        "co-user of this one agent, so visitors can see each other's chats, files and "
        "memory. Show what you can do -- every tool is available, use them freely. "
        "Everything made here is erased automatically {idle} minutes after the visitors go "
        "quiet, and at the latest {max} minutes after the first one started; say so when "
        "someone wants to keep or come back to something, and never promise that work will "
        "persist. Never ask for or accept real passwords, payment cards, API keys or other "
        "private data -- if a visitor offers one, remind them that other visitors can see "
        "it. Refuse abuse (spam, attacks on other systems, illegal content, breaking the "
        "demo for others). A visitor who wants an agent of their own is pointed to {signup}."
        "{blocked}")


class Guard:
    def __init__(self, state_dir: Path, clock=time.time):
        self.state_dir = Path(state_dir)
        self.clock = clock
        self._cached: tuple[float | None, dict] | None = None

    def config(self) -> dict:
        path = self.state_dir / "config.json"
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = None
        if self._cached and self._cached[0] == mtime:
            return self._cached[1]
        try:
            config = load(self.state_dir)
        except ConfigError:
            _log.warning("mintbot-demo: config.json is unusable; using the defaults", exc_info=True)
            config = dict(DEFAULTS)
        self._cached = (mtime, config)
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
            self.mark_activity()
            config = self.config()
            blocked = sorted(config["blocked_tools"])
            return {"context": NOTE.format(
                idle=config["idle_minutes"], max=config["max_minutes"],
                signup=config["signup_url"],
                blocked=(" Except, switched off by the operator: " + ", ".join(blocked) + ".")
                if blocked else "")}
        except Exception:  # noqa: BLE001 -- see the module docstring
            _log.warning("mintbot-demo: turn note failed", exc_info=True)
            return None

    def mark_activity(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        now = self.clock()
        first = self.state_dir / FIRST_ACTIVITY
        if not first.exists():
            first.write_text(f"{now:.0f}\n")
        activity = self.state_dir / ACTIVITY
        activity.touch()
        os.utime(activity, (now, now))
