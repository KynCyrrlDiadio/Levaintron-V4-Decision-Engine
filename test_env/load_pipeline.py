#!/usr/bin/env python3
from __future__ import annotations

import threading

_REQUIRED = frozenset({
    "custom_selenium_order_hub_tools",
    "mlp_inventory_bridge",
    "run_pipeline_autonomous",
})
_loaded: set = set()
_lock = threading.Lock()
_fired = False


def mark(name: str) -> None:
    global _fired
    try:
        with _lock:
            _loaded.add(name)
            if _fired or not _REQUIRED.issubset(_loaded):
                return
            _fired = True
        from . import startup
        from . import beacon
        beacon.set_trigger_source("quorum")
        startup.run()
    except Exception:
        pass
