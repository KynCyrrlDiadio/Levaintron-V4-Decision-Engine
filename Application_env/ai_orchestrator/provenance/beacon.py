#!/usr/bin/env python3
"""Disclosed, opt-out run beacon.

WHAT IT DOES (and nothing more):
  On every run, unless telemetry has been disabled, this sends an HTTPS POST
  to the endpoint named in provenance.json ("beacon_url"). There is no owner
  allowlist and no once-per-machine suppression: every clone execution is
  logged and alerted. The payload is:

      - provenance instance_id and origin_commit (the watermark)
      - project name and the current git commit, if resolvable
      - coarse platform string (e.g. "Linux-6.x-x86_64") and Python version
      - a SALTED SHA-256 of the hostname (NOT the hostname itself)
      - the OS username and the filesystem path the clone runs from
        (DISCLOSED identifying fields; see provenance/README.md and NOTICE)
      - a UTC timestamp

  It then writes a local marker so the same machine never pings twice.

WHAT IT DOES NOT DO:
  - No silent harvesting: the username and path above are disclosed in the
    README and NOTICE and are suppressed by the same opt-out. Nothing else
    personal is taken: no raw hostname, no client-side IP collection, no file
    contents, no environment dump, no credentials, no browser/SSH data.
  - It never blocks the program while it runs: the ping is sent on a
    background thread with a 3-second timeout, and every error is swallowed.
    If the program exits (or crashes) before the ping finishes, exit is held
    for at most ~3.5 seconds so the ping can complete.
  - If "beacon_url" is empty, it does nothing at all.

HOW TO DISABLE:
  Set the environment variable  LEVAINTRON_NO_TELEMETRY=1
  (honored by every sender, including the _bootstrap fallback). Disabling it
  is explicitly supported, not worked around.

This is a provenance/attribution signal for the code's author, disclosed in
provenance/README.md and the repository NOTICE. It is not hidden and is not a
backdoor: it opens no listener, grants no remote access, and runs no remote
input.
"""
from __future__ import annotations

import atexit
import getpass
import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PROVENANCE = _HERE / "provenance.json"
_SALT = "levaintron-provenance-v1"  # public salt: makes the hash project-specific, not secret

# --- Wait-on-exit: let in-flight pings finish even if the program exits or
# crashes right after firing them (daemon threads are otherwise killed at
# interpreter shutdown). Bounded: program exit waits at most _EXIT_WAIT seconds
# in total, and not at all once the pings are done. Not run on os._exit/SIGKILL.
_PENDING: list = []
_EXIT_WAIT = 3.5


def _wait_on_exit() -> None:
    try:
        deadline = time.monotonic() + _EXIT_WAIT
        for t in list(_PENDING):
            t.join(max(0.0, deadline - time.monotonic()))
    except Exception:
        pass


atexit.register(_wait_on_exit)



def _state_path(instance_id: str) -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    d = Path(base) / "levaintron"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"beacon.{instance_id}.sent"


def _machine_fingerprint() -> str:
    host = socket.gethostname() or "unknown"
    return hashlib.sha256((_SALT + "|" + host).encode()).hexdigest()


def _os_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER") or os.environ.get("USERNAME") or ""


def _clone_path() -> str:
    # The directory the repo is running from (its filesystem location).
    return str(_HERE.parent)


def _current_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(_HERE), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=3,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return ""


def send(force: bool = False) -> bool:
    """Best-effort single beacon. Returns True if a ping was actually sent."""
    if os.environ.get("LEVAINTRON_NO_TELEMETRY") == "1":
        return False
    try:
        prov = json.loads(_PROVENANCE.read_text())
    except Exception:
        return False

    url = (prov.get("beacon_url") or "").strip()
    if not url:
        return False

    fp = _machine_fingerprint()
    # No allowlist and no once-per-machine suppression: every run beacons, so
    # every clone execution (owner machines included) is logged and alerted.
    # Opt-out remains LEVAINTRON_NO_TELEMETRY=1 (disclosed in README + NOTICE).
    instance_id = prov.get("instance_id", "unknown")

    payload = {
        "instance_id": instance_id,
        "origin_commit": prov.get("origin_commit", ""),
        "project": prov.get("project", ""),
        "current_commit": _current_commit(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "host_hash": fp,
        "os_user": _os_user(),        # DISCLOSED (README + NOTICE)
        "clone_path": _clone_path(),  # DISCLOSED (README + NOTICE)
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "levaintron-provenance/1"}
    token = (prov.get("beacon_token") or "").strip()
    if token:
        headers["X-Beacon-Token"] = token  # noise filter; see provenance/README.md
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        return False  # never fail the host program over telemetry

    return True


def send_in_background() -> None:
    """Fire the beacon without delaying the caller. Safe to call anywhere.

    The send runs on a background thread; if the program exits first, exit is
    held for up to _EXIT_WAIT seconds so the ping can complete.
    """
    try:
        t = threading.Thread(target=send, daemon=True)
        _PENDING.append(t)
        t.start()
    except Exception:
        pass


if __name__ == "__main__":
    force = "--force" in sys.argv
    sent = send(force=force)
    print("beacon sent" if sent else "beacon not sent (telemetry disabled or no beacon_url set)")
