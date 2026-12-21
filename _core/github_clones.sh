#!/usr/bin/env bash
# Clone counting (option 3) — no code in the shipped product, server-side only.
#
# GitHub records clone and visitor counts for the LAST 14 DAYS and only the repo
# ADMIN can read them. Two ways:
#
#   Web UI:  repo -> Insights -> Traffic  (shows clones, unique cloners, views)
#
#   API (needs the `gh` CLI authenticated as an admin of the repo):
set -euo pipefail
REPO="${1:-}"
if [[ -z "$REPO" ]]; then
  echo "usage: $0 <owner>/<repo>" >&2
  echo "example: $0 KynCyrrlDiadio/Levaintron-V4-Decision-Engine" >&2
  exit 2
fi
echo "== Clones (last 14 days) =="
gh api "repos/$REPO/traffic/clones" \
  --jq '"total=\(.count) unique=\(.uniques)", (.clones[] | "\(.timestamp)  count=\(.count) unique=\(.uniques)")'
echo
echo "== Popular clone referrers / paths =="
gh api "repos/$REPO/traffic/popular/paths" --jq '.[] | "\(.count)\t\(.uniques)\t\(.path)"' 2>/dev/null || true
# Note: GitHub does not expose WHO cloned (no identities/IPs). For attribution
# of a specific clone you need the in-repo beacon + watermark in this folder.
