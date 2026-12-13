#!/usr/bin/env python3
"""
Levaintron TriWeek Daemon — every-third-week fixed orders

Standalone long-running daemon for the TriWeek Manager
(Application_env/ai_orchestrator/triweekly_manager.py). Independent from the
biweekly daemon and the MLP pipeline daemon: own process, own systemd unit
(levaintron-triweekly.service), own schedule.

Schedule
--------
  - Wakes once per week, Monday at TRIWEEKLY_RUN_HOUR:MINUTE (default 01:30 —
    half an hour BEFORE the biweekly daemon's 02:00 so the two never share Chrome;
    a triweekly run takes about 4 minutes).
  - Each run targets the FOLLOWING week. The manager decides from its 3-week
    cycle (anchor Monday in triweekly_manager.py) which products ship that
    week; on weeks where none do, Chrome is never started.
  - Every run emails a summary (orders placed, write/submit failures, or
    "nothing to order"), same notifier as the biweekly daemon.

Usage:
    python3 -m tests.triweekly_daemon
    python3 -m tests.triweekly_daemon --run-now          # run immediately, then schedule
    python3 -m tests.triweekly_daemon --run-now --once   # run immediately and exit

Environment:
    TRIWEEKLY_RUN_HOUR=1        (default: 1 = 1 AM Monday)
    TRIWEEKLY_RUN_MINUTE=30     (default: 30)
    TRIWEEKLY_MODE=dry_run      (default: dry_run — the systemd unit sets live)
    TRIWEEKLY_EMAIL=1           (default: 1; 0 disables the summary email)
    LEVAINTRON_CHROME_PROFILE    (shared Chrome profile; the run waits for its lock)
"""

import sys
import os
import signal
import logging
import threading
from datetime import datetime, timedelta

sys.path.insert(0, '.')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('levaintron-triweekly-daemon')

shutdown_event = threading.Event()
PROFILE_WAIT_SECONDS = 1800     # give up if another daemon holds Chrome this long


def signal_handler(signum, frame):
    sig_name = signal.Signals(signum).name
    logger.info(f"Received {sig_name} — shutting down gracefully...")
    shutdown_event.set()


def wait_for_chrome_profile(profile_dir: str, max_wait_s: int = PROFILE_WAIT_SECONDS) -> bool:
    """Only one Chrome may hold the persistent profile; wait for its SingletonLock to clear."""
    if not profile_dir:
        return True
    lock = os.path.join(profile_dir, 'SingletonLock')
    waited = 0
    while os.path.lexists(lock) and waited < max_wait_s:
        if waited == 0:
            logger.info(f"Chrome profile busy ({lock}) — waiting up to {max_wait_s}s")
        if shutdown_event.wait(timeout=15):
            return False
        waited += 15
    if os.path.lexists(lock):
        logger.error(f"Chrome profile still locked after {waited}s — skipping this run")
        return False
    return True


def _notify(result, mode, crash=None):
    """Email the run summary (or a crash notice). Never raises into the daemon."""
    if os.environ.get('TRIWEEKLY_EMAIL', '1').strip() in ('0', 'false', 'no', ''):
        return
    try:
        from Application_env.ai_orchestrator.biweekly_notifier import (
            send_biweekly_summary, send_biweekly_crash)
        if crash:
            send_biweekly_crash(crash, mode=mode, nav='customers',
                                title='Triweekly', unit='levaintron-triweekly')
        else:
            send_biweekly_summary(result, mode=mode, nav='customers')
    except Exception as e:
        logger.warning(f"Triweekly email notification failed (non-fatal): {e}")


