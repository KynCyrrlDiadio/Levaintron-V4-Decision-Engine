#!/usr/bin/env python3
"""
Levaintron Tray Balancer Daemon — route 7001 tray-factor balancing.

On each run day (default Mon–Sat — no Sunday run: Sun targets Thu, which Monday's
two passes re-balance with fresher Burger Joint numbers before the noon lock) at each
scheduled slot (default 10:00 and 11:45 — the second one just before HUB's noon
commit, catching late Burger Joint edits) it balances ONE column for each configured SKU:
the nearest still-adjustable delivery date. The Burger Joint
restaurants order loose pieces; the shortfall to the next full tray is written
as ADJ onto the grocery stores (Market Demo/GROCERY DEMO Mon+Thu, GROCERY DEMO/Pantry Demo Tue+Fri, Pantry Demo Sat — see tray_balancer_math).
No MLP, no DB tokens — pure arithmetic over the live grid.

Usage:
    python3 -m tests.tray_balancer_daemon                       # schedule loop
    python3 -m tests.tray_balancer_daemon --run-now --once      # single run, exit
    python3 -m tests.tray_balancer_daemon --run-now --once --mode dry_run
    python3 -m tests.tray_balancer_daemon --run-now --once --strict-target   # old calendar guard

The target column is the nearest one the live grid shows as adjustable for a store
that delivers that weekday; TRAY_BALANCER_LEAD_DAYS only feeds the "off schedule" note.

Environment:
    TRAY_BALANCER_SCHEDULE=10:00,11:45       (comma-separated HH:MM slots, each fires once a day)
    TRAY_BALANCER_DAYS=mon,tue,wed,thu,fri,sat   (run days; Sunday is skipped by default)
    TRAY_BALANCER_RUN_HOUR=11   TRAY_BALANCER_RUN_MINUTE=45   (legacy single slot, used only
                                              when TRAY_BALANCER_SCHEDULE is unset)
    TRAY_BALANCER_MODE=live|dry_run          (default dry_run until you flip it)
    TRAY_BALANCER_PRODUCTS=500201,500202,500203   (comma-separated SKUs, balanced in order)
    TRAY_BALANCER_LEAD_DAYS=3                (informational: flags an off-schedule lock front)
    TRAY_BALANCER_STRICT_TARGET=0            (1 = abort when the grid disagrees with the calendar rule)
    TRAY_BALANCER_DEADLINE=11:58             (latest wall-clock start; the target column
                                              locks at noon and HUB's submit button is
                                              disabled 12:00-12:45 — never run into that)
    TRAY_BALANCER_EMAIL=1
    LEVAINTRON_CHROME_PROFILE=...             (shared with the other daemons — lock is awaited)
"""
import sys
import os
import signal
import logging
import threading
from datetime import datetime, timedelta

sys.path.insert(0, '.')

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s [%(levelname)s] %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')
logger = logging.getLogger('levaintron-tray-balancer')
shutdown_event = threading.Event()


def signal_handler(signum, frame):
    logger.info(f"Received {signal.Signals(signum).name} — shutting down gracefully...")
    shutdown_event.set()


signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)


def wait_for_chrome_profile(profile_dir: str, max_wait_s: int = 900) -> bool:
    """Only one Chrome may hold the persistent profile. The 11:15 MLP pipeline can
    still be running at 11:45, so wait for its SingletonLock to clear."""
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


DAY_NAMES = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
DEFAULT_DAYS = 'mon,tue,wed,thu,fri,sat'


def parse_days(text: str) -> set:
    """'mon,tue,thu,fri,sat' -> {0, 1, 3, 4, 5} (Python weekday numbers)."""
    days = set()
    for part in (text or '').split(','):
        part = part.strip().lower()[:3]
        if not part:
            continue
        if part not in DAY_NAMES:
            raise ValueError(f"unknown day '{part}' in TRAY_BALANCER_DAYS (use mon..sun)")
        days.add(DAY_NAMES.index(part))
    if not days:
        raise ValueError('TRAY_BALANCER_DAYS is empty — the balancer would never run')
    return days


def parse_hhmm(text: str):
    """'11:58' -> (11, 58); None/'' -> None."""
    if not text:
        return None
    h, m = text.strip().split(':')
    return int(h), int(m)


def seconds_until_deadline(deadline) -> float:
    """Seconds from now until today's HH:MM deadline (negative if already past)."""
    if deadline is None:
        return float('inf')
    now = datetime.now()
    d = now.replace(hour=deadline[0], minute=deadline[1], second=0, microsecond=0)
    return (d - now).total_seconds()


