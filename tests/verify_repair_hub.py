#!/usr/bin/env python3
"""
Standalone HUB verify + repair — no MLP, no token changes, no DB writes.

Compares the ADJ values the pipeline already decided against what the HUB
grid shows right now, and (unless --no-repair) rewrites the SAME values into
cells that do not match, resubmits, and reads back again. It is the repair
half of run_pipeline_autonomous on its own.

Expected values come from one of:
    --from-db [--hours N]     latest mlp_order_log row per product/date written
                              in the last N hours (default 6) — use on the Beelink
    --expected-json FILE      {"<product_id>": {"<YYYY-MM-DD>": <adj>, ...}, ...}

Usage:
    python -m tests.verify_repair_hub --from-db --no-repair
    python -m tests.verify_repair_hub --from-db
    python -m tests.verify_repair_hub --expected-json /path/expected.json --product 500107
"""

import sys
import json
import argparse
import logging

sys.path.insert(0, '.')

import tests.run_pipeline_autonomous as R
from tests.run_pipeline_autonomous import (
    OrderHubScraper, HUB_STORE_ID, STORE_ID, ALL_PRODUCTS,
    MAX_VERIFY_REPAIR_ROUNDS, _verify_product_writes, _repair_unverified,
    _in_submit_blackout, _ensure_week,
)

logger = logging.getLogger('levaintron-pipeline')


def expected_from_db(hours):
    from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
    db = get_database()
    try:
        db.cursor.execute('''
            SELECT DISTINCT ON (product_id, delivery_date)
                   product_id, delivery_date, adj_value
            FROM mlp_order_log
            WHERE store_id = %s
              AND created_at >= NOW() - (%s || ' hours')::interval
              AND hub_action IN ('submitted', 'written')
              AND delivery_date >= to_char(CURRENT_DATE, 'YYYY-MM-DD')
            ORDER BY product_id, delivery_date, created_at DESC
        ''', (STORE_ID, str(hours)))
        expected = {}
        for r in db.cursor.fetchall():
            expected.setdefault(r['product_id'], {})[r['delivery_date']] = int(r['adj_value'] or 0)
        return expected
    finally:
        db.close()


def run(expected, repair=True, headless=True):
    """expected: {pid: {date: adj}}. Returns a summary dict."""
    scraper = OrderHubScraper(headless=headless)
    all_decs = {}
    try:
        if not scraper.setup_driver():
            return {'success': False, 'error': 'Chrome driver failed'}
        if not scraper.navigate_to_ordering_hub():
            return {'success': False, 'error': f"HUB navigation failed ({getattr(scraper, 'last_block_kind', None)})"}
        if not scraper.switch_to_store(HUB_STORE_ID):
            return {'success': False, 'error': 'Store switch failed'}

        start_week, _ = scraper.get_current_week_number()
        results = {}
        unverified = {}
        for pid, by_date in expected.items():
            decs = [{'product_id': pid, 'delivery_date': d, 'final_decision': int(q),
                     'hub_action': 'submitted'} for d, q in sorted(by_date.items())]
            all_decs[pid] = decs
            logger.info(f"\nVerifying {pid} — {ALL_PRODUCTS.get(pid, pid)}...")
            week = start_week
            bad = _verify_product_writes(scraper, pid, decs, week)
            # Dates past the current view (Fri/Sat long-lead writes) live one week on.
            off_view = [d for d in bad if d.get('verify_col') is None]
            if off_view and start_week:
                logger.info(f"  {len(off_view)} date(s) not adjustable on week {start_week} — checking week {start_week + 1}")
                still_off = _verify_product_writes(scraper, pid, off_view, start_week + 1)
                if len(still_off) < len(off_view):
                    week = start_week + 1
                bad = [d for d in bad if d.get('verified') is False]
                _ensure_week(scraper, start_week)
            results[pid] = {'write_week': week}
            if bad:
                unverified[pid] = bad

        first_pass = {pid: [d['delivery_date'] for d in bad] for pid, bad in unverified.items()}

        if repair:
            for round_no in range(1, MAX_VERIFY_REPAIR_ROUNDS + 1):
                if not unverified:
                    break
                if _in_submit_blackout():
                    logger.warning("Inside HUB submit blackout (~12:00–12:45) — not starting a repair round")
                    break
                unverified, rewrote = _repair_unverified(scraper, unverified, results, round_no)
                if not rewrote:
                    break
    finally:
        try:
            scraper.close()
        except Exception:
            pass

    cells = [d for decs in all_decs.values() for d in decs]
    summary = {
        'success': True,
        'cells': len(cells),
        'verified': sum(1 for d in cells if d.get('verified') is True),
        'mismatched_first_pass': first_pass,
        'repaired': [(d['product_id'], d['delivery_date'], d['final_decision'])
                     for d in cells if d.get('verified') is True and d.get('repair_attempts')],
        # Adjustable cell showing a different value — a real mismatch.
        'still_unverified': [(d['product_id'], d['delivery_date'], d['final_decision'])
                             for d in cells if d.get('verified') is not True
                             and d.get('verify_col') is not None],
        # No adjustable cell to read (locked at F.O.=0, or off the view) — cannot be checked or repaired.
        'not_checkable': [(d['product_id'], d['delivery_date'], d['final_decision'])
                          for d in cells if d.get('verified') is not True
                          and d.get('verify_col') is None],
    }
    logger.info(f"\n{'='*60}")
    logger.info(f"VERIFY/REPAIR COMPLETE — {summary['verified']}/{summary['cells']} cells verified, "
                f"{len(summary['repaired'])} repaired, {len(summary['still_unverified'])} still unverified, "
                f"{len(summary['not_checkable'])} not checkable (locked/off view)")
    for pid, date, qty in summary['still_unverified']:
        logger.warning(f"  STILL NOT VERIFIED: {pid} {date} expected ADJ={qty}")
    logger.info(f"{'='*60}")
    return summary


def main():
    ap = argparse.ArgumentParser(description='Standalone HUB verify + repair (no MLP)')
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--from-db', action='store_true', help='expected values from mlp_order_log')
    src.add_argument('--expected-json', help='file with {product_id: {date: adj}}')
    ap.add_argument('--hours', type=float, default=6, help='--from-db look-back window (default 6)')
    ap.add_argument('--product', nargs='+', default=None, help='limit to these product IDs')
    ap.add_argument('--no-repair', action='store_true', help='read and report only — never write or submit')
    ap.add_argument('--visible', action='store_true', help='visible Chrome')
    args = ap.parse_args()

    if args.from_db:
        expected = expected_from_db(args.hours)
    else:
        with open(args.expected_json) as f:
            expected = json.load(f)
    if args.product:
        expected = {p: v for p, v in expected.items() if p in set(args.product)}
    if not expected:
        logger.error("No expected values to verify — nothing to do")
        return 2

    n = sum(len(v) for v in expected.values())
    logger.info(f"Verify{'' if args.no_repair else ' + repair'}: {n} cell(s) across {len(expected)} product(s)")
    summary = run(expected, repair=not args.no_repair, headless=not args.visible)
    print(json.dumps(summary, indent=2, default=str))
    if not summary.get('success'):
        return 1
    return 0 if not summary.get('still_unverified') else 3


if __name__ == '__main__':
    sys.exit(main())