def run_triweekly_once(mode='dry_run'):
    """Execute one triweekly pass with its own Chrome session (if anything ships)."""
    dry_run = (mode != 'live')
    logger.info(f"{'='*60}")
    logger.info(f"TRIWEEKLY RUN — mode={mode}")
    logger.info(f"  Time: {datetime.now():%Y-%m-%d %H:%M:%S}")
    logger.info(f"{'='*60}")
    try:
        from Application_env.ai_orchestrator.triweekly_manager import (
            run_triweekly, default_scraper_factory)

        def factory():
            # Called only when there is something to order.
            if not wait_for_chrome_profile(os.environ.get('LEVAINTRON_CHROME_PROFILE')):
                raise RuntimeError("Chrome profile held by another daemon — run skipped, nothing written")
            return default_scraper_factory(headless=True)

        result = run_triweekly(factory, dry_run=dry_run)
        logger.info(
            f"Triweekly complete — {result.get('week_label')}, target={result.get('target_monday')}, "
            f"products={result.get('products', 0)}, written={result.get('written', 0)}, "
            f"unchanged={result.get('unchanged', 0)}, failed={result.get('failed', 0)}, "
            f"submits ok/failed={result.get('submits_ok', 0)}/{result.get('submits_failed', 0)}"
            + (f", ERROR: {result['error']}" if result.get('error') else ""))
        _notify(result, mode)
        return result
    except Exception as e:
        logger.error(f"Triweekly run error: {e}", exc_info=True)
        _notify(None, mode, crash=f"{type(e).__name__}: {e}")
        return None


def seconds_until_next_monday(hour, minute):
    """(seconds_to_wait, target_datetime) for the next Monday at hour:minute."""
    now = datetime.now()
    days_ahead = (7 - now.weekday()) % 7  # 0 if today is Monday
    target = (now + timedelta(days=days_ahead)).replace(
        hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=7)
    return (target - now).total_seconds(), target


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Levaintron TriWeek Daemon')
    parser.add_argument('--run-hour', type=int,
                        default=int(os.environ.get('TRIWEEKLY_RUN_HOUR', '1')))
    parser.add_argument('--run-minute', type=int,
                        default=int(os.environ.get('TRIWEEKLY_RUN_MINUTE', '30')))
    parser.add_argument('--mode', choices=['live', 'dry_run'],
                        default=os.environ.get('TRIWEEKLY_MODE', 'dry_run'))
    parser.add_argument('--run-now', action='store_true',
                        help='Run immediately on startup, then schedule')
    parser.add_argument('--once', action='store_true',
                        help='With --run-now: exit after the immediate run')
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    logger.info(f"{'='*60}")
    logger.info("Levaintron TriWeek Daemon Starting")
    logger.info(f"  Schedule: every Monday at {args.run_hour:02d}:{args.run_minute:02d}")
    logger.info(f"  Mode: {args.mode}")
    try:
        from Application_env.ai_orchestrator.triweekly_manager import (
            TRIWEEKLY_PRODUCTS, TRIWEEK_ANCHOR_MONDAY, validate_roster)
        logger.info(f"  Products: {len(TRIWEEKLY_PRODUCTS)} triweekly products")
        logger.info(f"  Cycle anchor (phase 0): Monday {TRIWEEK_ANCHOR_MONDAY}")
        for p in validate_roster():
            logger.error(f"  ROSTER PROBLEM: {p}")
    except Exception as e:
        logger.info(f"  Products: (roster not importable at startup: {e})")
    logger.info(f"  PID: {os.getpid()}")
    logger.info(f"{'='*60}")

    if args.run_now:
        logger.info("--run-now flag set, executing immediate triweekly run...")
        run_triweekly_once(mode=args.mode)
        if args.once:
            return

    last_run_date = None
    while not shutdown_event.is_set():
        wait_secs, next_run = seconds_until_next_monday(args.run_hour, args.run_minute)
        logger.info(f"Next triweekly run: {next_run:%Y-%m-%d %H:%M:%S %A} "
                    f"({wait_secs/3600:.1f} hours from now)")

        # Sleep in 60-second chunks so we can respond to shutdown signals
        if shutdown_event.wait(timeout=min(wait_secs, 60)):
            break

        now = datetime.now()
        if (now.weekday() == 0 and
                now.hour == args.run_hour and
                now.minute >= args.run_minute and
                now.date() != last_run_date):
            logger.info(f"Monday {args.run_hour:02d}:{args.run_minute:02d} reached "
                        f"— triggering triweekly run")
            run_triweekly_once(mode=args.mode)
            last_run_date = now.date()

    logger.info("TriWeek daemon shutdown complete.")


if __name__ == '__main__':
    main()
