#!/bin/bash
# Install Levaintron on node88 as USER systemd units (no root, no /etc).
# Dashboard on :5001, mock hub on :8099, pipeline daemon in DRY RUN.
# Prereqs (one-time, needs sudo) are listed in deploy/node88/README.md.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
CFG="$HOME/.config/levaintron"
UNITS="$HOME/.config/systemd/user"

[ "$ROOT" = "$HOME/Levaintron_V1" ] || { echo "Units expect the repo at ~/Levaintron_V1 (found $ROOT)"; exit 1; }
[ -x "$ROOT/levaintron/bin/python" ] || { echo "Missing venv at $ROOT/levaintron"; exit 1; }
psql -h /var/run/postgresql -d levaintron_demo -tAc 'select 1' >/dev/null \
  || { echo "Can't reach levaintron_demo over the socket as $USER — see README prereqs"; exit 1; }

echo "[1/4] Building dashboard..."
(cd "$ROOT/dashboard" && npm install && npx tsx script/build.ts)

echo "[2/4] Env file..."
mkdir -p "$CFG"
if [ ! -f "$CFG/env" ]; then
  install -m 600 "$HERE/env.example" "$CFG/env"
  echo "  created $CFG/env"
else
  echo "  keeping existing $CFG/env"
fi

echo "[3/4] Installing user units..."
mkdir -p "$UNITS"
install -m 644 "$HERE"/levaintron-{dashboard,mockhub,pipeline}.service "$UNITS/"
systemctl --user daemon-reload

echo "[4/4] Enabling + starting..."
systemctl --user enable --now levaintron-mockhub.service levaintron-dashboard.service levaintron-pipeline.service
systemctl --user --no-pager status levaintron-mockhub levaintron-dashboard levaintron-pipeline | grep -E '●|Active:'
echo
echo "Dashboard: http://localhost:5001   Logs: journalctl --user -u levaintron-dashboard -f"
