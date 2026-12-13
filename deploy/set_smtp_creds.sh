#!/usr/bin/env bash
# Update the notifier's Gmail SMTP credentials in an env file WITHOUT the
# password touching the terminal scrollback, chat, or shell history.
#
#   bash deploy/set_smtp_creds.sh [ENV_FILE] [--no-test]
#   ENV_FILE defaults to /etc/levaintron/env
#
# Gmail note: changing the Google ACCOUNT password revokes every App Password.
# Generate a new 16-char App Password at https://myaccount.google.com/apppasswords
# (2-Step Verification must be on) and paste THAT, not the account password.
#
# After updating on the Beelink, restart the units that load the file:
#   sudo systemctl restart levaintron-pipeline levaintron-biweekly
set -euo pipefail

ENV_FILE="${1:-/etc/levaintron/env}"
DO_TEST=1
[[ "${2:-}" == "--no-test" || "${1:-}" == "--no-test" ]] && DO_TEST=0
[[ "${1:-}" == "--no-test" ]] && ENV_FILE=/etc/levaintron/env

if [[ ! -f "$ENV_FILE" ]]; then
  echo "env file not found: $ENV_FILE" >&2; exit 1
fi
if [[ ! -w "$ENV_FILE" ]]; then
  echo "no write permission on $ENV_FILE — re-run with sudo" >&2; exit 1
fi

current() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true; }

cur_user="$(current SMTP_USER)"
cur_to="$(current NOTIFICATION_EMAIL)"
cur_from="$(current SMTP_FROM)"
cur_host="$(current SMTP_HOST)"; cur_host="${cur_host:-smtp.gmail.com}"
cur_port="$(current SMTP_PORT)"; cur_port="${cur_port:-587}"

read -r -p "SMTP_USER (Gmail address) [${cur_user:-none}]: " in_user
SMTP_USER="${in_user:-$cur_user}"
[[ -z "$SMTP_USER" ]] && { echo "SMTP_USER is required" >&2; exit 1; }

read -r -p "NOTIFICATION_EMAIL (recipient) [${cur_to:-$SMTP_USER}]: " in_to
NOTIFICATION_EMAIL="${in_to:-${cur_to:-$SMTP_USER}}"

read -r -p "SMTP_FROM [${cur_from:-$SMTP_USER}]: " in_from
SMTP_FROM="${in_from:-${cur_from:-$SMTP_USER}}"

read -r -s -p "SMTP_PASS (new Gmail App Password, input hidden): " SMTP_PASS; echo
read -r -s -p "SMTP_PASS again: " SMTP_PASS2; echo
[[ "$SMTP_PASS" == "$SMTP_PASS2" ]] || { echo "passwords do not match" >&2; exit 1; }
SMTP_PASS="${SMTP_PASS// /}"   # Gmail shows it as 4 groups; spaces are optional
[[ -z "$SMTP_PASS" ]] && { echo "empty password" >&2; exit 1; }
if [[ ${#SMTP_PASS} -ne 16 ]]; then
  echo "warning: Gmail App Passwords are 16 characters; you entered ${#SMTP_PASS}. Continuing." >&2
fi

ts="$(date +%Y%m%d-%H%M%S)"
# Backup beside the file if its directory is writable (it usually is not:
# /etc/levaintron is root-owned while the file itself belongs to the user),
# otherwise under ~/.levaintron-env-backups/.
env_dir="$(dirname "$ENV_FILE")"
if [[ -w "$env_dir" ]]; then
  BACKUP="$ENV_FILE.bak-$ts"
else
  mkdir -p "$HOME/.levaintron-env-backups"
  chmod 700 "$HOME/.levaintron-env-backups"
  BACKUP="$HOME/.levaintron-env-backups/$(basename "$ENV_FILE").bak-$ts"
fi
cp -p "$ENV_FILE" "$BACKUP"
chmod 600 "$BACKUP" 2>/dev/null || true
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
# Drop existing SMTP_* / NOTIFICATION_EMAIL lines, keep everything else verbatim.
grep -vE '^(SMTP_HOST|SMTP_PORT|SMTP_USER|SMTP_PASS|SMTP_FROM|NOTIFICATION_EMAIL)=' "$ENV_FILE" > "$tmp" || true
# Ensure trailing newline, then append the block.
[[ -s "$tmp" && -n "$(tail -c1 "$tmp")" ]] && echo >> "$tmp"
{
  echo ""
  echo "# Notifier SMTP (updated $ts via deploy/set_smtp_creds.sh)"
  echo "SMTP_HOST=$cur_host"
  echo "SMTP_PORT=$cur_port"
  echo "SMTP_USER=$SMTP_USER"
  echo "SMTP_PASS=$SMTP_PASS"
  echo "SMTP_FROM=$SMTP_FROM"
  echo "NOTIFICATION_EMAIL=$NOTIFICATION_EMAIL"
} >> "$tmp"
cat "$tmp" > "$ENV_FILE"          # cat-into keeps owner/mode of the original
chmod 600 "$ENV_FILE" 2>/dev/null || true
echo "updated $ENV_FILE (backup: $BACKUP)"

if [[ $DO_TEST -eq 1 ]]; then
  echo "sending test email to $NOTIFICATION_EMAIL ..."
  PY="python3"; [[ -x "levaintron/bin/python3" ]] && PY="levaintron/bin/python3"
  SMTP_HOST="$cur_host" SMTP_PORT="$cur_port" SMTP_USER="$SMTP_USER" SMTP_PASS="$SMTP_PASS" \
  SMTP_FROM="$SMTP_FROM" NOTIFICATION_EMAIL="$NOTIFICATION_EMAIL" \
  "$PY" - <<'PYEOF'
import sys, socket
sys.path.insert(0, '.')
from Application_env.ai_orchestrator.pipeline_notifier import send_email
ok = send_email("[Levaintron] SMTP credentials test",
                f"Test email from {socket.gethostname()} — notifier credentials updated OK.")
sys.exit(0 if ok else 2)
PYEOF
  rc=$?
  [[ $rc -eq 0 ]] && echo "TEST EMAIL SENT" || echo "TEST EMAIL FAILED (rc=$rc) — check App Password / 2-Step" >&2
  exit $rc
fi
