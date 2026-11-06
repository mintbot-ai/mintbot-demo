"""What the demo changes inside Hermes: two hooks, no tools of its own.

* ``pre_tool_call`` blocks the configured tools with a message the agent can
  relay to the visitor.
* ``pre_llm_call`` records that a visitor is active (the reset timer reads
  the markers) and adds a fixed demo note to the turn's context. The note's
  bytes depend only on config.json, so it does not cost the prompt cache.

Both hooks fail open on their own errors: a broken demo must not take the
agent down with it. A broken config.json is the one exception for the tool
hook -- it blocks every tool on the list it can no longer read, by falling
back to the defaults, never to an empty list.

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

NOTE = ("[mintbot demo] This agent is a public demo machine shared by anonymous visitors. "
        "Everything made here (chats, files, memory, skills) is erased automatically "
        "{idle} minutes after the visitor goes quiet, and at the latest {max} minutes after "
        "they started. Say so when the visitor wants to keep or come back to something; "
        "never promise that work will persist. Never ask for or accept real passwords, "
        "payment cards, API keys or other personal secrets -- if the visitor offers one, "
        "tell them not to share it on a demo. Switched off in the demo: {tools}. A visitor "
        "who wants an agent of their own is pointed to {signup}.")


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
            return {"context": NOTE.format(
                idle=config["idle_minutes"], max=config["max_minutes"],
                tools=", ".join(sorted(config["blocked_tools"])) or "nothing",
                signup=config["signup_url"])}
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
