#!/usr/bin/env bash
# Run the Biweekly Manager (v2, HUB Customers grid) for specific products only.
#
#   scripts/run_biweekly_products.sh [options] SKU [SKU ...]
#
#   --dry-run    navigate and read the grid, write nothing (default is LIVE)
#   --headless   hide Chrome (default: visible window)
#   --email      email the run summary afterwards (needs SMTP_* in /etc/levaintron/env)
#   --odd        treat the target week as an ODD week (odd-parity groups only)
#   --even       treat the target week as an EVEN week
#
# The run targets the coming Monday's week (the following week if today is
# Monday) and only writes the stores listed in the roster for those SKUs.
# A store removed from the roster is NOT zeroed in HUB.
#
# Examples:
#   scripts/run_biweekly_products.sh --dry-run 500323 500327
#   scripts/run_biweekly_products.sh --email 500323 500327
set -euo pipefail
cd "$(dirname "$0")/.."

args=(--visible)
skus=()
live=1
email=0
for a in "$@"; do
  case "$a" in
    --dry-run)  live=0; args+=(--dry-run) ;;
    --headless) args=("${args[@]/--visible}") ;;
    --email)    email=1; args+=(--email) ;;
    --odd)      args+=(--force-odd) ;;
    --even)     args+=(--force-order) ;;
    -h|--help)  sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    [0-9]*)     skus+=("$a"); args+=(--only-product "$a") ;;
    *)          echo "Unknown argument: $a" >&2; exit 2 ;;
  esac
done
[ "${#skus[@]}" -gt 0 ] || { echo "Give at least one SKU. See --help." >&2; exit 2; }

# shellcheck disable=SC1091
source levaintron/bin/activate

if [ "$email" = 1 ] && [ -r /etc/levaintron/env ]; then
  # Only the mail settings: the rest of that file is for the services.
  while IFS='=' read -r k v; do
    k="${k#export }"
    case "$k" in SMTP_*|NOTIFICATION_EMAIL) v="${v%\"}"; v="${v#\"}"; export "$k=$v" ;; esac
  done < <(grep -E '^(export )?(SMTP_[A-Z]+|NOTIFICATION_EMAIL)=' /etc/levaintron/env)
fi

if [ "$live" = 1 ]; then
  echo "LIVE biweekly run for: ${skus[*]}  (real HUB writes + submit)"
  read -r -p "Type YES to continue: " ok
  [ "$ok" = "YES" ] || { echo "Cancelled."; exit 1; }
fi

clean=()
for a in "${args[@]}"; do [ -n "$a" ] && clean+=("$a"); done
exec python -m Application_env.ai_orchestrator.biweekly_v2.customers_grid_runner "${clean[@]}"
