"""Read the demo timer's last completed check, never publish its free-form text."""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass

from pathlib import Path


# The timer runs every two minutes. Allow a missed round and execution jitter.
FRESH_SECONDS = 300
_MAX_BYTES = 32768
_CATEGORIES = (
    ('restarted ', 'Restarted gateway'), ('started ', 'Started gateway'),
    ('put back the pinned ', 'Restored settings'), ('freed disk space ', 'Freed disk space'),
    ('could not put the Hermes plugin back:', 'Plugin repair failed'),
    ('put the Hermes plugin back', 'Restored plugin'),
)


@dataclass(frozen=True)
class Watch:
    state: str = 'unknown'
    checked: int | None = None
    strikes: int | None = None
    action: str | None = None
    action_at: int | None = None


def _timestamp(value, latest):
    return int(value) if type(value) in (float, int) and 1 <= value <= latest else None


def read_watch(state: Path, now: float) -> Watch:
    try:
        fd = os.open(state / 'watch.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return Watch()
            raw = handle.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            return Watch()
        report = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return Watch()
    if not isinstance(report, dict):
        return Watch()
    checked = _timestamp(report.get('checked'), now)
    well, strikes = report.get('well'), report.get('strikes')
    if checked is None or type(well) is not bool or type(strikes) is not int or not 0 <= strikes <= 2**31 - 1:
        return Watch()
    status = 'stale' if now - checked > FRESH_SECONDS else ('healthy' if well and not strikes else 'degraded')
    actions = report.get('last_actions')
    at = _timestamp(report.get('last_action_at'), report['checked'])
    action = None
    if at is not None and isinstance(actions, list) and actions and isinstance(actions[-1], str):
        action = next((label for prefix, label in _CATEGORIES if actions[-1].startswith(prefix)), 'Maintenance')
    return Watch(status, checked, strikes, action, at if action else None)
