"""Snapshot the demo machine once, put it back after every visitor.

The snapshot (``$AXP_STATE_DIR/golden``) holds a copy of every configured
path, or the note that it did not exist. A reset stops the Hermes gateway --
which also ends every process a visitor started from the terminal, they run
in its cgroup -- deletes each path, copies the snapshot back with owner, mode
and timestamps, and starts the gateway again.

Only the configured paths are touched. The platform's own files (nginx, the
local API, the Hermes install, config.yaml, env) are left to mintbot's own
healing; they are not the demo's to restore.

The timer calls ``reset --if-due`` every couple of minutes. A reset is due
when a visitor has been active since the last reset and either has been
quiet for ``idle_minutes`` or started more than ``max_minutes`` ago.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .config import resolve_paths
from .guard import ACTIVITY, FIRST_ACTIVITY

GOLDEN = "golden"
TREE = "tree"
INDEX = "index.json"
LAST_RESET = "last_reset"
LOCK = "reset.lock"


class ResetError(RuntimeError):
    pass


def _systemctl(*args: str) -> None:
    subprocess.run(["systemctl", *args], check=True, timeout=120)


class Machine:
    """One demo machine. ``systemctl`` and ``clock`` are injectable for tests."""

    def __init__(self, state_dir: Path, hermes_home: Path, config: dict,
                 systemctl=_systemctl, clock=time.time):
        self.state_dir = Path(state_dir)
        self.hermes_home = Path(hermes_home)
        self.config = config
        self.systemctl = systemctl
        self.clock = clock

    @property
    def golden(self) -> Path:
        return self.state_dir / GOLDEN

    # -- locking and the gateway ------------------------------------------

    @contextlib.contextmanager
    def locked(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / LOCK, "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ResetError("another snapshot or reset is running") from None
            yield

    @contextlib.contextmanager
    def gateway_stopped(self):
        unit = self.config["gateway_unit"]
        if not unit:
            yield
            return
        self.systemctl("stop", unit)
        try:
            yield
        finally:
            # Start it again even when the copy failed: a demo with a stale
            # file is better than a demo with no agent.
            self.systemctl("start", unit)

    # -- snapshot ---------------------------------------------------------

    def snapshot(self) -> dict:
        paths = resolve_paths(self.config, self.hermes_home)
        with self.locked(), self.gateway_stopped():
            staging = self.state_dir / (GOLDEN + ".new")
            if staging.exists():
                shutil.rmtree(staging)
            (staging / TREE).mkdir(parents=True)
            index = {"taken_at": int(self.clock()), "paths": {}}
            for path in paths:
                if path.exists() or path.is_symlink():
                    _copy(path, _in_tree(staging, path))
                    index["paths"][str(path)] = "present"
                else:
                    index["paths"][str(path)] = "absent"
            (staging / INDEX).write_text(json.dumps(index, indent=2) + "\n")
            if self.golden.exists():
                shutil.rmtree(self.golden)
            staging.rename(self.golden)
            os.chmod(self.golden, 0o700)
            self._clear_activity()
        return index

    def index(self) -> dict:
        try:
            return json.loads((self.golden / INDEX).read_text())
        except (OSError, ValueError):
            raise ResetError("no snapshot yet: run `mintbot-demo snapshot` first") from None

    # -- reset ------------------------------------------------------------

    def due(self) -> str | None:
        """Why a reset is due now, or None."""
        activity = self.state_dir / ACTIVITY
        try:
            last_turn = activity.stat().st_mtime
        except OSError:
            return None
        now = self.clock()
        if now - last_turn >= self.config["idle_minutes"] * 60:
            return "idle"
        try:
            first = float((self.state_dir / FIRST_ACTIVITY).read_text().strip())
        except (OSError, ValueError):
            first = last_turn
        if now - first >= self.config["max_minutes"] * 60:
            return "max"
        return None

    def reset(self) -> dict:
        index = self.index()
        with self.locked(), self.gateway_stopped():
            for raw, kind in index["paths"].items():
                path = Path(raw)
                _remove(path)
                if kind == "present":
                    _copy(_in_tree(self.golden, path), path)
            self._clear_activity()
            (self.state_dir / LAST_RESET).write_text(f"{self.clock():.0f}\n")
        return {"reset_at": int(self.clock()), "paths": len(index["paths"])}

    def reset_if_due(self) -> dict | None:
        reason = self.due()
        if reason is None:
            return None
        return {**self.reset(), "reason": reason}

    def status(self) -> dict:
        out: dict = {"due": self.due(), "snapshot": None, "last_reset": None, "active_since": None}
        with contextlib.suppress(ResetError):
            index = self.index()
            configured = {str(p) for p in resolve_paths(self.config, self.hermes_home)}
            out["snapshot"] = {"taken_at": index["taken_at"], "paths": len(index["paths"]),
                               "matches_config": configured == set(index["paths"])}
        for key, name in (("last_reset", LAST_RESET), ("active_since", FIRST_ACTIVITY)):
            with contextlib.suppress(OSError, ValueError):
                out[key] = int(float((self.state_dir / name).read_text().strip()))
        return out

    def _clear_activity(self) -> None:
        for name in (ACTIVITY, FIRST_ACTIVITY):
            with contextlib.suppress(FileNotFoundError):
                (self.state_dir / name).unlink()


def _in_tree(root: Path, path: Path) -> Path:
    return root / TREE / path.relative_to(path.anchor)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _copy(src: Path, dst: Path) -> None:
    """Copy a file, symlink or tree with mode, times and -- as root -- owner."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, dst, symlinks=True)
        for root, dirs, files in os.walk(src):
            rel = Path(root).relative_to(src)
            for name in [".", *dirs, *files]:
                _chown_like(Path(root) / name, dst / rel / name)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)
        _chown_like(src, dst)


def _chown_like(src: Path, dst: Path) -> None:
    if os.geteuid() != 0:
        return
    st = os.lstat(src)
    os.lchown(dst, st.st_uid, st.st_gid)
