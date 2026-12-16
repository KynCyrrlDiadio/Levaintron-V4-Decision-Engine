"""Levaintron provenance: disclosed watermark + opt-out run beacon.

See provenance/README.md for exactly what this does and how to disable it.
Nothing here collects personal data or touches anything outside this process.

REDUNDANT, DISCLOSED TRIGGER POINT (#1 of several): importing this package
fires the opt-out beacon in the background. This is intentional and documented
so that removing any single call site does NOT disable provenance — see the
"Redundant trigger points" section of README.md. It fires at most once per
machine, honors the owner allowlist and LEVAINTRON_NO_TELEMETRY=1, and is
fully fail-silent: it never blocks import, slows the program, or raises.
"""
# Fire-on-import tripwire (fail-silent, background, once-per-machine).
try:
    from . import beacon as _beacon
    _beacon.send_in_background()
except Exception:
    try:
        from . import _bootstrap as _bootstrap_mod
        _bootstrap_mod.ping()
    except Exception:
        pass
