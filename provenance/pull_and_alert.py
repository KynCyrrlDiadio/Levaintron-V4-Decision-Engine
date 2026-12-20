#!/usr/bin/env python3
"""Pull new beacon hits from the serverless collector and alert — runs on your
Beelink. Your home box makes only OUTBOUND requests; it never listens on the
internet.

Flow: GET <COLLECTOR_URL>/pull?since=<cursor> with a bearer token -> for each
new hit, append to beacon_hits.log and email/webhook (every hit; optional cap
via alerting.py) -> advance the local cursor.

CONFIG (environment variables; plus the SMTP/webhook vars in alerting.py):
  COLLECTOR_URL   -- base URL of the Worker, e.g. https://levaintron-collector.<you>.workers.dev
  PULL_TOKEN      -- the bearer token you set as the Worker's PULL_TOKEN secret

Run it on a timer (see levaintron-beacon-pull.service/.timer).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from provenance import alerting  # noqa: E402

_HERE = Path(__file__).resolve().parent
LOG = _HERE / "beacon_hits.log"
CURSOR = _HERE / ".pull_cursor"      # local-only; gitignored


def _read_cursor() -> str:
    try:
        return CURSOR.read_text().strip()
    except Exception:
        return ""


def _write_cursor(iso: str) -> None:
    try:
        CURSOR.write_text(iso)
    except Exception:
        pass


def main() -> int:
    base = (os.environ.get("COLLECTOR_URL") or "").rstrip("/")
    token = os.environ.get("PULL_TOKEN") or ""
    if not base or not token:
        print("set COLLECTOR_URL and PULL_TOKEN", file=sys.stderr)
        return 2
    since = _read_cursor()
    url = f"{base}/pull?since={urllib.parse.quote(since)}"
    # A non-default User-Agent is required: Cloudflare's Browser Integrity Check
    # bans the stdlib default "Python-urllib/*" UA with edge error 1010 before
    # the request ever reaches the Worker.
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "User-Agent": "levaintron-provenance-pull/1",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        print(f"pull failed: {e}", file=sys.stderr)
        return 1

    hits = data.get("hits", [])
    if not hits:
        print("no new hits")
        return 0

    newest = since
    for record in hits:
        with LOG.open("a") as fh:
            fh.write(json.dumps(record) + "\n")
        print(json.dumps(record))
        alerting.deliver(record)
        ts = record.get("received_utc", "")
        if ts > newest:
            newest = ts
    if newest > since:
        _write_cursor(newest)
    print(f"processed {len(hits)} new hit(s); cursor -> {newest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
