#!/usr/bin/env python3
"""
Levaintron Bot-check Challenge Solver — on-demand human-in-the-loop UI.

HUB sits behind a bot challenge challenge that fires on automated
sessions. Run this whenever a pipeline run gets blocked. It opens a HEADFUL
Chrome on the SAME persistent profile the daemon uses, then:

  * On a machine WITH a display (your dev box): shows the real Chrome window.
  * On the headless Beelink: starts an Xvfb virtual display + an x11vnc bridge
    bound to Tailscale, and emails you the VNC address so you can connect from
    your phone/laptop.

You click "Verify you are human" once. The cf_clearance cookie lands in the
persistent profile and every later run that shares the profile reads as a
trusted returning human — no challenge.

Usage:
    python -m tests.solve_challenge                 # auto-detect environment
    python -m tests.solve_challenge --timeout 900   # wait up to 15 min for the click
    LEVAINTRON_CHROME_PROFILE=/path python -m tests.solve_challenge

The profile dir MUST match what the daemon uses. Set LEVAINTRON_CHROME_PROFILE in
/etc/levaintron/env so daemon + solver stay in sync. Only one Chrome may hold the
profile lock at a time — don't run this while the daemon's browser is open.
"""
import os
import sys
import time
import shutil
import argparse
import subprocess
from datetime import datetime
from pathlib import Path

# --- repo-root import shim so `python -m tests.solve_challenge` and direct runs both work
_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubTool
from selenium.webdriver.common.by import By

try:
    from Application_env.ai_orchestrator.pipeline_notifier import send_email
except Exception:
    def send_email(*a, **k):  # notification is best-effort
        return False

DEFAULT_PROFILE = os.path.expanduser("~/.config/levaintron/chrome_profile")
HUB_URL = "https://orderhub.example.ca/ordering-hub/routes?hash=SESSION_HASH_REDACTED_FOR_DEMO"
CF_MARKERS = ["just a moment", "cdn-cgi/challenge-platform", "__cf_chl",
              "botcheck", "checking your browser", "attention required"]


def log(msg):
    print(f"{datetime.now():%H:%M:%S} | {msg}", flush=True)


def tailscale_ip():
    """Best-effort Tailscale IPv4 so the VNC bridge is reachable over the mesh."""
    try:
        out = subprocess.check_output(["tailscale", "ip", "-4"], text=True, timeout=5)
        return out.strip().splitlines()[0].strip()
    except Exception:
        return None


def start_virtual_display():
    """Start an Xvfb virtual display on a display-less host. Returns the Display handle."""
    from pyvirtualdisplay import Display
    disp = Display(visible=False, size=(1920, 1080), backend="xvfb")
    disp.start()
    log(f"Xvfb virtual display started: DISPLAY={os.environ.get('DISPLAY')}")
    return disp


