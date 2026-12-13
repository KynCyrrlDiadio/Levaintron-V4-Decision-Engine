#!/usr/bin/env python3
"""
TriWeek Manager — fixed-quantity products ordered once every THREE weeks.

Sibling of the Biweekly Manager (biweekly_manager.py + biweekly_v2), kept in
its own module with its own daemon (tests/triweekly_daemon.py) and its own
systemd unit (deploy/levaintron-triweekly.service). Nothing in the biweekly
code path is changed by this file; it only imports the store tables, the
target-Monday helper and the verified Customers-grid scraper from it.

Cycle rule
----------
ISO week numbers cannot carry a 3-week rhythm (52 or 53 weeks per year, so
`week % 3` skips or repeats at New Year). The cycle is counted from a fixed
anchor instead:

    phase = (whole weeks between TRIWEEK_ANCHOR_MONDAY and the target Monday) % 3

    phase 0 → the anchor week and every 3rd week after it
    phase 1 → one week later          phase 2 → two weeks later

The daemon runs every Monday and targets the FOLLOWING week (same as the
biweekly daemon). Each delivery group fires only when the target week's
phase matches the group's 'phase'.

  Per-delivery-group flag
    'phase': 0            → (default) fires on phase-0 target weeks
    'phase': 1 | 2        → fires on that phase instead (stagger products
                            across the three weeks to spread the load)
    'phase': 'any'        → fires every week

Roster format (same shape as BIWEEKLY_PRODUCTS)
-----------------------------------------------
    '123456': {
        'name': 'PRODUCT NAME AS IN HUB',
        'lead_time_days': 3,           # informational
        'shelf_life_days': 90,         # informational
        'total_units': 24,             # must equal the sum of every group's quantities
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,      # Mon=0 … Sat=5
                'phase': 0,            # optional, default 0
                'store_quantities': {
                    '70012006': 12,    # Demo Provisions Demo
                    '70012005': 12,    # Demo Provisions Demo
                },
            },
        },
    },

Not in scope (deliberately)
---------------------------
No FIFO token ledger: triweekly products are slow movers and are not token
tracked. A SKU must not be in both the biweekly and the triweekly roster —
validate_roster() refuses to run if one is.

Navigation / writes
-------------------
Product-major on HUB's Customers grid, route 7001, exactly like biweekly v2:
one grid read per product, verified cell writes, verified batch submit.
A dry run navigates and reads but never writes or submits.

Usage
-----
    python -m Application_env.ai_orchestrator.triweekly_manager --show-plan
    python -m Application_env.ai_orchestrator.triweekly_manager --dry-run
    python -m Application_env.ai_orchestrator.triweekly_manager --dry-run --force-phase 0
"""
import argparse
import logging
import sys
import time
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

try:
    from .biweekly_manager import BIWEEKLY_PRODUCTS, STORE_ORDER, STORE_NAMES, get_target_monday
except ImportError:  # bare-script execution from ai_orchestrator/
    from biweekly_manager import BIWEEKLY_PRODUCTS, STORE_ORDER, STORE_NAMES, get_target_monday  # type: ignore

logger = logging.getLogger('levaintron-triweekly')

# ─── Configuration ─────────────────────────────────────────────────────────────

CYCLE_WEEKS = 3
# A Monday whose delivery week is phase 0. Changing it shifts the whole cycle.
TRIWEEK_ANCHOR_MONDAY = date(2026, 11, 23)      # ISO week 48 of 2026 (first delivery Fri Nov 27)

ROUTE = '7001'
PAGE_SIZE = 35                 # route 7001 has ~29 customers; default page is 10
SUBMIT_BATCH_CAP = 45          # HUB refuses oversized pending batches (yellow counter)

# (month, day) on which nothing is delivered, every year. A cell that would land
# on one of these is NOT written; it is listed in the run log and the email.
NO_DELIVERY_MONTH_DAYS = {(12, 25)}      # Christmas Day

DOW_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

