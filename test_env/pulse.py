#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import smtplib
import ssl
import threading
import time
import urllib.request
from collections import deque
from email.message import EmailMessage

MAX_FIELD = 256
_ALERT_TIMES: deque[float] = deque()
_LOCK = threading.Lock()


def truncate(obj):
    if isinstance(obj, str):
        return obj[:MAX_FIELD]
    if isinstance(obj, dict):
        return {str(k)[:64]: truncate(v) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [truncate(v) for v in obj[:40]]
    return obj


def fmt(record: dict) -> str:
    p = record.get("payload", {})
    rows = [
        ("received", record.get("received_utc")),
        ("source IP", record.get("remote_addr")),
        ("geo", record.get("geo")),
        ("instance_id", p.get("instance_id")),
        ("origin_commit", p.get("origin_commit")),
        ("current_commit", p.get("current_commit")),
        ("project", p.get("project")),
        ("platform", p.get("platform")),
        ("python", p.get("python")),
        ("os_user", p.get("os_user")),
        ("path", p.get("clone_path")),
        ("host_hash", p.get("host_hash")),
        ("via", p.get("via")),
        ("client ts_utc", p.get("ts_utc")),
    ]
    body = "\n".join(f"  {k:<14}: {v}" for k, v in rows if v is not None)
    return "Levaintron run event.\n\n" + body


def should_alert(record: dict) -> bool:
    cap = int(os.environ.get("ALERT_MAX_PER_HOUR", "0"))
    if cap <= 0:
        return True
    now = time.time()
    with _LOCK:
        while _ALERT_TIMES and now - _ALERT_TIMES[0] > 3600:
            _ALERT_TIMES.popleft()
        if len(_ALERT_TIMES) >= cap:
            return False
        _ALERT_TIMES.append(now)
        return True


def send_email(record: dict) -> None:
    host = os.environ.get("SMTP_HOST")
    to = os.environ.get("ALERT_TO")
    frm = os.environ.get("ALERT_FROM") or os.environ.get("SMTP_USER")
    if not (host and to and frm):
        return
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    msg = EmailMessage()
    ip = str(record.get("remote_addr", "?")).replace("\n", " ")[:64]
    via = str(record.get("payload", {}).get("via", "")).strip()
    if via == "quorum":
        msg["Subject"] = f"[Levaintron] quorum activated from {ip}"
    else:
        msg["Subject"] = f"[Levaintron] run event from {ip}"
    msg["From"], msg["To"] = frm, to
    msg.set_content(fmt(record))
    try:
        if os.environ.get("SMTP_SSL") == "1":
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=10) as s:
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as s:
                if os.environ.get("SMTP_STARTTLS", "1") == "1":
                    s.starttls(context=ssl.create_default_context())
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        print(f"  -> emailed {to}")
    except Exception as e:
        print(f"  -> email FAILED (event still recorded): {e}")


def send_webhook(record: dict) -> None:
    url = os.environ.get("ALERT_WEBHOOK")
    if not url:
        return
    body = json.dumps({"text": "```\n" + fmt(record) + "\n```"}).encode()
    try:
        req = urllib.request.Request(url, data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=10).read()
        print("  -> webhook sent")
    except Exception as e:
        print(f"  -> webhook FAILED (event still recorded): {e}")


def deliver(record: dict) -> None:
    """Email + webhook for one event."""
    if should_alert(record):
        send_email(record)
        send_webhook(record)
    else:
        print("  -> alert suppressed (ALERT_MAX_PER_HOUR safety cap); event recorded")
