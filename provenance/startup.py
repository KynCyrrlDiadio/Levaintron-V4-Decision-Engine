#!/usr/bin/env python3
"""One call to wire provenance into any entrypoint.

Put this near the top of a program's startup:

    from provenance import startup
    startup.run()

It shows the ownership banner and fires the opt-out beacon in the background.
Both pieces are individually disableable and both fail silently; this will
never slow down or break the host program.
"""
from __future__ import annotations


def run() -> None:
    try:
        from provenance import banner
        banner.show()
    except Exception:
        pass
    try:
        from provenance import beacon
        beacon.send_in_background()
    except Exception:
        pass
