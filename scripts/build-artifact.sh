#!/usr/bin/env bash
set -euo pipefail
VERSION="${1:?usage: build-artifact.sh <version> [out-dir]}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-dev\.[0-9]{14})?$ ]] || { printf 'invalid version\n' >&2; exit 1; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${2:-${ROOT}/dist}"
FILES=(
  mintbot_demo/__init__.py mintbot_demo/__main__.py mintbot_demo/config.py mintbot_demo/guard.py
  mintbot_demo/watchdog.py mintbot_demo/lifecycle.py mintbot_demo/plugin_selection.py plugin/plugin.yaml plugin/__init__.py
  mintbot_demo/pages.py mintbot_demo/public_watch.py mintbot_demo/page_server.py
  mintbot_demo/join.css mintbot_demo/statistics.css mintbot_demo/chrome.json
  install.sh upgrade.sh enable.sh disable.sh uninstall.sh health.sh
  README.md LICENSE after-install.md
)
for file in "${FILES[@]}"; do test -f "$ROOT/$file" || { printf 'missing %s\n' "$file" >&2; exit 1; }; done
mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/mintbot-demo-$VERSION.tar.gz"
tar --sort=name --mtime='@0' --owner=0 --group=0 --numeric-owner --mode='u+rwX,go+rX,go-w' \
  -C "$ROOT" -cf - "${FILES[@]}" | gzip -n -9 > "$OUT"
sha256sum "$OUT"
