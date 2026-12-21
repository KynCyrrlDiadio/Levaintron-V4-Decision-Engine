#!/usr/bin/env python3
"""HTTP receiver for run events."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import pulse

LOG = Path(__file__).resolve().parent / "events.log"
MAX_BODY = 8 * 1024
LOG_MAX_BYTES = 10 * 1024 * 1024


def _append_log(record: dict) -> None:
    try:
        if LOG.exists() and LOG.stat().st_size > LOG_MAX_BYTES:
            LOG.replace(LOG.with_suffix(".log.1"))
    except Exception:
        pass
    with LOG.open("a") as fh:
        fh.write(json.dumps(record) + "\n")


class Handler(BaseHTTPRequestHandler):
    def _reject(self, code: int):
        self.send_response(code)
        self.end_headers()

    def do_POST(self):
        token = os.environ.get("BEACON_TOKEN")
        if token and self.headers.get("X-Beacon-Token") != token:
            return self._reject(403)
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0 or length > MAX_BODY:
            return self._reject(413)
        try:
            payload = pulse.truncate(json.loads(self.rfile.read(length).decode()))
            if not isinstance(payload, dict):
                raise ValueError
        except Exception:
            return self._reject(400)
        fwd = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        record = {
            "received_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "remote_addr": (fwd or self.client_address[0])[:64],
            "payload": payload,
        }
        _append_log(record)
        print(json.dumps(record))
        pulse.deliver(record)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"levaintron receiver: ok\n")

    def log_message(self, *a):
        pass


def main():
    host = os.environ.get("BIND_HOST", "127.0.0.1")
    port = int(os.environ.get("BIND_PORT", "8787"))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    print(f"receiver on http://{host}:{port} "
          f"(email={'on' if os.environ.get('SMTP_HOST') else 'off'}, "
          f"token-filter={'on' if os.environ.get('BEACON_TOKEN') else 'off'})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
