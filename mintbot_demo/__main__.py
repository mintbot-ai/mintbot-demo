"""mintbot-demo CLI (installed as $AXP_PREFIX/bin/mintbot-demo).

  mintbot-demo status              gateway, last watchdog round, pinned files (JSON)
  mintbot-demo watch               one watchdog round (the timer)
  mintbot-demo pin                 make the settings as they are now the known-good ones
  mintbot-demo restart-gateway     restart Hermes (loads / unloads the plugin)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import DEFAULTS, ConfigError, load
from .lifecycle import Lifecycle
from .watchdog import Watchdog


def watchdog(lenient: bool = False) -> Watchdog:
    state = Path(os.environ.get("AXP_STATE_DIR") or "/var/lib/axp/mintbot.ai/mintbot-demo")
    hermes = Path(os.environ.get("AXP_HERMES_HOME") or "/root/.hermes")
    try:
        config = load(state)
    except ConfigError as exc:
        if not lenient:
            raise
        # A visitor can break config.json too; the watchdog works on regardless.
        print(f"mintbot-demo: {exc}; using the defaults", file=sys.stderr)
        config = dict(DEFAULTS)
    return Watchdog(state, hermes, config, repair_plugin=Lifecycle().repair_plugin)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mintbot-demo")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("status", "watch", "pin", "restart-gateway", "pages"):
        sub.add_parser(command)
    args = parser.parse_args(argv)
    try:
        if args.command == "pages":
            from .page_server import serve
            serve()
            return 0
        if args.command == "status":
            out = watchdog(lenient=True).status()
        elif args.command == "watch":
            out = watchdog(lenient=True).check()
            if not out["actions"]:
                out = None  # a quiet round leaves the journal alone
        elif args.command == "pin":
            out = watchdog().pin()
        else:
            unit = watchdog(lenient=True).unit
            subprocess.run(["systemctl", "restart", unit], check=True)
            out = {"restarted": unit}
    except (ConfigError, OSError, subprocess.SubprocessError) as exc:
        print(f"mintbot-demo {args.command}: {exc}", file=sys.stderr)
        return 1
    if out is not None:
        print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
