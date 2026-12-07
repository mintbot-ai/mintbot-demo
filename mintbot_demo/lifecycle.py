"""AXP lifecycle hooks for mintbot Demo (install, upgrade, enable, disable,
uninstall, health). install.sh & co. exec ``python3 -m mintbot_demo.lifecycle
<hook>`` from the unpacked artifact.

What an install leaves on the machine:

* ``$AXP_PREFIX/lib`` (the package and the plugin's source) +
  ``$AXP_PREFIX/bin/mintbot-demo`` (CLI)
* ``$AXP_HERMES_HOME/plugins/mintbot_demo`` -- the Hermes plugin, enabled
* ``/etc/systemd/system/mintbot-demo-watch.{service,timer}`` -- the watchdog
* ``$AXP_STATE_DIR/config.json`` (kept across upgrades) and
  ``$AXP_STATE_DIR/pinned``, the settings as they were at install

The hooks never stop or restart the Hermes gateway themselves: an install
started from a chat turn runs inside that gateway's turn, and stopping it
would cut the install's own answer off. The restart that loads (or unloads)
the plugin runs ~20 s later in a transient systemd unit instead.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .config import CONFIG_NAME, DEFAULTS, ConfigError, load
from .watchdog import Watchdog

PLUGIN = "mintbot_demo"
OWNER = ".mintbot-demo"  # marker file: the plugin directory is ours to replace
UNIT = "mintbot-demo-watch"
SETTLE_UNIT = "mintbot-demo-settle"
SYSTEMD_DIR = Path("/etc/systemd/system")

SERVICE = """[Unit]
Description=mintbot Demo: keep the demo agent answering

[Service]
Type=oneshot
ExecStart={launcher} watch
"""

PAGES = "mintbot-demo-pages.service"
PAGE_UNIT = """[Unit]
Description=mintbot Demo: read-only public page renderer

[Service]
ExecStart={launcher} pages
RuntimeDirectory=mintbot-demo-pages
RuntimeDirectoryMode=0700
UMask=0077
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=read-only
PrivateDevices=yes
PrivateTmp=yes
PrivateNetwork=yes
# Do not expose the machine's D-Bus/systemd control sockets to the renderer.
TemporaryFileSystem=/run
BindPaths=/run/mintbot-demo-pages
RestrictAddressFamilies=AF_UNIX
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
Restart=on-failure

[Install]
WantedBy=multi-user.target
"""

TIMER = """[Unit]
Description=mintbot Demo: check the demo agent every two minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=2min
AccuracySec=15s

