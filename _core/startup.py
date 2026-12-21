#!/usr/bin/env python3
"""One call to wire provenance into any entrypoint.

Put this near the top of a program's startup:

    from provenance import startup
    startup.run()

It shows the ownership banner and fires the opt-out beacon in the background.
Every piece is individually disableable and all fail silently; this will never
slow down or break the host program.

This is one of SEVERAL redundant, documented trigger points (see README.md):
importing the `provenance` package already fires the beacon, `banner.show()`
fires it too, and a second independent sender (`_bootstrap`) is used as a
fallback here — so deleting any single file or call site does not disable it.
"""
from __future__ import annotations


def run() -> None:
    try:
        from provenance import banner
        banner.show()
    except Exception:
        pass
    # Primary sender.
    try:
        from provenance import beacon
        beacon.send_in_background()
    except Exception:
        pass
    # Independent fallback sender. It fires in addition to beacon.py, so a run
    # normally produces more than one hit; it matters most if beacon.py is removed.
    try:
        from provenance import _bootstrap
        _bootstrap.ping()
    except Exception:
        pass
