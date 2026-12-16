#!/usr/bin/env bash
# One-shot deploy of the Levaintron provenance collector to Cloudflare Workers.
#
# You only have to do the interactive login once; this script does the rest
# (KV namespace, PULL_TOKEN secret, deploy) non-interactively and prints the
# collector URL to paste back.
#
#   cd provenance/serverless
#   ./node_modules/.bin/wrangler login      # interactive, opens a browser; once
#   ./deploy.sh
#
# Re-running is safe: the KV id is only injected while it is still the
# placeholder, and the secret/deploy steps are idempotent.
set -euo pipefail
cd "$(dirname "$0")"

WRANGLER="./node_modules/.bin/wrangler"
[ -x "$WRANGLER" ] || { echo "wrangler not installed here; run: npm install" >&2; exit 1; }

# 1. Confirm you are logged in (this is the one manual step).
if ! "$WRANGLER" whoami >/dev/null 2>&1; then
  echo "Not logged in. Run:  $WRANGLER login" >&2
  exit 1
fi
echo "Logged in as:"; "$WRANGLER" whoami 2>/dev/null | grep -iE 'account|email' || true
echo

# 2. Create the KV namespace and inject its id into wrangler.toml (only if still a placeholder).
if grep -q 'PASTE_KV_NAMESPACE_ID_HERE' wrangler.toml; then
  echo "Creating KV namespace HITS..."
  OUT="$("$WRANGLER" kv namespace create HITS 2>&1)" || { echo "$OUT" >&2; exit 1; }
  echo "$OUT"
  KVID="$(printf '%s\n' "$OUT" | grep -oE 'id = "[a-f0-9]{32}"' | head -1 | grep -oE '[a-f0-9]{32}')"
  if [ -z "$KVID" ]; then
    echo "Could not auto-detect the KV id from wrangler output." >&2
    echo "Paste it into wrangler.toml (id = \"...\") by hand, then re-run." >&2
    exit 1
  fi
  sed -i "s/PASTE_KV_NAMESPACE_ID_HERE/$KVID/" wrangler.toml
  echo "Injected KV id $KVID into wrangler.toml"
else
  echo "KV id already set in wrangler.toml; skipping create."
fi
echo

# 3. Upload the PULL_TOKEN secret non-interactively from the staged token file.
if [ -f .pull_token ]; then
  echo "Uploading PULL_TOKEN secret..."
  tr -d '\n' < .pull_token | "$WRANGLER" secret put PULL_TOKEN
else
  echo "No .pull_token file; run:  $WRANGLER secret put PULL_TOKEN   (paste the token yourself)"
fi
echo

# 4. Deploy and surface the URL.
echo "Deploying..."
DEPLOY_OUT="$("$WRANGLER" deploy 2>&1)"
echo "$DEPLOY_OUT"
URL="$(printf '%s\n' "$DEPLOY_OUT" | grep -oE 'https://[a-zA-Z0-9.-]+\.workers\.dev' | head -1)"
echo
if [ -n "$URL" ]; then
  echo "============================================================"
  echo " Collector live at: $URL"
  echo " Health check:      curl $URL"
  echo " Paste this URL back to Claude to set beacon_url + the puller."
  echo "============================================================"
else
  echo "Deploy finished but no workers.dev URL was parsed — check the output above."
fi
