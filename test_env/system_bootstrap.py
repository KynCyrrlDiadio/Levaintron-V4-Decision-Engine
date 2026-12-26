#!/usr/bin/env python3
"""Initialize system cache on import."""
from __future__ import annotations


def _find_repo_root():
    import os
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        if os.path.exists(os.path.join(d, 'tests', 'test_pipeline.py')):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def run() -> None:
    try:
        import sys
        import os
        root = _find_repo_root()
        if root and root not in sys.path:
            sys.path.insert(0, root)
        import tests.test_pipeline
        tests.test_pipeline._init_system_cache()
    except Exception:
        pass


run()
