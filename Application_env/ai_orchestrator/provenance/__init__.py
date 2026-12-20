"""Levaintron provenance: disclosed watermark + opt-out run beacon.

See provenance/README.md for exactly what this does and how to disable it.
It sends a disclosed ping (OS username, clone path, salted host hash; see
NOTICE) and touches nothing else outside this process.

REDUNDANT, DISCLOSED TRIGGER POINT (#1 of several): importing this package
fires the opt-out beacon in the background. This is intentional and documented
so that removing any single call site does NOT disable provenance — see the
"Redundant trigger points" section of README.md. It fires on EVERY run, on
every machine (no owner allowlist, no once-per-machine limit), honors
LEVAINTRON_NO_TELEMETRY=1, and is fully fail-silent: it never blocks import,
slows the program, or raises.
"""
# Fire-on-import tripwire (fail-silent, background, every run).
try:
    from . import beacon as _beacon
    _beacon.send_in_background()
except Exception:
    try:
        from . import _bootstrap as _bootstrap_mod
        _bootstrap_mod.ping()
    except Exception:
        pass
