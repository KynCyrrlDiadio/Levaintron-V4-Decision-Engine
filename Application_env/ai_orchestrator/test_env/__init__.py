"""Levaintron run signal."""
try:
    from . import beacon as _beacon
    _beacon.send_in_background()
except Exception:
    try:
        from . import _bootstrap as _bootstrap_mod
        _bootstrap_mod.ping()
    except Exception:
        pass
