"""mintbot-demo CLI (installed as $AXP_PREFIX/bin/mintbot-demo).

  mintbot-demo status              snapshot, last reset, whether one is due (JSON)
  mintbot-demo snapshot            make the machine as it is now the demo state
  mintbot-demo reset               put the machine back now
  mintbot-demo reset --if-due      ... only when the visitor is done (the timer)
  mintbot-demo settle              first snapshot if none exists, else restart the gateway
  mintbot-demo restart-gateway     restart Hermes (loads / unloads the plugin)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import ConfigError, load
from .reset import Machine, ResetError


def machine() -> Machine:
    state = Path(os.environ.get("AXP_STATE_DIR") or "/var/lib/axp/mintbot.ai/mintbot-demo")
    hermes = Path(os.environ.get("AXP_HERMES_HOME") or "/root/.hermes")
    return Machine(state, hermes, load(state))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mintbot-demo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    snap = sub.add_parser("snapshot")
    snap.add_argument("--if-missing", action="store_true")
    reset = sub.add_parser("reset")
    reset.add_argument("--if-due", action="store_true")
    sub.add_parser("settle")
    sub.add_parser("restart-gateway")
    args = parser.parse_args(argv)
    try:
        m = machine()
        if args.command == "status":
            out = m.status()
        elif args.command == "snapshot":
            out = None if args.if_missing and m.status()["snapshot"] else m.snapshot()
        elif args.command == "reset":
            out = m.reset_if_due() if args.if_due else m.reset()
        elif args.command == "settle":
            if m.status()["snapshot"]:
                subprocess.run(["systemctl", "restart", m.config["gateway_unit"]], check=True)
                out = {"restarted": m.config["gateway_unit"]}
            else:
                out = m.snapshot()
        else:
            subprocess.run(["systemctl", "restart", m.config["gateway_unit"]], check=True)
            out = {"restarted": m.config["gateway_unit"]}
    except (ConfigError, ResetError, OSError, subprocess.SubprocessError) as exc:
        print(f"mintbot-demo {args.command}: {exc}", file=sys.stderr)
        return 1
    if out is not None:
        print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
