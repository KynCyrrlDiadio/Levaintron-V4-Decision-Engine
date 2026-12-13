#!/usr/bin/env python3
"""
Levaintron Biweekly Daemon — Mock up Products

Standalone long-running daemon that manages bi-weekly ordering for
slow-moving Mock up products (500301, 500302, 500303).

Schedule
--------
  - Runs once per week on Monday at a configurable time (default: 07:00 AM)
  - On EVEN ISO weeks: this is ORDER week — places ADJ orders for the
    following Monday (which falls in the ODD ISO week)
  - On ODD ISO weeks: SKIP — only token maintenance
  - Token maintenance (expiry, inventory logging) runs every Monday
    regardless of order/skip week

This daemon is independent from the main MLP pipeline daemon.
It opens its own Chrome session, writes to HUB, and closes.

Usage:
    python3 -m tests.biweekly_daemon
    python3 -m tests.biweekly_daemon --run-hour 7 --run-minute 0
    python3 -m tests.biweekly_daemon --run-now  # immediate run then schedule

Environment:
    BIWEEKLY_RUN_HOUR=2               (default: 2 = 2 AM)
    BIWEEKLY_RUN_MINUTE=0             (default: 0)
    BIWEEKLY_MODE=live                (default: live)
    BIWEEKLY_NAV=products|customers   (default: products = v1 store-major on the
                                       Products view; customers = v2 product-major
                                       on the Customers grid, biweekly_v2 package)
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
logger = logging.getLogger('levaintron-biweekly-daemon')

shutdown_event = threading.Event()


def signal_handler(signum, frame):
    sig_name = signal.Signals(signum).name
    logger.info(f"Received {sig_name} — shutting down gracefully...")
    shutdown_event.set()


signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)


def _run_v2_customers_grid(dry_run: bool) -> dict:
    """v2: product-major on the Customers grid. The runner does its own
    navigation (setup_driver + hub + Customers tab) and closes nothing."""
    from Application_env.ai_orchestrator.biweekly_v2.customers_grid_runner import (
        BiweeklyCustomersScraper, run_biweekly_customers_grid, ROUTE)
    scraper = BiweeklyCustomersScraper(headless=True, route=ROUTE)
    try:
        return run_biweekly_customers_grid(scraper, dry_run=dry_run)
    finally:
        logger.info("Closing Chrome...")
        try:
            scraper.close()
        except Exception:
            pass


def _run_v1_products_view(dry_run: bool) -> dict:
    """v1: store-major on the Products view (biweekly_manager)."""
    from Application_env.ai_orchestrator.biweekly_manager import run_biweekly_pipeline
    from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper
    scraper = OrderHubScraper(headless=True)
    try:
        if not scraper.setup_driver():
            logger.error("Chrome driver failed to start")
            return {}
        if not scraper.navigate_to_ordering_hub():
            logger.error("Could not reach HUB ordering hub")
            return {}
        return run_biweekly_pipeline(scraper, dry_run=dry_run)
    finally:
        logger.info("Closing Chrome...")
        try:
            scraper.close()
        except Exception:
            pass


def _notify(result, mode, nav, crash=None):
    """Email the run summary (or a crash notice). Best-effort: a mail failure
    must never break the daemon. Same SMTP env as the main pipeline notifier."""
    try:
        from Application_env.ai_orchestrator.biweekly_notifier import (
            send_biweekly_summary, send_biweekly_crash)
        if crash:
            send_biweekly_crash(crash, mode=mode, nav=nav)
        else:
            send_biweekly_summary(result, mode=mode, nav=nav)
    except Exception as e:
        logger.warning(f"Biweekly email notification failed (non-fatal): {e}")


def run_biweekly(mode='live', nav=None):
    """
    Execute the biweekly pipeline with its own Chrome session.
    nav='customers' → v2 (biweekly_v2, product-major Customers grid)
    nav='products'  → v1 (biweekly_manager, store-major Products view)
    """
    nav = (nav or os.environ.get('BIWEEKLY_NAV', 'products')).strip().lower()
    try:
        dry_run = (mode == 'dry_run')

        logger.info(f"{'='*60}")
        logger.info(f"BIWEEKLY PIPELINE RUN — mode={mode}  nav={nav}")
        logger.info(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"{'='*60}")

        try:
            if nav == 'customers':
                result = _run_v2_customers_grid(dry_run)
            else:
                result = _run_v1_products_view(dry_run)

            if not result:
                _notify(None, mode, nav, crash="run returned no result "
                        "(Chrome driver or HUB ordering hub unavailable)")
                return
            _notify(result, mode, nav)
            if result.get('order_week') or result.get('written') or result.get('unchanged'):
                logger.info(
                    f"Biweekly complete — written={result.get('written', 0)}, "
                    f"unchanged={result.get('unchanged', 0)}, "
                    f"failed={result.get('failed', 0)}, "
                    f"submits ok/failed={result.get('submits_ok', 0)}/{result.get('submits_failed', 0)}, "
                    f"target={result.get('target_monday')}, "
                    f"week={result.get('iso_week')} ({'EVEN' if result.get('order_week') else 'ODD'})"
                )
            else:
                logger.info(
                    f"Biweekly — SKIP WEEK "
                    f"(ISO week {result.get('iso_week')} is odd — maintenance only)"
                )

        except Exception as e:
            logger.error(f"Biweekly pipeline error: {e}", exc_info=True)
            _notify(None, mode, nav, crash=f"{type(e).__name__}: {e}")

    except Exception as e:
        logger.error(f"Failed to import/run biweekly pipeline: {e}", exc_info=True)


def seconds_until_next_monday(hour, minute):
    """
    Return (seconds_to_wait, target_datetime) for the next Monday
    at the given hour:minute.

    If today IS Monday and the scheduled time hasn't passed yet,
    returns today. Otherwise returns next Monday.
    """
    now = datetime.now()
    days_ahead = (7 - now.weekday()) % 7  # 0 if today is Monday
    target = (now + timedelta(days=days_ahead)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )

    # If today is Monday but we're past the scheduled time, skip to next Monday
    if target <= now:
        target += timedelta(days=7)

    return (target - now).total_seconds(), target


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Levaintron Biweekly Daemon')
    parser.add_argument('--run-hour', type=int,
                        default=int(os.environ.get('BIWEEKLY_RUN_HOUR', '2')))
    parser.add_argument('--run-minute', type=int,
                        default=int(os.environ.get('BIWEEKLY_RUN_MINUTE', '0')))
    parser.add_argument('--mode',
                        default=os.environ.get('BIWEEKLY_MODE', 'live'))
    parser.add_argument('--run-now', action='store_true',
                        help='Run biweekly pipeline immediately on startup, then schedule')
    args = parser.parse_args()

    logger.info(f"{'='*60}")
    logger.info(f"Levaintron Biweekly Daemon Starting")
    logger.info(f"  Schedule: every Monday at {args.run_hour:02d}:{args.run_minute:02d}")
    logger.info(f"  Mode: {args.mode}")
    logger.info(f"  Nav:  {os.environ.get('BIWEEKLY_NAV', 'products')}  (customers = v2 Customers grid)")
    try:
        from Application_env.ai_orchestrator.biweekly_manager import BIWEEKLY_PRODUCTS
        logger.info(f"  Products: {len(BIWEEKLY_PRODUCTS)} biweekly products")
    except Exception as e:
        logger.info(f"  Products: (roster not importable at startup: {e})")
    logger.info(f"  PID: {os.getpid()}")
    logger.info(f"{'='*60}")

    if args.run_now:
        logger.info("--run-now flag set, executing immediate biweekly run...")
        run_biweekly(mode=args.mode)

    last_run_date = None

    while not shutdown_event.is_set():
        wait_secs, next_run = seconds_until_next_monday(
            args.run_hour, args.run_minute
        )

        logger.info(
            f"Next biweekly run: {next_run.strftime('%Y-%m-%d %H:%M:%S %A')} "
            f"({wait_secs/3600:.1f} hours from now)"
        )

        # Sleep in 60-second chunks so we can respond to shutdown signals
        if shutdown_event.wait(timeout=min(wait_secs, 60)):
            break

        now = datetime.now()
        is_monday = now.weekday() == 0

        if (is_monday and
            now.hour == args.run_hour and
            now.minute >= args.run_minute and
            now.date() != last_run_date):

            logger.info(f"Monday {args.run_hour:02d}:{args.run_minute:02d} reached "
                         f"— triggering biweekly pipeline")
            run_biweekly(mode=args.mode)
            last_run_date = now.date()

    logger.info("Biweekly daemon shutdown complete.")


if __name__ == '__main__':
    main()
