"""The demo's settings: one JSON file in the extension's state directory.

The operator edits ``$AXP_STATE_DIR/config.json``; every key is optional and
falls back to DEFAULTS. The Hermes plugin and the reset timer both read it,
so a change takes effect on the next turn / the next timer tick without a
reinstall. Nothing here imports outside the standard library: the same file
is copied into the Hermes plugin directory.
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_NAME = "config.json"

# Tools that act outside this throwaway machine or change who may use it.
# A visitor gets everything else.
DEFAULT_BLOCKED_TOOLS = (
    "invite_user",          # a co-user would outlive the reset
    "install_extension",    # third-party code with its own reach
    "uninstall_extension",
    "send_feedback",        # anonymous visitors would spam the team inbox
    "set_model",            # restarts the agent mid-demo for the next visitor
    "set_agent_name",       # the name is the panel record, not reset with the machine
    "update_persona",
    "manage_connections",   # OAuth to the visitor's real accounts
    "browser_vault",        # saved credentials
    "cronjob",              # background jobs spend credit after the visitor left
    "cronjob_manage",
    "wallclock_job",
)

DEFAULTS = {
    # Reset this many minutes after the last turn ...
    "idle_minutes": 20,
    # ... and at the latest this many minutes after the first turn since a reset.
    "max_minutes": 120,
    "blocked_tools": list(DEFAULT_BLOCKED_TOOLS),
    # Paths restored to their snapshot on every reset. A path that did not
    # exist at snapshot time is deleted. ``{hermes_home}`` is the Hermes home.
    "paths": [
        "{hermes_home}/state.db",
        "{hermes_home}/state.db-wal",
        "{hermes_home}/state.db-shm",
        "{hermes_home}/sessions",
        "{hermes_home}/memories",
        "{hermes_home}/skills",
        "{hermes_home}/cron",
        "/root/projects",
        "/root/mintbot-users",
        "/var/lib/mintbot-agent/uploads",
        "/var/lib/mintbot-agent/uploads.db",
        "/opt/mintbot-agent/files",
        "/opt/mintbot-agent/public",
    ],
    # The unit stopped while the paths are restored (it holds state.db open,
    # and stopping it ends every process a visitor started from the terminal).
    "gateway_unit": "hermes-gateway.service",
    # Where a visitor who wants to keep an agent is sent.
    "signup_url": "https://mintbot.ai/",
}


class ConfigError(ValueError):
    """config.json is not usable; the message names the key."""


def load(state_dir: Path) -> dict:
    """DEFAULTS overlaid with config.json. A missing file is the defaults;
    a broken one is an error, never a silent fallback that would drop the
    operator's tool blocklist."""
    path = Path(state_dir) / CONFIG_NAME
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(f"{path}: {exc}") from None
        if not isinstance(data, dict):
            raise ConfigError(f"{path}: must be a JSON object")
    merged = {**DEFAULTS, **data}
    for key in ("idle_minutes", "max_minutes"):
        value = merged[key]
        if type(value) is not int or value < 1:
            raise ConfigError(f"{key} must be a positive integer")
    if merged["idle_minutes"] > merged["max_minutes"]:
        raise ConfigError("idle_minutes must not exceed max_minutes")
    for key in ("blocked_tools", "paths"):
        value = merged[key]
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise ConfigError(f"{key} must be a list of non-empty strings")
    for key in ("gateway_unit", "signup_url"):
        if not isinstance(merged[key], str):
            raise ConfigError(f"{key} must be a string")
    return merged


def resolve_paths(config: dict, hermes_home: Path) -> list[Path]:
    """The configured paths, absolute, with ``{hermes_home}`` filled in.
    Relative paths and ``..`` are refused: reset deletes what these name."""
    out = []
    for raw in config["paths"]:
        path = Path(raw.replace("{hermes_home}", str(hermes_home)))
        if not path.is_absolute() or ".." in path.parts or len(path.parts) < 3:
            raise ConfigError(f"unsafe reset path: {raw}")
        out.append(path)
    return out