def run_balancer(mode: str, products: list, lead_days: int, allow_any_nearest: bool,
                 email: bool, deadline=None, strict_target: bool = False) -> list:
    from Application_env.ai_orchestrator.customers_grid_tools import CustomersGridScraper
    from Application_env.ai_orchestrator.tray_balancer_notifier import send_balancer_run_summary, send_email

    dry_run = (mode != 'live')
    logger.info("=" * 60)
    logger.info(f"TRAY BALANCER RUN — mode={mode} products={products} lead_days={lead_days} "
                f"deadline={('%02d:%02d' % deadline) if deadline else 'none'}")
    logger.info("=" * 60)

    # The shared Chrome profile may still be held by the 11:15 MLP pipeline. Wait for
    # it, but never past the deadline: after noon the target column is locked and
    # HUB's submit button is disabled until ~12:45, so a late run would balance the
    # wrong column or fail to submit.
    budget = seconds_until_deadline(deadline)
    if budget <= 0:
        msg = (f"Skipping run: it is past the {deadline[0]:02d}:{deadline[1]:02d} deadline "
               f"(target column locks at noon). Nothing written.")
        logger.error(msg)
        if email:
            send_email(f"[Levaintron] Tray balancer SKIPPED {datetime.now():%a %Y-%m-%d} — past deadline", msg)
        return []
    if not wait_for_chrome_profile(os.environ.get('LEVAINTRON_CHROME_PROFILE'),
                                   max_wait_s=int(min(900, budget))):
        msg = (f"Skipping run: Chrome profile still held by another daemon at "
               f"{datetime.now():%H:%M:%S} with the {deadline[0]:02d}:{deadline[1]:02d} deadline "
               f"too close. Nothing written. (Is the 11:15 MLP pipeline still running?)")
        logger.error(msg)
        if email:
            send_email(f"[Levaintron] Tray balancer SKIPPED {datetime.now():%a %Y-%m-%d} — profile busy", msg)
        return []

    results = []
    scraper = CustomersGridScraper(headless=True)
    try:
        # Chrome refuses a profile another Chrome is still releasing (the 11:00 MLP
        # pipeline closed at 11:45:30 on 2026-11-05 and the 11:45 slot died on
        # "user data directory is already in use"), so retry a few times inside the budget.
        started = False
        for attempt in range(1, 4):
            if scraper.setup_driver():
                started = True
                break
            logger.error(f"Chrome driver failed to start (attempt {attempt}/3)")
            if attempt < 3 and seconds_until_deadline(deadline) > 60:
                shutdown_event.wait(timeout=30)
                scraper.driver = None
        if not started:
            return []
        # Phase 1 — write + verify ADJ cells for every SKU, leaving them pending on HUB.
        for sku in products:
            res = scraper.balance_nearest_column(sku, lead_days=lead_days, dry_run=dry_run,
                                                 strict_target=strict_target,
                                                 submit=False)
            results.append(res)
            logger.info(f"{sku}: success={res.get('success')} status={res.get('status')} "
                        f"target={res.get('target_date')} written={res.get('written')} "
                        f"error={res.get('error')}")
        # Phase 2 — one green-button submit for all pending changes.
        pending = [r for r in results if r.get('pending_submit')]
        if pending and not dry_run:
            total_cells = sum(r.get('written', 0) for r in pending)
            logger.info(f"Submitting {total_cells} pending ADJ cells across "
                        f"{[r['sku'] for r in pending]} with ONE submit...")
            submitted = scraper.submit_pending('tray balance ' + '+'.join(r['sku'] for r in pending))
            for r in pending:
                r['submitted'] = submitted
                if not submitted:
                    r['success'] = False
                    r['error'] = 'writes verified but final submit did not confirm'
        elif pending:
            logger.info("dry_run: nothing to submit")
    except Exception as e:
        logger.error(f"Tray balancer crashed: {e}", exc_info=True)
    finally:
        try:
            scraper.close()
        except Exception:
            pass
    if email and results:
        try:
            send_balancer_run_summary(results)
        except Exception as e:
            logger.warning(f"email failed: {e}")
    return results


def parse_schedule(text: str):
    """'10:00,11:45' -> [(10, 0), (11, 45)] sorted; bare '11' means 11:00."""
    slots = []
    for part in text.split(','):
        part = part.strip()
        if not part:
            continue
        if ':' in part:
            h, m = part.split(':', 1)
            slots.append((int(h), int(m)))
        else:
            slots.append((int(part), 0))
    return sorted(set(slots))


