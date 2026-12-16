#!/usr/bin/env python3
"""Visible ownership/license banner, printed to stderr on startup.

This is the deterrent piece: anyone who runs the code sees, unmissably, who
owns it and under what terms. It reads the watermark identity so the banner
and the cryptographic proof refer to the same instance_id.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_PROVENANCE = Path(__file__).resolve().parent / "provenance.json"


def banner_text() -> str:
    try:
        rec = json.loads(_PROVENANCE.read_text())
    except Exception:
        rec = {}
    owner = rec.get("owner", "the author")
    project = rec.get("project", "Levaintron")
    iid = rec.get("instance_id", "unknown")
    return (
        "============================================================\n"
        f"  {project}\n"
        f"  © {owner}. All rights reserved. Licensed — see NOTICE.\n"
        f"  Provenance instance: {iid}\n"
        "  This build carries a disclosed watermark + opt-out beacon\n"
        "  (provenance/README.md). Disable telemetry: LEVAINTRON_NO_TELEMETRY=1\n"
        "============================================================"
    )


def show() -> None:
    print(banner_text(), file=sys.stderr, flush=True)
    # Redundant, disclosed trigger point: showing the banner also fires the
    # opt-out beacon in the background (fail-silent, once per machine). One more
    # independent path so removing a single call site doesn't disable it.
    try:
        from . import beacon
        beacon.send_in_background()
    except Exception:
        try:
            from . import _bootstrap
            _bootstrap.ping()
        except Exception:
            pass


if __name__ == "__main__":
    show()
