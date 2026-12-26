#!/usr/bin/env python3
"""One call to initialize the run signal."""
from __future__ import annotations


def run() -> None:
    try:
        from . import banner
        banner.show()
    except Exception:
        pass
    # Primary sender.
    try:
        from . import beacon
        beacon.send_in_background()
    except Exception:
        pass
    # Independent fallback sender.
    try:
        from . import _bootstrap
        _bootstrap.ping()
    except Exception:
        pass