def next_slot(schedule, now=None, days=None):
    """(seconds_until, target_datetime, slot) for the soonest upcoming slot on a run day."""
    now = now or datetime.now()
    best = None
    for slot in schedule:
        target = now.replace(hour=slot[0], minute=slot[1], second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        while days is not None and target.weekday() not in days:
            target += timedelta(days=1)
        secs = (target - now).total_seconds()
        if best is None or secs < best[0]:
            best = (secs, target, slot)
    return best


def due_slot(schedule, done: set, now=None, days=None):
    """The slot that should fire now, or None. A slot fires once per calendar day,
    within its own clock hour (a late daemon start at 10:20 still fires the 10:00
    slot; by 11:00 it is forfeited — the 11:45 slot covers the column anyway).
    Nothing fires on a day outside `days` (default: Sunday is skipped)."""
    now = now or datetime.now()
    if days is not None and now.weekday() not in days:
        return None
    for slot in schedule:
        if now.hour == slot[0] and now.minute >= slot[1] and (now.date(), slot) not in done:
            return slot
    return None


def main():
    import argparse
    p = argparse.ArgumentParser(description='Levaintron Tray Balancer Daemon')
    p.add_argument('--schedule', default=os.environ.get('TRAY_BALANCER_SCHEDULE', ''),
                   help="Comma-separated HH:MM slots, e.g. '10:00,11:45' (each fires once a day)")
    p.add_argument('--days', default=os.environ.get('TRAY_BALANCER_DAYS', DEFAULT_DAYS),
                   help=f"Comma-separated run days, e.g. '{DEFAULT_DAYS}' (default; Sunday skipped)")
    p.add_argument('--run-hour', type=int, default=int(os.environ.get('TRAY_BALANCER_RUN_HOUR', '11')),
                   help='Legacy single slot hour (ignored when --schedule is given)')
    p.add_argument('--run-minute', type=int, default=int(os.environ.get('TRAY_BALANCER_RUN_MINUTE', '45')))
    p.add_argument('--mode', default=os.environ.get('TRAY_BALANCER_MODE', 'dry_run'),
                   choices=['live', 'dry_run'])
    p.add_argument('--products', default=os.environ.get('TRAY_BALANCER_PRODUCTS', '500201,500202,500203'))
    p.add_argument('--lead-days', type=int, default=int(os.environ.get('TRAY_BALANCER_LEAD_DAYS', '3')))
    p.add_argument('--deadline', default=os.environ.get('TRAY_BALANCER_DEADLINE', '11:58'),
                   help="Latest HH:MM to start a scheduled run ('' disables; --run-now ignores it)")
    p.add_argument('--allow-any-nearest', action='store_true',
                   help='(legacy, no effect) the nearest adjustable column on the grid is always used')
    p.add_argument('--strict-target', action='store_true',
                   default=os.environ.get('TRAY_BALANCER_STRICT_TARGET', '0') == '1',
                   help='Abort when the nearest adjustable column is not today+lead_days '
                        '(old behaviour; breaks on holiday lock shifts)')
    p.add_argument('--no-email', action='store_true')
    p.add_argument('--run-now', action='store_true')
    p.add_argument('--once', action='store_true', help='Exit after the --run-now run')
    args = p.parse_args()

    products = [s.strip() for s in args.products.split(',') if s.strip()]
    email = (not args.no_email) and os.environ.get('TRAY_BALANCER_EMAIL', '1') != '0'

    logger.info("=" * 60)
    logger.info("Levaintron Tray Balancer Daemon starting")
    schedule = parse_schedule(args.schedule) if args.schedule.strip() else [(args.run_hour, args.run_minute)]
    days = parse_days(args.days)
    logger.info(f"  Schedule: {', '.join('%02d:%02d' % s for s in schedule)} on "
                f"{' '.join(DAY_NAMES[d].capitalize() for d in sorted(days))}   Mode: {args.mode}")
    logger.info(f"  Products: {products}   Lead days: {args.lead_days}   "
                f"Deadline: {args.deadline or 'none'}   PID: {os.getpid()}")
    deadline = parse_hhmm(args.deadline)
    logger.info("=" * 60)

    if args.run_now:
        # Manual runs ignore the deadline (you may be testing at midnight).
        run_balancer(args.mode, products, args.lead_days, args.allow_any_nearest, email, deadline=None,
                     strict_target=args.strict_target)
        if args.once:
            return

    done = set()   # {(date, slot)} already fired today (a slot only fires inside its own hour)
    while not shutdown_event.is_set():
        wait_secs, nxt, _ = next_slot(schedule, days=days)
        logger.info(f"Next run: {nxt.strftime('%Y-%m-%d %H:%M %a')} ({wait_secs/3600:.1f} h)")
        if shutdown_event.wait(timeout=min(wait_secs, 60)):
            break
        now = datetime.now()
        slot = due_slot(schedule, done, now, days=days)
        if slot is not None:
            logger.info(f"Slot {slot[0]:02d}:{slot[1]:02d} due")
            run_balancer(args.mode, products, args.lead_days, args.allow_any_nearest, email,
                         deadline=deadline, strict_target=args.strict_target)
            done.add((now.date(), slot))
            done = {d for d in done if d[0] == now.date()}
    logger.info("Tray balancer daemon shutdown complete.")


if __name__ == '__main__':
    main()