def start_vnc(display, port):
    """Start x11vnc against `display`, bound to Tailscale (or localhost as fallback).
    Returns (popen, human_readable_address)."""
    if not shutil.which("x11vnc"):
        log("!! x11vnc not installed. Install on the Beelink:  sudo dnf install -y x11vnc")
        return None, None
    tsip = tailscale_ip()
    listen = tsip or "localhost"
    cmd = ["x11vnc", "-display", display, "-rfbport", str(port),
           "-listen", listen, "-nopw", "-forever", "-shared",
           "-noxdamage", "-quiet", "-o", "/tmp/x11vnc_solve.log"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    if tsip:
        addr = f"{tsip}:{port}"
        log(f"x11vnc bridge up — VNC to {addr} (Tailscale-only). Click 'Verify you are human'.")
    else:
        addr = f"localhost:{port} (no Tailscale IP found — use:  ssh -L {port}:localhost:{port} <beelink>)"
        log(f"x11vnc bridge up on {addr}")
    return proc, addr


def page_state(driver):
    """Classify the current page: 'app' (challenge cleared), 'challenge', or 'unknown'."""
    try:
        if driver.find_elements(By.CSS_SELECTOR, "input[formcontrolname='customer']"):
            return "app"
        src = (driver.page_source or "").lower()
        title = (driver.title or "").lower()
        if any(m in src or m in title for m in CF_MARKERS):
            return "challenge"
    except Exception:
        pass
    return "unknown"


def cf_clearance_info(driver):
    """Return a human string about the cf_clearance cookie now in the profile."""
    try:
        for c in driver.get_cookies():
            if c.get("name") == "cf_clearance":
                exp = c.get("expiry")
                when = datetime.fromtimestamp(exp).isoformat() if exp else "session"
                return f"cf_clearance present (expires {when})"
    except Exception:
        pass
    return "cf_clearance NOT found (challenge may not be fully cleared)"


def main():
    ap = argparse.ArgumentParser(description="HUB Bot-check challenge solver (human-in-the-loop)")
    ap.add_argument("--profile", default=os.environ.get("LEVAINTRON_CHROME_PROFILE", DEFAULT_PROFILE),
                    help="Persistent Chrome profile dir (must match the daemon's)")
    ap.add_argument("--timeout", type=int, default=600, help="Max seconds to wait for the human click")
    ap.add_argument("--vnc-port", type=int, default=5900)
    ap.add_argument("--no-notify", action="store_true", help="Don't send the email notification")
    args = ap.parse_args()

    log(f"Profile: {args.profile}")
    have_display = bool(os.environ.get("DISPLAY"))
    virt = None
    vnc = None

    # Headless host -> bring up Xvfb + VNC so a human can actually click.
    if not have_display:
        log("No $DISPLAY (headless host) — starting Xvfb + VNC bridge...")
        try:
            virt = start_virtual_display()
        except Exception as e:
            log(f"FATAL: could not start Xvfb ({e}). Install:  sudo dnf install -y xorg-x11-server-Xvfb")
            return 2
        vnc, _ = start_vnc(os.environ["DISPLAY"], args.vnc_port)
    else:
        log(f"Using existing display {os.environ['DISPLAY']} — Chrome window will be visible here.")

    tool = OrderHubTool(headless=False, user_data_dir=args.profile)
    if not tool.setup_driver():
        log("FATAL: Chrome failed to start.")
        if vnc: vnc.terminate()
        if virt: virt.stop()
        return 2

    rc = 1
    notified = False
    try:
        log("Navigating to HUB...")
        tool.driver.get(HUB_URL)
        deadline = time.time() + args.timeout
        last_state = None
        while time.time() < deadline:
            state = page_state(tool.driver)
            if state != last_state:
                log(f"page state: {state}")
                last_state = state
            if state == "app":
                log("✓ Challenge cleared — HUB app loaded.")
                log(cf_clearance_info(tool.driver))
                rc = 0
                break
            if state == "challenge" and not notified and not args.no_notify:
                shot = "/tmp/solve_challenge.png"
                try:
                    tool.driver.save_screenshot(shot)
                except Exception:
                    pass
                tsip = tailscale_ip()
                where = (f"{tsip}:{args.vnc_port}" if (tsip and vnc)
                         else ("the visible Chrome window on the dev box" if have_display
                               else f"localhost:{args.vnc_port} via ssh tunnel"))
                body = (f"HUB is showing a Bot-check 'Verify you are human' challenge.\n\n"
                        f"To clear it, connect a VNC viewer to:\n"
                        f"    {where}\n\n"
                        f"Click the 'Verify you are human' checkbox. The pipeline profile\n"
                        f"({args.profile}) will keep the cf_clearance cookie for future runs.\n\n"
                        f"This solver waits up to {args.timeout//60} min. Screenshot: {shot}")
                ok = send_email("[Levaintron] HUB Bot-check challenge — action needed", body)
                log(f"notification email sent: {ok}")
                notified = True
            time.sleep(2)
        if rc != 0:
            log(f"✗ Timed out after {args.timeout}s without the challenge clearing.")
    finally:
        # close() persists the profile (and cf_clearance) to disk, then tears down.
        tool.close()
        if vnc:
            vnc.terminate()
            log("VNC bridge stopped.")
        if virt:
            virt.stop()
            log("Xvfb stopped.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
