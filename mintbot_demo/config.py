"""The demo's settings: one JSON file in the extension's state directory.

The operator edits ``$AXP_STATE_DIR/config.json``; every key is optional and
falls back to DEFAULTS. The Hermes plugin and the watchdog both read it, so a
change takes effect on the next turn / the next watchdog check without a
reinstall. Nothing here imports outside the standard library: the same file
is copied into the Hermes plugin directory.
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_NAME = "config.json"

# The demo is there to show everything the agent can do, so no tool is off by
# default. Removing the demo itself is owner-only through the manifest's
# "management": {"removal": "owner"}, which the host enforces in the panel,
# the local API and the agent's own uninstall_extension tool. The operator
# can still switch tools off here.
DEFAULT_BLOCKED_TOOLS = ()

DEFAULTS = {
    "blocked_tools": list(DEFAULT_BLOCKED_TOOLS),
    # Where a visitor who wants an agent of their own is sent.
    "signup_url": "https://mintbot.ai/",
    # The unit the watchdog keeps running.
    "gateway_unit": "hermes-gateway.service",
    # Answers 2xx while the gateway is able to take a turn. "" skips the probe
    # and trusts systemd's word alone.
    "health_url": "http://127.0.0.1:8642/health",
    # The watchdog checks every two minutes. A gateway that has been unwell
    # for this many checks in a row is restarted ...
    "restart_after_checks": 3,
    # ... and after this many its pinned files are put back first.
    "restore_after_checks": 6,
    # Files copied aside while the agent is known to work (``mintbot-demo
    # pin``) and put back when restarts alone do not help. ``{hermes_home}``
    # is the Hermes home. Never list a file whose content rotates (auth.json:
    # an old sign-in token put back would end the sign-in for good).
    "pinned_paths": ["{hermes_home}/config.yaml"],
    # Below this much free space on / the watchdog empties caches and old
    # temporary files.
    "min_free_mb": 1024,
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
    for key in ("restart_after_checks", "restore_after_checks", "min_free_mb"):
        value = merged[key]
        if type(value) is not int or value < 1:
            raise ConfigError(f"{key} must be a positive integer")
    if merged["restart_after_checks"] > merged["restore_after_checks"]:
        raise ConfigError("restart_after_checks must not exceed restore_after_checks")
    for key in ("blocked_tools", "pinned_paths"):
        value = merged[key]
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise ConfigError(f"{key} must be a list of non-empty strings")
    for key in ("gateway_unit", "signup_url", "health_url"):
        if not isinstance(merged[key], str):
            raise ConfigError(f"{key} must be a string")
    if not merged["gateway_unit"]:
        raise ConfigError("gateway_unit must not be empty")
    return merged


def resolve_paths(config: dict, hermes_home: Path) -> list[Path]:
    """The pinned paths, absolute, with ``{hermes_home}`` filled in. Relative
    paths, ``..`` and top-level entries are refused: a restore overwrites
    what these name."""
    out = []
    for raw in config["pinned_paths"]:
        path = Path(raw.replace("{hermes_home}", str(hermes_home)))
        if not path.is_absolute() or ".." in path.parts or len(path.parts) < 3:
            raise ConfigError(f"unsafe pinned path: {raw}")
        out.append(path)
    return out
