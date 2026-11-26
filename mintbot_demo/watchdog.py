"""Keep the demo agent answering.

Every visitor of a demo machine is root on it, so sooner or later one of them
stops the gateway, breaks its settings or fills the disk. A systemd timer
runs ``mintbot-demo watch`` every two minutes; each check

* frees space when / is nearly full (journal, package cache, temporary files
  older than a day -- never anything a visitor made in a project),
* puts the Hermes plugin back when it was deleted,
* starts the gateway when it is stopped, masked or failed,
* restarts it when it runs but has not answered for ``restart_after_checks``
  checks in a row, and
* after ``restore_after_checks`` puts the pinned files back first: the copies
  ``mintbot-demo pin`` took while the agent worked. The file a restore
  replaces is kept beside it as ``<name>.demo-broken``.

The platform's own services (nginx, the local API) are healed by mintbot
itself and are not touched here.
"""
from __future__ import annotations

import contextlib
import fcntl
import filecmp
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from .config import resolve_paths

PINNED = "pinned"
INDEX = "index.json"
STATE = "watch.json"
LOCK = "watch.lock"
BROKEN_SUFFIX = ".demo-broken"

# systemd's words for a unit nothing is going to bring up by itself.
DOWN = ("inactive", "failed")

CLEANUPS = (
    ("journalctl", "--vacuum-size=100M"),
    ("apt-get", "clean"),
    ("find", "/tmp", "/var/tmp", "-xdev", "-mindepth", "1", "-mtime", "+0", "-delete"),
)


def _run(args):
    return subprocess.run(list(args), capture_output=True, text=True, timeout=180)


def _answers(url: str) -> bool:
    # No proxy: the probe is for this machine's own gateway.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=10) as response:
            return 200 <= response.status < 300
    except (OSError, ValueError):
        return False


def _free_mb() -> int:
    return shutil.disk_usage("/").free // (1024 * 1024)