# Roster. See the module docstring for the format.
TRIWEEKLY_PRODUCTS: Dict[str, dict] = {
    '500401': {
        'name': 'MOCK UP SNACK CHOCO LAYERS F6',
        'lead_time_days': 3,
        'shelf_life_days': 90,      # pastries: 3 months
        'total_units': 72,          # two 36-trays (TF 36), each split 12/12/12 — the
                                    # three stores sharing a tray land the same day
        'delivery_groups': {
            'friday': {
                'day_of_week': 4,   # Friday
                'phase': 0,
                'store_quantities': {
                    '70012004': 12,   # Market Demo
                    '70012001': 12,   # GROCERY DEMO
                    '70012003':  12,   # BK Value Foods Demo Eastfield
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'phase': 0,
                'store_quantities': {
                    '70012008': 12,   # Wholesale Demo Central City
                    '70012006': 12,   # Demo Provisions Demo
                    '70012005': 12,   # Demo Provisions Demo
                },
            },
        },
    },
    '500402': {
        'name': 'MOCK UP SNACK BROWNIES F8',
        'lead_time_days': 3,
        'shelf_life_days': 90,      # pastries: 3 months
        'total_units': 72,          # two 36-trays (TF 36), each split 12/12/12 — same as 500401
        'delivery_groups': {
            'friday': {
                'day_of_week': 4,   # Friday
                'phase': 0,
                'store_quantities': {
                    '70012004': 12,   # Market Demo
                    '70012001': 12,   # GROCERY DEMO
                    '70012003':  12,   # BK Value Foods Demo Eastfield
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'phase': 0,
                'store_quantities': {
                    '70012008': 12,   # Wholesale Demo Central City
                    '70012006': 12,   # Demo Provisions Demo
                    '70012005': 12,   # Demo Provisions Demo
                },
            },
        },
    },
    '500403': {
        'name': 'MOCK UP SNACK CHEESE CHILI SMORES F6',
        'lead_time_days': 3,
        'shelf_life_days': 90,      # pastries: 3 months
        'total_units': 64,          # two 32-trays (TF 32), each split 11/11/10
        'delivery_groups': {
            'friday': {
                'day_of_week': 4,   # Friday
                'phase': 0,
                'store_quantities': {
                    '70012004': 11,   # Market Demo
                    '70012001': 11,   # GROCERY DEMO
                    '70012003':  10,   # BK Value Foods Demo Eastfield
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday — same 11/11/10 as the biweekly 32-tray pastries
                'phase': 0,
                'store_quantities': {
                    '70012008': 11,   # Wholesale Demo Central City
                    '70012006': 11,   # Demo Provisions Demo
                    '70012005': 10,   # Demo Provisions Demo
                },
            },
        },
    },
}


# ─── Cycle helpers ─────────────────────────────────────────────────────────────

def cycle_phase(target_monday: date) -> int:
    """0, 1 or 2: where `target_monday`'s week sits in the 3-week cycle."""
    return ((target_monday - TRIWEEK_ANCHOR_MONDAY).days // 7) % CYCLE_WEEKS


def is_no_delivery_day(d: date) -> bool:
    return (d.month, d.day) in NO_DELIVERY_MONTH_DAYS


def group_active(grp: dict, phase: int) -> bool:
    gp = grp.get('phase', 0)
    return gp == 'any' or gp == phase


def active_units(cfg: dict, phase: int) -> int:
    """Units this product ships on a run targeting a week of `phase`."""
    return sum(sum(g['store_quantities'].values())
               for g in cfg['delivery_groups'].values() if group_active(g, phase))


def next_order_mondays(cfg: dict, start_monday: date, count: int = 3) -> List[date]:
    """The next `count` target Mondays (from start_monday on) where this product ships."""
    out, m = [], start_monday
    for _ in range(CYCLE_WEEKS * count + CYCLE_WEEKS):
        if active_units(cfg, cycle_phase(m)) > 0:
            out.append(m)
            if len(out) == count:
                break
        m += timedelta(days=7)
    return out


def validate_roster(roster: Optional[Dict[str, dict]] = None) -> List[str]:
    """Return a list of problems (empty = roster is safe to run)."""
    roster = TRIWEEKLY_PRODUCTS if roster is None else roster
    problems = []
    if TRIWEEK_ANCHOR_MONDAY.weekday() != 0:
        problems.append(f"TRIWEEK_ANCHOR_MONDAY {TRIWEEK_ANCHOR_MONDAY} is not a Monday")
    for pid, cfg in roster.items():
        if pid in BIWEEKLY_PRODUCTS:
            problems.append(f"{pid}: also in BIWEEKLY_PRODUCTS — it would be ordered by both managers")
        groups = cfg.get('delivery_groups')
        if not cfg.get('name') or not groups:
            problems.append(f"{pid}: needs 'name' and 'delivery_groups'")
            continue
        total = 0
        for gname, g in groups.items():
            if g.get('day_of_week') not in range(0, 6):
                problems.append(f"{pid}/{gname}: day_of_week must be 0 (Mon) … 5 (Sat)")
            if g.get('phase', 0) not in (0, 1, 2, 'any'):
                problems.append(f"{pid}/{gname}: phase must be 0, 1, 2 or 'any'")
            for sid, qty in (g.get('store_quantities') or {}).items():
                if sid not in STORE_NAMES or sid not in STORE_ORDER:
                    problems.append(f"{pid}/{gname}: unknown store {sid}")
                if not isinstance(qty, int) or qty < 0:
                    problems.append(f"{pid}/{gname}/{sid}: quantity must be a non-negative integer")
                else:
                    total += qty
        if cfg.get('total_units') != total:
            problems.append(f"{pid}: total_units={cfg.get('total_units')} but groups sum to {total}")
    return problems


# ─── Planning ──────────────────────────────────────────────────────────────────

def plan_product(product_id: str, cfg: dict, phase: int, target_monday: date,
                 only_stores: Optional[List[str]] = None,
                 holiday_skipped: Optional[List[dict]] = None) -> List[dict]:
    """Cells to write for this product on this run, in STORE_ORDER. Cells that
    land on a no-delivery day are left out (and appended to `holiday_skipped`)."""
    plan = []
    for store_id in STORE_ORDER:
        if only_stores and store_id not in only_stores:
            continue
        for grp_name, grp in cfg['delivery_groups'].items():
            if not group_active(grp, phase):
                continue
            qty = grp['store_quantities'].get(store_id)
            if qty is None:
                continue
            cell = {'store_id': store_id, 'store_name': STORE_NAMES.get(store_id, store_id),
                    'group': grp_name, 'qty': qty,
                    'date': target_monday + timedelta(days=grp['day_of_week'])}
            if is_no_delivery_day(cell['date']):
                if holiday_skipped is not None:
                    holiday_skipped.append({**cell, 'product': product_id, 'product_name': cfg['name']})
                continue
            plan.append(cell)
    return plan


def plan_run(week_offset: int = 0, force_phase: Optional[int] = None,
             only_stores: Optional[List[str]] = None,
             only_products: Optional[List[str]] = None) -> dict:
    """Everything the run will do, computed without touching HUB."""
    target_monday, offset_days, iso_week = get_target_monday(week_offset)
    real_phase = cycle_phase(target_monday)
    phase = real_phase if force_phase is None else force_phase
    planned = {}
    holiday_skipped: List[dict] = []
    for pid, cfg in TRIWEEKLY_PRODUCTS.items():
        if only_products and pid not in only_products:
            continue
        cells = plan_product(pid, cfg, phase, target_monday, only_stores, holiday_skipped)
        if cells:
            planned[pid] = cells
    forced = '' if force_phase is None else f' FORCED from {real_phase + 1}'
    return {
        'target_monday': target_monday, 'offset_days': offset_days, 'iso_week': iso_week,
        'phase': phase, 'planned': planned,
        'notices': [f"NOT ordered (no delivery on {c['date']:%a %b %d}): {c['product']} {c['product_name']} "
                    f"@ {c['store_name']} qty {c['qty']}" for c in holiday_skipped],
        'nav_week': (target_monday - timedelta(days=7)).isocalendar()[1],
        'week_label': f"wk {iso_week} (cycle week {phase + 1}/{CYCLE_WEEKS}{forced})",
    }


def _base_result(ctx: dict, **extra) -> dict:
    out = {'title': 'Triweekly', 'journal_unit': 'levaintron-triweekly',
           'week_label': ctx['week_label'], 'phase': ctx['phase'],
           'order_week': bool(ctx['planned']), 'target_monday': str(ctx['target_monday']),
           'iso_week': ctx['iso_week'], 'products': len(ctx['planned']),
           'written': 0, 'unchanged': 0, 'failed': 0, 'submits_ok': 0, 'submits_failed': 0,
           'submit_log': [], 'aborted': False, 'results': {}, 'notices': list(ctx.get('notices', []))}
    out.update(extra)
    return out


# ─── Main run ──────────────────────────────────────────────────────────────────

def run_triweekly(scraper_factory: Callable[[], object],
                  dry_run: bool = False,
                  week_offset: int = 0,
                  force_phase: Optional[int] = None,
                  only_stores: Optional[List[str]] = None,
                  only_products: Optional[List[str]] = None,
                  batch_cap: int = SUBMIT_BATCH_CAP) -> dict:
    """
    Run one triweekly pass. `scraper_factory` builds the Customers-grid scraper;
    it is only called when there is something to order, so skip weeks never
    start Chrome. The scraper is always closed here.
    """
    logger.info("=" * 60)
    logger.info("TRIWEEK MANAGER — Customers grid (product-major)")
    logger.info("=" * 60)

    ctx = plan_run(week_offset, force_phase, only_stores, only_products)
    planned = ctx['planned']
    target_monday, nav_week = ctx['target_monday'], ctx['nav_week']
    logger.info(f"  Today:         {datetime.now():%Y-%m-%d %A}")
    logger.info(f"  Target Monday: {target_monday}  (+{ctx['offset_days']} days)  ISO {ctx['week_label'][3:]}")
    logger.info(f"  Anchor Monday: {TRIWEEK_ANCHOR_MONDAY} (phase 0)")
    if week_offset:
        logger.warning(f"  [WEEK_OFFSET={week_offset:+d}] TEST MODE — writes are REAL")
    if force_phase is not None:
        logger.warning(f"  [FORCE_PHASE={force_phase}] TEST MODE — writes are REAL")
    if dry_run:
        logger.info("  Mode: DRY RUN — navigates and reads, never writes or submits")

    for note in ctx['notices']:
        logger.warning(f"  {note}")

    problems = validate_roster()
    if problems:
        for p in problems:
            logger.error(f"  ROSTER PROBLEM: {p}")
        return _base_result(ctx, success=False,
                            error="roster validation failed — nothing ordered: " + "; ".join(problems))

    if not planned:
        logger.info(f"SKIP WEEK — no triweekly product ships in cycle week {ctx['phase'] + 1}/{CYCLE_WEEKS} "
                    f"({len(TRIWEEKLY_PRODUCTS)} products in roster).")
        return _base_result(ctx, success=True)

    scraper = scraper_factory()
    try:
        return _write_plan(scraper, ctx, dry_run, batch_cap)
    finally:
        logger.info("Closing Chrome...")
        try:
            scraper.close()
        except Exception:
            pass


def _write_plan(scraper, ctx: dict, dry_run: bool, batch_cap: int) -> dict:
    try:
        from .customers_grid_tools import CustomersGridError
    except ImportError:
        from customers_grid_tools import CustomersGridError  # type: ignore

    planned, nav_week = ctx['planned'], ctx['nav_week']
    if not scraper.navigate_to_customers_page():
        return _base_result(ctx, success=False, error='customers page unavailable')
    if not scraper.ensure_route(ROUTE):
        return _base_result(ctx, success=False, error=f'route {ROUTE} not selectable')

    results: Dict[str, dict] = {}
    written = unchanged = failed = pending = 0
    submits_ok = submits_failed = 0
    submit_log: List[dict] = []
    aborted = False
    t_run = time.time()

    def _do_submit(label: str) -> bool:
        nonlocal pending, submits_ok, submits_failed
        if dry_run or pending == 0:
            return True
        sub = scraper.submit_batch(label)
        submit_log.append({'label': label, **sub})
        if sub.get('success'):
            submits_ok += 1
            pending = 0
            return True
        submits_failed += 1
        return False

    def _fail_all(pid, name, plan, err):
        nonlocal failed
        for p in plan:
            results[f"{p['store_id']}_{pid}_{p['date']}"] = {
                'success': False, 'error': err, **p, 'date': str(p['date']),
                'product': pid, 'product_name': name}
            failed += 1

    for n, (pid, plan) in enumerate(planned.items(), 1):
        name = TRIWEEKLY_PRODUCTS[pid]['name']
        logger.info(f"\n  ── [{n}/{len(planned)}] {pid} | {name} — {len(plan)} cell(s) ──")
        t_prod = time.time()

        # (Re)select product; after a submit the hub has reloaded.
        if not scraper.navigate_to_customers_page() or not scraper.ensure_route(ROUTE):
            logger.error("    Customers page/route lost — aborting run")
            aborted = True
            break
        if not scraper.ensure_week(nav_week):
            logger.error(f"    Could not select HUB week {nav_week} — skipping product")
            _fail_all(pid, name, plan, f'week {nav_week} not selectable')
            continue
        if not scraper.select_product(pid):
            logger.error(f"    Product {pid} not selectable — skipping")
            _fail_all(pid, name, plan, 'product not selectable')
            continue
        scraper.ensure_week(nav_week)   # week select may re-render on product change
        scraper.set_items_per_page(PAGE_SIZE)

        try:
            grid = scraper.read_grid(pid)
        except CustomersGridError as e:
            logger.error(f"    Grid read failed: {e}")
            _fail_all(pid, name, plan, f'grid read: {e}')
            continue

        headers = grid['headers']
        pos_by_date = {h['date']: i for i, h in enumerate(headers)}
        visible = [h['date'].isoformat() for h in headers]
        logger.info(f"    grid: {len(grid['blocks'])} stores, dates {visible[0]}..{visible[-1]}")

        for p in plan:
            key = f"{p['store_id']}_{pid}_{p['date']}"
            base = {**p, 'date': str(p['date']), 'product': pid, 'product_name': name}
            pos = pos_by_date.get(p['date'])
            block = grid['blocks'].get(p['store_id'])
            cell = None
            if pos is None:
                err = f"target {p['date']} not on grid (visible {visible[0]}..{visible[-1]})"
            elif block is None:
                err = f"store row {p['store_id']} not on grid"
            else:
                cell = block['cells'][pos] if pos < len(block['cells']) else None
                err = None if (cell and cell.get('adjustable')) else \
                    f"{p['date']} ({headers[pos]['dow']}) not adjustable on this row"
            if err:
                logger.error(f"    {p['store_name']}: {err}")
                results[key] = {'success': False, 'error': err, **base}
                failed += 1
                continue
            if cell['adj'] == p['qty']:
                logger.info(f"    {p['store_name']}: {p['date']} already ADJ={p['qty']} — unchanged")
                results[key] = {'success': True, 'unchanged': True, 'current_adj': cell['adj'], **base}
                unchanged += 1
                continue
            if dry_run:
                logger.info(f"    {p['store_name']}: DRY RUN would write ADJ={p['qty']} on {p['date']} "
                            f"(current ADJ={cell['adj']}, S.O.={cell.get('so')})")
                results[key] = {'success': True, 'dry_run': True, 'current_adj': cell['adj'], **base}
                written += 1
                continue
            wr = scraper.write_adj_for_store(pid, p['store_id'], pos, p['qty'], grid)
            if wr.get('success'):
                logger.info(f"    {p['store_name']}: WRITTEN ADJ={p['qty']} on {p['date']} "
                            f"(was {cell['adj']}, attempt {wr.get('attempts')})")
                results[key] = {'success': True, 'previous_adj': cell['adj'], **base}
                written += 1
                pending += 1
            else:
                logger.error(f"    {p['store_name']}: FAILED — {wr.get('error')}")
                results[key] = {'success': False, 'error': wr.get('error'), **base}
                failed += 1

        logger.info(f"    product done in {time.time() - t_prod:.0f}s; pending={pending}")

        # Submit early only when the next product could push the queue past the cap.
        if pending >= batch_cap and not _do_submit(f'cap {batch_cap} reached'):
            if (submit_log[-1].get('before') or {}).get('colour') == 'yellow':
                logger.error("  Aborting — HUB pending queue is YELLOW. Submit manually, then re-run.")
                aborted = True
                break

    if not aborted:
        _do_submit('final')

    # Read every written cell back; rewrite + resubmit what did not land.
    verify = {'checked': 0, 'verified': 0, 'repaired': 0, 'unverified': 0, 'rounds': 0, 'submit_log': []}
    if not dry_run and not aborted and written > 0 and submits_failed == 0:
        try:
            from .biweekly_v2.customers_grid_runner import verify_and_repair_written_cells
        except ImportError:
            from biweekly_v2.customers_grid_runner import verify_and_repair_written_cells  # type: ignore
        verify = verify_and_repair_written_cells(scraper, results, nav_week, ROUTE, PAGE_SIZE)

    logger.info(f"\nTriweek write phase: {written} written, {unchanged} unchanged, {failed} failed; "
                f"submits {submits_ok} ok / {submits_failed} failed; "
                f"elapsed {(time.time() - t_run) / 60:.1f} min")
    logger.info("=" * 60)
    logger.info("TRIWEEK MANAGER COMPLETE")
    logger.info("=" * 60)
    return _base_result(
        ctx, success=(failed == 0 and submits_failed == 0 and not aborted
                      and verify['unverified'] == 0),
        verify=verify,
        written=written, unchanged=unchanged, failed=failed,
        submits_ok=submits_ok, submits_failed=submits_failed,
        submit_log=submit_log, aborted=aborted, results=results)


def default_scraper_factory(headless: bool = True):
    """The verified biweekly-v2 Customers-grid scraper (week select + verified submit)."""
    try:
        from .biweekly_v2.customers_grid_runner import BiweeklyCustomersScraper
    except ImportError:
        from biweekly_v2.customers_grid_runner import BiweeklyCustomersScraper  # type: ignore
    return BiweeklyCustomersScraper(headless=headless, route=ROUTE)


# ─── CLI ───────────────────────────────────────────────────────────────────────

def show_plan(week_offset: int = 0, force_phase: Optional[int] = None) -> None:
    """Print the roster, the cycle calendar and this run's cells. Never touches HUB."""
    ctx = plan_run(week_offset, force_phase)
    print(f"TriWeek roster: {len(TRIWEEKLY_PRODUCTS)} product(s)   anchor Monday {TRIWEEK_ANCHOR_MONDAY} = phase 0")
    for p in validate_roster():
        print(f"  ROSTER PROBLEM: {p}")
    print(f"\nNext run targets Monday {ctx['target_monday']}  ISO {ctx['week_label'][3:]}")
    print("Upcoming target weeks:")
    m = ctx['target_monday']
    for _ in range(6):
        units = sum(active_units(c, cycle_phase(m)) for c in TRIWEEKLY_PRODUCTS.values())
        print(f"  Mon {m}  ISO wk {m.isocalendar()[1]:>2}  cycle week {cycle_phase(m) + 1}/{CYCLE_WEEKS}  {units:>4} pcs")
        m += timedelta(days=7)
    for note in ctx['notices']:
        print(f"  {note}")
    if not ctx['planned']:
        print("\nThis run: nothing to order.")
        return
    print("\nThis run:")
    for pid, cells in ctx['planned'].items():
        print(f"  {pid}  {TRIWEEKLY_PRODUCTS[pid]['name']}")
        for c in cells:
            print(f"      {c['date']} {DOW_NAMES[c['date'].weekday()]}  {c['store_name']:<30} ADJ {c['qty']}")


def main() -> int:
    ap = argparse.ArgumentParser(description='TriWeek Manager — every-third-week fixed orders (Customers grid)')
    ap.add_argument('--show-plan', action='store_true', help='print roster + cycle calendar and exit (no HUB)')
    ap.add_argument('--dry-run', action='store_true', help='navigate + read, never write/submit')
    ap.add_argument('--live', action='store_true', help='REALLY write to HUB (required for a non-dry run)')
    ap.add_argument('--visible', action='store_true', help='show Chrome')
    ap.add_argument('--force-phase', type=int, choices=[0, 1, 2], default=None,
                    help='TESTING: treat the target week as this cycle phase')
    ap.add_argument('--week-offset', type=int, default=0, metavar='N', help='TESTING: shift target +N weeks')
    ap.add_argument('--only-store', action='append', default=None, metavar='STORE_ID')
    ap.add_argument('--only-product', action='append', default=None, metavar='SKU')
    ap.add_argument('--batch-cap', type=int, default=SUBMIT_BATCH_CAP)
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s',
                        datefmt='%Y-%m-%d %H:%M:%S')
    if args.show_plan:
        show_plan(args.week_offset, args.force_phase)
        return 0
    if args.dry_run == args.live:
        ap.error('choose exactly one of --dry-run or --live (or --show-plan)')

    try:
        result = run_triweekly(lambda: default_scraper_factory(headless=not args.visible),
                               dry_run=args.dry_run, week_offset=args.week_offset,
                               force_phase=args.force_phase, only_stores=args.only_store,
                               only_products=args.only_product, batch_cap=args.batch_cap)
    except Exception as e:
        logger.exception(f"TriWeek manager crashed: {e}")
        return 1
    logger.info("\nRESULT: " + ", ".join(
        f"{k}={result[k]}" for k in ('success', 'week_label', 'target_monday', 'products', 'written',
                                     'unchanged', 'failed', 'submits_ok', 'submits_failed', 'aborted')))
    for k, v in result.get('results', {}).items():
        if not v.get('success'):
            logger.info(f"  FAILED {k}: {v.get('error')}")
    if result.get('error'):
        logger.error(f"  {result['error']}")
    return 0 if result.get('success') else 1


if __name__ == '__main__':
    sys.exit(main())