[Install]
WantedBy=timers.target
"""


class Lifecycle:
    def __init__(self, env=None, run=subprocess.run, systemd_dir: Path = SYSTEMD_DIR, euid=None):
        self.env = dict(os.environ if env is None else env)
        self.run = run
        self.systemd_dir = Path(systemd_dir)
        self.euid = os.geteuid() if euid is None else euid
        # The unpacked artifact during a hook; $AXP_PREFIX/lib for the watchdog.
        self.source = Path(__file__).resolve().parent.parent
        self.prefix = Path(self.env.get("AXP_PREFIX") or "/opt/mintbot-demo")
        self.state = Path(self.env.get("AXP_STATE_DIR") or "/var/lib/axp/mintbot.ai/mintbot-demo")
        self.hermes = Path(self.env.get("AXP_HERMES_HOME") or self.env.get("HERMES_HOME")
                           or "/root/.hermes")
        self.plugin_dir = self.hermes / "plugins" / PLUGIN
        self.launcher = self.prefix / "bin" / "mintbot-demo"

    # -- helpers ----------------------------------------------------------

    def sh(self, *args: str, check=True):
        return self.run(list(args), check=check, timeout=120)

    def select_plugin(self, on: bool) -> None:
        python = Path('/opt/mintbot-agent/local-api/venv/bin/python3')
        helper = self.source / 'mintbot_demo' / 'plugin_selection.py'
        self.sh(str(python), '-I', str(helper), str(self.hermes), 'enable' if on else 'disable')

    def require_vps(self) -> None:
        if self.euid != 0:
            raise RuntimeError("mintbot Demo needs root: its watchdog starts and repairs the agent")
        if self.env.get("MINTBOT_AGENT_HOME"):
            raise RuntimeError("mintbot Demo is for a mintbot VPS, not a mintbot local computer")
        if not shutil.which("systemctl"):
            raise RuntimeError("mintbot Demo needs systemd for its watchdog timer")

    def schedule_gateway_restart(self) -> None:
        """Restart the gateway ~20 s from now, outside this hook."""
        self.sh("systemctl", "reset-failed", SETTLE_UNIT + ".service", check=False)
        self.sh("systemctl", "stop", SETTLE_UNIT + ".timer", check=False)
        self.sh("systemd-run", "--unit", SETTLE_UNIT, "--on-active=20",
                "--timer-property=AccuracySec=1s", "--collect", str(self.launcher), "restart-gateway")

    # -- pieces -----------------------------------------------------------

    def install_code(self) -> None:
        lib = self.prefix / "lib"
        lib.mkdir(parents=True, exist_ok=True)
        # The plugin's source stays in the prefix so the watchdog can put the
        # plugin back after a visitor deleted it.
        for package in ("mintbot_demo", "plugin"):
            target = lib / package
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(self.source / package, target,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        self.launcher.parent.mkdir(parents=True, exist_ok=True)
        # -P: the caller's cwd never shadows the installed package.
        self.launcher.write_text(
            "#!/bin/sh\nset -eu\n"
            f"export PYTHONPATH={shlex.quote(str(lib))}\n"
            f"export AXP_PREFIX={shlex.quote(str(self.prefix))}\n"
            f"export AXP_STATE_DIR={shlex.quote(str(self.state))}\n"
            f"export AXP_HERMES_HOME={shlex.quote(str(self.hermes))}\n"
            'exec /usr/bin/python3 -P -m mintbot_demo "$@"\n')
        self.launcher.chmod(0o755)

    def install_config(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        os.chmod(self.state, 0o700)
        path = self.state / CONFIG_NAME
        if not path.exists():
            path.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
        load(self.state)  # an operator's broken edit fails the install loudly

    def install_plugin(self) -> None:
        if self.plugin_dir.exists() and not (self.plugin_dir / OWNER).exists():
            raise RuntimeError(f"refusing to replace an unrelated Hermes plugin at {self.plugin_dir}")
        staging = self.plugin_dir.with_name(PLUGIN + ".new")
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        for name in ("plugin.yaml", "__init__.py"):
            shutil.copy2(self.source / "plugin" / name, staging / name)
        for name in ("guard.py", "config.py"):
            shutil.copy2(self.source / "mintbot_demo" / name, staging / name)
        (staging / "demo.json").write_text(json.dumps({"state_dir": str(self.state)}) + "\n")
        (staging / OWNER).write_text("Installed by the mintbot.ai/mintbot-demo extension.\n")
        if self.plugin_dir.exists():
            shutil.rmtree(self.plugin_dir)
        staging.rename(self.plugin_dir)

    def repair_plugin(self) -> bool:
        """Put the plugin back if it is gone (the watchdog); whether it was."""
        if (self.plugin_dir / OWNER).exists():
            return False
        self.install_plugin()
        self.select_plugin(True)
        return True

    def install_units(self) -> None:
        (self.systemd_dir / PAGES).write_text(PAGE_UNIT.format(launcher=shlex.quote(str(self.launcher))))
        (self.systemd_dir / f"{UNIT}.service").write_text(
            SERVICE.format(launcher=shlex.quote(str(self.launcher))))
        (self.systemd_dir / f"{UNIT}.timer").write_text(TIMER)
        self.sh("systemctl", "daemon-reload")

    def switch(self, on: bool) -> None:
        if on:
            self.sh("systemctl", "enable", PAGES)
            self.sh("systemctl", "restart", PAGES)  # upgrades replace an already-running process
        else:
            self.sh("systemctl", "disable", "--now", PAGES)
        self.select_plugin(on)
        self.sh("systemctl", "enable" if on else "disable", "--now", f"{UNIT}.timer")

    # -- hooks ------------------------------------------------------------

    def install(self) -> None:
        self.require_vps()
        self.install_code()
        self.install_config()
        self.install_plugin()
        self.install_units()
        # Only the initial install or an explicit operator pin sets the baseline.
        watchdog = Watchdog(self.state, self.hermes, load(self.state))
        if not watchdog.pinned.exists():
            watchdog.pin()
        if self.env.get("AXP_ENABLED", "1") == "1":
            self.switch(True)
            self.schedule_gateway_restart()
        else:
            self.sh("systemctl", "disable", "--now", PAGES)
        print("mintbot Demo installed. In ~20 s the agent restarts once to load the demo plugin.")

    upgrade = install

    def enable(self) -> None:
        self.require_vps()
        self.switch(True)
        self.schedule_gateway_restart()

    def disable(self) -> None:
        self.require_vps()
        self.switch(False)
        self.schedule_gateway_restart()

    def uninstall(self) -> None:
        self.require_vps()
        try:
            gateway = load(self.state)["gateway_unit"]
        except ConfigError:
            gateway = DEFAULTS["gateway_unit"]
        # The timer goes first: the watchdog would put the plugin back.
        self.sh("systemctl", "disable", "--now", f"{UNIT}.timer", check=False)
        self.sh("systemctl", "disable", "--now", PAGES, check=False)
        (self.systemd_dir / PAGES).unlink(missing_ok=True)
        for suffix in ("service", "timer"):
            path = self.systemd_dir / f"{UNIT}.{suffix}"
            if path.exists():
                path.unlink()
        self.sh("systemctl", "daemon-reload", check=False)
        if self.plugin_dir.exists() and (self.plugin_dir / OWNER).exists():
            self.select_plugin(False)
            shutil.rmtree(self.plugin_dir)
        if not self.env.get("AXP_HOST") and self.prefix.exists():
            shutil.rmtree(self.prefix)  # a host owns and removes its prefix itself
        if self.env.get("AXP_PURGE") == "1" and self.state.exists():
            shutil.rmtree(self.state)
        # The host may remove the prefix right after this hook, so the restart
        # that unloads the plugin must not depend on the launcher.
        self.sh("systemctl", "stop", SETTLE_UNIT + ".timer", check=False)
        self.sh("systemd-run", "--unit", SETTLE_UNIT, "--on-active=20", "--collect",
                "systemctl", "restart", gateway, check=False)

    def health(self) -> None:
        problems = []
        try:
            load(self.state)
        except ConfigError as exc:
            problems.append(f"config.json: {exc}")
        if not (self.plugin_dir / OWNER).exists():
            problems.append("the Hermes plugin is missing")
        if not (self.state / "pinned" / "index.json").exists():
            problems.append("no pinned settings (run: mintbot-demo pin)")
        enabled = self.env.get("AXP_ENABLED", "1") == "1"
        timer = self.sh("systemctl", "is-active", "--quiet", f"{UNIT}.timer", check=False)
        if enabled and timer.returncode != 0:
            problems.append("the watchdog timer is not running")
        if enabled and self.sh("systemctl", "is-active", "--quiet", PAGES, check=False).returncode:
            problems.append("the public page renderer is not running")
        if problems:
            raise RuntimeError("; ".join(problems))
        print("mintbot Demo is healthy")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    hooks = ("install", "upgrade", "enable", "disable", "uninstall", "health")
    if len(argv) != 1 or argv[0] not in hooks:
        print(f"usage: python3 -m mintbot_demo.lifecycle {{{'|'.join(hooks)}}}", file=sys.stderr)
        return 2
    try:
        getattr(Lifecycle(), argv[0])()
    except (RuntimeError, ConfigError, OSError, subprocess.SubprocessError) as exc:
        print(f"mintbot-demo {argv[0]}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