class Watchdog:
    """One demo machine's watchdog. Everything that touches the machine is
    injectable for tests; ``repair_plugin`` returns whether it had to act."""

    def __init__(self, state_dir: Path, hermes_home: Path, config: dict, run=_run,
                 answers=_answers, free_mb=_free_mb, repair_plugin=None, clock=time.time):
        self.state_dir = Path(state_dir)
        self.hermes_home = Path(hermes_home)
        self.config = config
        self.unit = config["gateway_unit"]
        self.run = run
        self.answers = answers
        self.free_mb = free_mb
        self.repair_plugin = repair_plugin
        self.clock = clock

    @property
    def pinned(self) -> Path:
        return self.state_dir / PINNED

    @contextlib.contextmanager
    def locked(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / LOCK, "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    # -- pinned files -----------------------------------------------------

    def pin(self) -> dict:
        """Copy the pinned paths aside as the known-good ones."""
        with self.locked():
            staging = self.pinned.with_name(PINNED + ".new")
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(mode=0o700)
            files = []
            for number, path in enumerate(resolve_paths(self.config, self.hermes_home)):
                stored = None
                if path.is_file() and not path.is_symlink():
                    stored = f"{number}-{path.name}"
                    shutil.copy2(path, staging / stored)
                files.append({"path": str(path), "stored": stored})
            (staging / INDEX).write_text(
                json.dumps({"taken": self.clock(), "files": files}, indent=2) + "\n")
            if self.pinned.exists():
                shutil.rmtree(self.pinned)
            staging.rename(self.pinned)
        return self.pin_index()

    def pin_index(self) -> dict:
        try:
            index = json.loads((self.pinned / INDEX).read_text())
        except (OSError, ValueError):
            return {}
        return index if isinstance(index, dict) else {}

    def restore_pinned(self) -> list[str]:
        """Put back every pinned file that is gone or differs; the paths restored."""
        restored = []
        for entry in self.pin_index().get("files", []):
            if not entry.get("stored"):
                continue
            live, stored = Path(entry["path"]), self.pinned / entry["stored"]
            try:
                if not stored.is_file() or (live.is_file() and filecmp.cmp(live, stored, shallow=False)):
                    continue
                if live.is_file():
                    shutil.copy2(live, live.with_name(live.name + BROKEN_SUFFIX))
                live.parent.mkdir(parents=True, exist_ok=True)
                staging = live.with_name(live.name + ".demo-restore")
                shutil.copy2(stored, staging)
                os.replace(staging, live)
            except OSError:
                continue  # the other files may still be what the gateway needs
            restored.append(str(live))
        return restored

    # -- the gateway ------------------------------------------------------

    def systemctl(self, *args: str):
        return self.run(["systemctl", *args])

    def unit_state(self) -> str:
        return (self.systemctl("is-active", self.unit).stdout or "").strip() or "unknown"

    def well(self, unit_state: str) -> bool:
        if unit_state != "active":
            return False
        return not self.config["health_url"] or bool(self.answers(self.config["health_url"]))

    def start(self) -> None:
        for verb in ("unmask", "reset-failed", "enable"):
            self.systemctl(verb, self.unit)
        self.systemctl("--no-block", "start", self.unit)

    def restart(self) -> None:
        # --no-block: the gateway drains its live turns for minutes on a stop.
        self.systemctl("--no-block", "restart", self.unit)

    # -- the check --------------------------------------------------------

    def free_space(self) -> list[str]:
        before = self.free_mb()
        if before >= self.config["min_free_mb"]:
            return []
        for command in CLEANUPS:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                self.run(command)
        return [f"freed disk space ({before} MB free before, {self.free_mb()} MB after)"]

    def plugin_back(self, actions: list[str]) -> bool:
        if self.repair_plugin is None:
            return False
        try:
            back = bool(self.repair_plugin())
        except Exception as exc:  # noqa: BLE001 -- the gateway checks below must still run
            actions.append(f"could not put the Hermes plugin back: {exc}")
            return False
        if back:
            actions.append("put the Hermes plugin back")
        return back

    def load_state(self) -> dict:
        try:
            state = json.loads((self.state_dir / STATE).read_text())
        except (OSError, ValueError):
            state = {}
        if not isinstance(state, dict) or type(state.get("strikes")) is not int:
            state = {"strikes": 0}
        return state

    def check(self) -> dict:
        """One watchdog round; the report names what was done, if anything."""
        with self.locked():
            state = self.load_state()
            actions = self.free_space()
            plugin_back = self.plugin_back(actions)
            unit = self.unit_state()
            well = self.well(unit)
            strikes = 0 if well else state["strikes"] + 1
            if unit in DOWN:
                self.start()
                actions.append(f"started {self.unit} (it was {unit})")
            if not well and strikes >= self.config["restore_after_checks"]:
                restored = self.restore_pinned()
                if restored:
                    actions.append("put back the pinned " + ", ".join(restored))
                self.restart()
                actions.append(f"restarted {self.unit} (unwell for {strikes} checks)")
                strikes = 0  # the ladder starts over
            elif not well and strikes == self.config["restart_after_checks"] and unit not in DOWN:
                self.restart()
                actions.append(f"restarted {self.unit} (unwell for {strikes} checks)")
            elif well and plugin_back:
                self.restart()
                actions.append(f"restarted {self.unit} to load the plugin")
            now = self.clock()
            state.update(strikes=strikes, checked=now, gateway=unit, well=well)
            if actions:
                state.update(last_actions=actions, last_action_at=now)
            (self.state_dir / STATE).write_text(json.dumps(state, indent=2) + "\n")
            return {"gateway": unit, "well": well, "strikes": strikes, "actions": actions}

    def status(self) -> dict:
        unit = self.unit_state()
        return {**self.load_state(), "gateway": unit, "well": self.well(unit),
                "free_mb": self.free_mb(), "pinned": self.pin_index()}
