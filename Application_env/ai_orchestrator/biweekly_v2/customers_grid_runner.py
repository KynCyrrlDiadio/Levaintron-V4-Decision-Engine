#!/usr/bin/env python3
"""
Biweekly Manager v2 — product-major run on HUB's Customers grid.

Why
---
v1 (`biweekly_manager.run_biweekly_pipeline`) is store-major on the Products
view: switch store → for each product: search, read the one-store grid,
write. That costs one grid read per store × product (96 reads for the
2026-10-28 roster, ~28 min). The Customers view shows ONE product with EVERY
store as a row, so one parse per product covers all stores: 33 reads, and
no store switching at all. Row-scoped read/write comes from the Tray
Balancer's `CustomersGridScraper`, already live-verified on this route.

What is reused from v1 (imported, not copied)
---------------------------------------------
BIWEEKLY_PRODUCTS / STORE_ORDER / STORE_NAMES, ISO-parity rules, per-group
`parity`, `week_offset` test mode, token maintenance + creation, and the
submit-counter semantics (yellow = too many pending → refuse).

Submit batching
---------------
One submit per CATEGORY (BATCH_PLAN: loaves+bagels, tortillas, mock_up), with SUBMIT_BATCH_CAP as a safety valve. Each submit is verified
by reopening the popup (the badge is stale after a submit). HUB reloads
after a submit, so the product/page-size are re-selected automatically.

Dry run
-------
Unlike v1, a dry run DOES navigate: it selects every product, parses every
grid and reports per cell whether it would write / is already set / is not
adjustable. It never writes and never submits. Use it as the probe.
"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

try:
    from ..biweekly_manager import (
        BIWEEKLY_PRODUCTS, STORE_ORDER, STORE_NAMES,
        get_target_monday, get_target_weekday, is_order_week,
        active_units, active_store_writes,
        _get_token_parser, run_biweekly_maintenance, create_biweekly_delivery_tokens,
        tracks_tokens, any_tracks_tokens,
        SUBMIT_SETTLE_SECONDS, SUBMIT_MAX_ATTEMPTS,
    )
    from ..customers_grid_tools import CustomersGridScraper, CustomersGridError, SEL_WEEK_SELECT
except ImportError:  # bare-script execution from ai_orchestrator/
    from biweekly_manager import (  # type: ignore
        BIWEEKLY_PRODUCTS, STORE_ORDER, STORE_NAMES,
        get_target_monday, get_target_weekday, is_order_week,
        active_units, active_store_writes,
        _get_token_parser, run_biweekly_maintenance, create_biweekly_delivery_tokens,
        tracks_tokens, any_tracks_tokens,
        SUBMIT_SETTLE_SECONDS, SUBMIT_MAX_ATTEMPTS,
    )
    from customers_grid_tools import CustomersGridScraper, CustomersGridError, SEL_WEEK_SELECT  # type: ignore

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

logger = logging.getLogger('levaintron-biweekly-v2')

ROUTE = '7001'
PAGE_SIZE = 35                 # route 7001 has ~29 customers; default page is 10

# Submit once per CATEGORY (user 2026-10-28: tortillas in one submit, Mock up in
# one submit; donuts and pastries removed from the roster 2026-11-29).
# Products not listed fall into a trailing 'other' batch.
# Largest batch = tortillas, 41 cells on an even week (46 was green in July;
# 102 was refused yellow). SUBMIT_BATCH_CAP is a safety valve inside a batch.
BATCH_PLAN = [
    ('loaves+bagels', ['500301', '500302', '500303', '500304', '500305', '500306', '500322',
                        '500307', '500308', '500309']),
    ('tortillas',     ['500310', '500311', '500312', '500313', '500314', '500315', '500316',
                       '500317', '500318', '500319', '500320', '500321']),
    ('mock_up',           ['500323', '500327', '500324', '500325', '500326']),
]
SUBMIT_BATCH_CAP = 45          # never let a single pending batch exceed this


# ─── Scraper extension ─────────────────────────────────────────────────────────

class BiweeklyCustomersScraper(CustomersGridScraper):
    """CustomersGridScraper + week selection + verified batch submit."""

    def ensure_week(self, week_num: int) -> bool:
        """Select ISO week `week_num` in the Customers view's Week mat-select.
        Option text is '44 (Current)' / '45' — `_select_mat_option` compares
        the part before '(' so plain str(week_num) matches both forms."""
        try:
            sel = WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SEL_WEEK_SELECT)))
        except Exception as e:
            logger.error(f"Week select not found: {e}")
            return False
        ok = self._select_mat_option(sel, str(week_num), label='Week')
        if ok:
            time.sleep(2)
            self._wait_for_overlays_gone(timeout=20, label='week change')
        return ok

    def current_week_text(self) -> str:
        try:
            return (self.driver.find_element(By.CSS_SELECTOR, SEL_WEEK_SELECT).text or '').strip()
        except Exception:
            return ''

    def submit_batch(self, label: str) -> dict:
        """
        Submit everything pending on the page and VERIFY BY REOPENING THE
        POPUP. The counter badge does not refresh after a submit on the
        Customers view (observed 2026-10-28: badge still showed 20 after a
        confirmed 20-order submit; reopening the popup showed 0 orders). So:

            attempt 1: click counter → popup lists N orders → confirm → settle
            attempt 2: click counter again → popup EMPTY  ⇒ committed (success)
                                           → popup lists N ⇒ the Bread Store Demo Submit
                                             click was dropped → confirm again
            ... up to SUBMIT_MAX_ATTEMPTS

        A yellow badge before the first click = HUB refusing an oversized
        batch → hard failure, nothing clicked.
        After a confirmed submit HUB reloads the hub; page/product state is
        reset so the caller re-selects the next product.
        """
        out = {'success': False, 'orders': 0, 'before': None, 'after': None,
               'error': None, 'attempts': 0, 'confirmed_attempts': 0}
        self._wait_for_overlays_gone(timeout=20, label=f'submit {label}')
        before = self.read_submit_counter()
        out['before'] = before
        logger.info(f"  [{label}] submit counter badge: count={before.get('count')} "
                    f"colour={before.get('colour')} (badge may be stale)")
        if before.get('colour') == 'yellow':
            out['error'] = (f"counter YELLOW ({before.get('count')} pending) — "
                            f"batch too large for HUB")
            logger.error(f"  [{label}] {out['error']}")
            return out

        for attempt in range(1, SUBMIT_MAX_ATTEMPTS + 1):
            out['attempts'] = attempt
            self._wait_for_overlays_gone(timeout=20, label=f'submit {label} #{attempt}')
            res = self.click_green_submit_button()
            if not res.get('success'):
                out['error'] = res.get('error', 'counter click failed')
                logger.error(f"  [{label}] attempt {attempt}: {out['error']}")
                return out
            empty = res.get('no_orders') or not res.get('popup_appeared')
            if empty:
                if attempt == 1:
                    out.update(success=True, error='nothing pending')
                    logger.info(f"  [{label}] nothing pending — no submit needed")
                else:
                    out['success'] = True
                    logger.info(f"  [{label}] verified: popup empty after submit "
                                f"({out['orders']} orders committed)")
                    self.on_customers_page = False
                    self.current_product = None
                self._wait_for_overlays_gone(timeout=10, label='dismiss empty popup')
                return out

            orders = res.get('orders', [])
            if attempt == 1:
                out['orders'] = len(orders)
                logger.info(f"  [{label}] confirmation popup: {len(orders)} changed orders")
            else:
                logger.warning(f"  [{label}] attempt {attempt}: popup still lists "
                               f"{len(orders)} orders — previous Submit click was dropped; confirming again")

            confirm = self.confirm_popup_submit()
            if not confirm.get('success'):
                out['error'] = confirm.get('error', 'confirm failed')
                logger.error(f"  [{label}] confirm failed: {out['error']}")
                return out
            out['confirmed_attempts'] += 1
            if confirm.get('second_dialog'):
                logger.info(f"  [{label}] Bread Store Demo second confirmation dialog handled")
            logger.info(f"  [{label}] waiting {SUBMIT_SETTLE_SECONDS}s for HUB to reload...")
            time.sleep(SUBMIT_SETTLE_SECONDS)
            self._wait_for_overlays_gone(timeout=30, label='post-submit')
            # loop → next attempt reopens the popup to verify

        out['error'] = f"popup never came back empty after {SUBMIT_MAX_ATTEMPTS} attempts"
        logger.error(f"  [{label}] {out['error']}")
        return out


# ─── Planning ──────────────────────────────────────────────────────────────────

# ─── Post-submit verify + repair (shared with the TriWeek manager) ───────────

# Extra rewrite+resubmit rounds for cells that read back wrong after the
# submit. 0 = verify and report only.
VERIFY_REPAIR_ROUNDS = int(os.environ.get('BIWEEKLY_VERIFY_REPAIR_ROUNDS', '2'))
# HUB's order bot disables submit ~12:00–12:45; no repair write/submit then.
_SUBMIT_BLACKOUT = (11 * 60 + 55, 12 * 60 + 50)


def _in_submit_blackout(now=None) -> bool:
    now = now or datetime.now()
    return _SUBMIT_BLACKOUT[0] <= now.hour * 60 + now.minute < _SUBMIT_BLACKOUT[1]


def verify_and_repair_written_cells(scraper, results: Dict[str, dict], nav_week: int,
                                    route: str = None, page_size: int = None,
                                    max_rounds: int = None) -> dict:
    """
    Re-read every cell this run WROTE (results rows with 'previous_adj') after
    the submits, and repair the ones the grid does not show: rewrite the SAME
    quantity, submit, read back again — up to `max_rounds` extra rounds.

    Mutates the rows in `results`: 'verified' True/False, 'grid_adj' (what the
    grid showed last), 'repaired' True when a rewrite was needed. A cell that
    has locked since the write counts as verified when its F.O. equals the qty.
    Returns {'checked', 'verified', 'repaired', 'unverified', 'rounds', 'submit_log'}.
    Never raises.
    """
    route = route or ROUTE
    page_size = page_size or PAGE_SIZE
    max_rounds = VERIFY_REPAIR_ROUNDS if max_rounds is None else max_rounds
    out = {'checked': 0, 'verified': 0, 'repaired': 0, 'unverified': 0, 'rounds': 0, 'submit_log': []}

    remaining = [(k, v) for k, v in results.items()
                 if v.get('success') and 'previous_adj' in v and not v.get('dry_run')]
    out['checked'] = len(remaining)
    if not remaining:
        return out

    logger.info(f"\n  ── Post-submit verification: {len(remaining)} written cell(s) ──")
    try:
        for round_no in range(0, max_rounds + 1):
            can_repair = round_no < max_rounds and not _in_submit_blackout()
            if round_no < max_rounds and not can_repair:
                logger.warning("    Inside HUB submit blackout (~12:00–12:45) — verifying only, no repair")
            still, rewrote = [], 0
            by_pid: Dict[str, list] = {}
            for k, v in remaining:
                by_pid.setdefault(str(v.get('product') or k.split('_')[1]), []).append((k, v))

            for pid, cells in by_pid.items():
                grid = None
                try:
                    if (scraper.navigate_to_customers_page() and scraper.ensure_route(route)
                            and scraper.ensure_week(nav_week) and scraper.select_product(pid)):
                        scraper.ensure_week(nav_week)
                        scraper.set_items_per_page(page_size)
                        grid = scraper.read_grid(pid)
                except CustomersGridError as e:
                    logger.error(f"    [{pid}] verify grid read failed: {e}")
                if grid is None:
                    logger.error(f"    [{pid}] could not re-read grid — {len(cells)} cell(s) NOT VERIFIED")
                    for k, v in cells:
                        v['verified'] = False
                        still.append((k, v))
                    continue

                pos_by_date = {h['date'].isoformat(): i for i, h in enumerate(grid['headers'])}
                for k, v in cells:
                    qty = int(v.get('qty') or 0)
                    who = f"{pid} {v.get('store_name') or v.get('store_id')} {v.get('date')}"
                    pos = pos_by_date.get(str(v.get('date')))
                    block = grid['blocks'].get(v.get('store_id'))
                    cell = None
                    if pos is not None and block is not None and pos < len(block['cells']):
                        cell = block['cells'][pos]
                    seen = cell.get('adj') if cell else None
                    v['grid_adj'] = seen
                    ok = cell is not None and (
                        (cell.get('adjustable') and seen == qty)
                        or (cell.get('locked') and qty > 0 and cell.get('fo') == qty))
                    if ok:
                        v['verified'] = True
                        if v.get('repair_rounds'):
                            v['repaired'] = True
                        logger.info(f"    {who}: VERIFIED (ADJ={qty})"
                                    + (" after repair" if v.get('repaired') else ""))
                        continue
                    v['verified'] = False
                    logger.warning(f"    {who}: NOT VERIFIED (expected={qty}, grid shows {seen})")
                    still.append((k, v))
                    if can_repair and cell is not None and cell.get('adjustable'):
                        wr = scraper.write_adj_for_store(pid, v['store_id'], pos, qty, grid)
                        v['repair_rounds'] = round_no + 1
                        if wr.get('success'):
                            rewrote += 1
                            logger.info(f"    {who}: re-wrote ADJ={qty} (repair round {round_no + 1})")
                        else:
                            logger.error(f"    {who}: re-write FAILED — {wr.get('error')}")

            remaining = still
            if not remaining or not can_repair or rewrote == 0:
                break
            out['rounds'] = round_no + 1
            sub = scraper.submit_batch(f'verify repair {round_no + 1}')
            out['submit_log'].append({'label': f'verify repair {round_no + 1}', **sub})
            if not sub.get('success'):
                logger.warning(f"    repair submit not confirmed ({sub.get('error')}) — reading back anyway")
    except Exception as e:
        logger.error(f"  Post-submit verification crashed (non-fatal): {e}", exc_info=True)

    written_rows = [v for v in results.values() if v.get('success') and 'previous_adj' in v]
    out['verified'] = sum(1 for v in written_rows if v.get('verified') is True)
    out['repaired'] = sum(1 for v in written_rows if v.get('repaired'))
    out['unverified'] = sum(1 for v in written_rows if v.get('verified') is not True)
    logger.info(f"  Verification: {out['verified']}/{out['checked']} verified "
                f"({out['repaired']} repaired), {out['unverified']} NOT VERIFIED")
    return out


def plan_product(product_id: str, cfg: dict, even_week: bool, target_monday,
                 monday_offset: int, week_offset: int,
                 only_stores: Optional[List[str]] = None) -> List[dict]:
    """[(store_id, group, qty, target_date, offset_days)] for this product on this run,
    in STORE_ORDER, honouring per-group parity and the test-mode store filter."""
    plan = []
    for store_id in STORE_ORDER:
        if only_stores and store_id not in only_stores:
            continue
        for grp_name, qty, t_date, t_off in active_store_writes(
                cfg, store_id, even_week, target_monday, monday_offset, week_offset):
            plan.append({'store_id': store_id, 'store_name': STORE_NAMES.get(store_id, store_id),
                         'group': grp_name, 'qty': qty, 'date': t_date, 'offset_days': t_off})
    return plan


# ─── Main run ──────────────────────────────────────────────────────────────────

def run_biweekly_customers_grid(scraper: BiweeklyCustomersScraper,
                                dry_run: bool = False,
                                force_order: bool = False,
                                force_odd: bool = False,
                                week_offset: int = 0,
                                only_stores: Optional[List[str]] = None,
                                only_products: Optional[List[str]] = None,
                                batch_cap: int = SUBMIT_BATCH_CAP) -> dict:
    logger.info("=" * 60)
    logger.info("BIWEEKLY PIPELINE v2 — Customers grid (product-major)")
    logger.info("=" * 60)

    # ── 1. Daily token maintenance (same as v1) ───────────────────────────────
    logger.info("Running daily token maintenance for biweekly products...")
    try:
        token_parser = _get_token_parser() if any_tracks_tokens() else None
        if token_parser is None:
            logger.info("  Token tracking is off for all biweekly products — skipped")
        for pid, cfg in (BIWEEKLY_PRODUCTS.items() if token_parser is not None else ()):
            if tracks_tokens(cfg):
                run_biweekly_maintenance(token_parser, pid)
    except Exception as e:
        logger.warning(f"Token maintenance error (non-fatal): {e}")
        token_parser = None

    # ── 2. Week / parity ──────────────────────────────────────────────────────
    target_date, offset_days, iso_week = get_target_monday(week_offset)
    ordering = is_order_week(iso_week)
    if force_order and force_odd:
        raise ValueError("force_order and force_odd are mutually exclusive")
    even_week = (ordering or force_order) and not force_odd
    nav_week = (target_date - timedelta(days=7)).isocalendar()[1]
    logger.info(f"  Today:         {datetime.now().strftime('%Y-%m-%d %A')}")
    logger.info(f"  Target Monday: {target_date}  (+{offset_days} days)  ISO {iso_week} "
                f"— {'EVEN → ORDER' if even_week else 'ODD'}"
                f"{'  [FORCE_ORDER]' if force_order else ''}{'  [FORCE_ODD]' if force_odd else ''}")
    if week_offset:
        logger.warning(f"  [WEEK_OFFSET={week_offset:+d}] TEST MODE — writes are REAL")
    if only_stores:
        logger.warning(f"  [ONLY_STORES] {only_stores}")
    if only_products:
        logger.warning(f"  [ONLY_PRODUCTS] {only_products}")
    logger.info(f"  HUB week paginator target: {nav_week}")
    if dry_run:
        logger.info("  Mode: DRY RUN — navigates and reads, never writes or submits")

    # ── 3. Products in scope ─────────────────────────────────────────────────
    products = {pid: cfg for pid, cfg in BIWEEKLY_PRODUCTS.items()
                if active_units(cfg, even_week) > 0
                and (not only_products or pid in only_products)}
    if not products:
        logger.info("SKIP WEEK — nothing to order.")
        return {'success': True, 'order_week': even_week, 'target_monday': str(target_date),
                'iso_week': iso_week, 'written': 0, 'unchanged': 0, 'failed': 0,
                'submits_ok': 0, 'submits_failed': 0, 'results': {}, 'products': 0}

    # ── 4. Navigate once ─────────────────────────────────────────────────────
    if not scraper.navigate_to_customers_page():
        return {'success': False, 'error': 'customers page unavailable', 'written': 0,
                'unchanged': 0, 'failed': 0, 'submits_ok': 0, 'submits_failed': 0,
                'order_week': even_week, 'target_monday': str(target_date), 'iso_week': iso_week,
                'results': {}, 'products': len(products)}
    if not scraper.ensure_route(ROUTE):
        return {'success': False, 'error': f'route {ROUTE} not selectable', 'written': 0,
                'unchanged': 0, 'failed': 0, 'submits_ok': 0, 'submits_failed': 0,
                'order_week': even_week, 'target_monday': str(target_date), 'iso_week': iso_week,
                'results': {}, 'products': len(products)}

    results: Dict[str, dict] = {}
    written = unchanged = failed = 0
    pending = 0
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

    # ── 5. Product-major loop, grouped by submit batch ────────────────────────
    planned = {pid: pl for pid in products
               if (pl := plan_product(pid, products[pid], even_week, target_date,
                                      offset_days, week_offset, only_stores))}
    batches: List[Tuple[str, List[str]]] = []
    seen = set()
    for label, skus in BATCH_PLAN:
        members = [p for p in skus if p in planned]
        seen.update(skus)
        if members:
            batches.append((label, members))
    leftovers = [p for p in planned if p not in seen]
    if leftovers:
        batches.append(('other', leftovers))
    logger.info("  Submit batches: " + "; ".join(
        f"{lbl} ({len(m)} products, {sum(len(planned[p]) for p in m)} cells)" for lbl, m in batches))

    n = 0
    sequence = [(lbl, pid, i == len(members) - 1)
                for lbl, members in batches for i, pid in enumerate(members)]
    for batch_label, pid, last_in_batch in sequence:
        if aborted:
            break
        cfg = products[pid]
        plan = planned[pid]
        n += 1
        name = cfg['name']
        logger.info(f"\n  ── [{n}/{len(planned)}] {pid} | {name} — {len(plan)} cell(s) [{batch_label}] ──")
        t_prod = time.time()

        # (Re)select product; after a submit the hub has reloaded.
        if not scraper.navigate_to_customers_page() or not scraper.ensure_route(ROUTE):
            logger.error("    Customers page/route lost — aborting run")
            aborted = True
            break
        if not scraper.ensure_week(nav_week):
            logger.error(f"    Could not select HUB week {nav_week} — skipping product")
            for p in plan:
                results[f"{p['store_id']}_{pid}_{p['date']}"] = {
                    'success': False, 'error': f'week {nav_week} not selectable', **p, 'date': str(p['date'])}
                failed += 1
            continue
        if not scraper.select_product(pid):
            logger.error(f"    Product {pid} not selectable — skipping")
            for p in plan:
                results[f"{p['store_id']}_{pid}_{p['date']}"] = {
                    'success': False, 'error': 'product not selectable', **p, 'date': str(p['date'])}
                failed += 1
            continue
        # Week select may re-render on product change; cheap idempotent re-check.
        scraper.ensure_week(nav_week)
        scraper.set_items_per_page(PAGE_SIZE)

        try:
            grid = scraper.read_grid(pid)
        except CustomersGridError as e:
            logger.error(f"    Grid read failed: {e}")
            for p in plan:
                results[f"{p['store_id']}_{pid}_{p['date']}"] = {
                    'success': False, 'error': f'grid read: {e}', **p, 'date': str(p['date'])}
                failed += 1
            continue

        headers = grid['headers']
        pos_by_date = {h['date']: i for i, h in enumerate(headers)}
        visible = [h['date'].isoformat() for h in headers]
        logger.info(f"    grid: {len(grid['blocks'])} stores, dates {visible[0]}..{visible[-1]}, "
                    f"week sel '{scraper.current_week_text()}'")

        for p in plan:
            key = f"{p['store_id']}_{pid}_{p['date']}"
            base = {**p, 'date': str(p['date']), 'product': pid}
            pos = pos_by_date.get(p['date'])
            block = grid['blocks'].get(p['store_id'])
            if pos is None:
                err = f"target {p['date']} not on grid (visible {visible[0]}..{visible[-1]})"
                logger.error(f"    {p['store_name']}: {err}")
                results[key] = {'success': False, 'error': err, **base}; failed += 1
                continue
            if block is None:
                err = f"store row {p['store_id']} not on grid"
                logger.error(f"    {p['store_name']}: {err}")
                results[key] = {'success': False, 'error': err, **base}; failed += 1
                continue
            cell = block['cells'][pos] if pos < len(block['cells']) else None
            if cell is None or not cell.get('adjustable'):
                err = f"{p['date']} ({headers[pos]['dow']}) not adjustable on this row"
                logger.error(f"    {p['store_name']}: {err}")
                results[key] = {'success': False, 'error': err, **base}; failed += 1
                continue
            if cell['adj'] == p['qty']:
                logger.info(f"    {p['store_name']}: {p['date']} already ADJ={p['qty']} — unchanged")
                results[key] = {'success': True, 'unchanged': True, 'current_adj': cell['adj'], **base}
                unchanged += 1
                continue
            if dry_run:
                logger.info(f"    {p['store_name']}: DRY RUN would write ADJ={p['qty']} on {p['date']} "
                            f"(current ADJ={cell['adj']}, S.O.={cell['so']})")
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

        if pending > 0 and (last_in_batch or pending >= batch_cap):
            why = f"batch '{batch_label}'" if last_in_batch else f"cap {batch_cap} reached in '{batch_label}'"
            if not _do_submit(why):
                last = submit_log[-1]
                if (last.get('before') or {}).get('colour') == 'yellow':
                    logger.error("  Aborting — HUB pending queue is YELLOW. Submit manually, then re-run.")
                    aborted = True
                    break

    # ── 6. Final submit ──────────────────────────────────────────────────────
    if not aborted:
        _do_submit('final')

    # ── 6b. Read every written cell back; rewrite + resubmit what did not land ─
    verify = {'checked': 0, 'verified': 0, 'repaired': 0, 'unverified': 0, 'rounds': 0, 'submit_log': []}
    if not dry_run and not aborted and written > 0 and submits_failed == 0:
        verify = verify_and_repair_written_cells(scraper, results, nav_week, ROUTE, PAGE_SIZE)

    logger.info(f"\nv2 write phase: {written} written, {unchanged} unchanged, {failed} failed; "
                f"submits {submits_ok} ok / {submits_failed} failed; "
                f"elapsed {(time.time() - t_run) / 60:.1f} min")

    # ── 7. Tokens (same semantics as v1; non-fatal) ──────────────────────────
    submit_confirmed = dry_run or (submits_failed == 0 and not aborted and (written == 0 or submits_ok > 0))
    if submit_confirmed and token_parser is not None and not dry_run and written > 0:
        logger.info(f"\nCreating delivery tokens for {target_date}...")
        for pid, cfg in products.items():
            if not tracks_tokens(cfg):
                continue
            units = active_units(cfg, even_week)
            if units <= 0:
                continue
            try:
                create_biweekly_delivery_tokens(token_parser, pid, target_date, units)
            except Exception as e:
                logger.error(f"  [{pid}] token creation raised (non-fatal): {e}")

    logger.info("=" * 60)
    logger.info("BIWEEKLY PIPELINE v2 COMPLETE")
    logger.info("=" * 60)
    return {
        'success': failed == 0 and submits_failed == 0 and not aborted and verify['unverified'] == 0,
        'verify': verify,
        'order_week': even_week,
        'target_monday': str(target_date),
        'iso_week': iso_week,
        'products': len(products),
        'written': written,
        'unchanged': unchanged,
        'failed': failed,
        'submits_ok': submits_ok,
        'submits_failed': submits_failed,
        'submit_log': submit_log,
        'aborted': aborted,
        'results': results,
    }


# ─── CLI ───────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description='Biweekly Manager v2 — Customers-grid navigation')
    ap.add_argument('--visible', action='store_true', help='show Chrome (default headless-style)')
    ap.add_argument('--dry-run', action='store_true', help='navigate + read, never write/submit')
    ap.add_argument('--force-order', action='store_true', help='treat as EVEN week (testing)')
    ap.add_argument('--force-odd', action='store_true', help='treat as ODD week (testing)')
    ap.add_argument('--week-offset', type=int, default=0, metavar='N', help='TESTING: shift target +N weeks')
    ap.add_argument('--only-store', action='append', default=None, metavar='STORE_ID')
    ap.add_argument('--only-product', action='append', default=None, metavar='SKU')
    ap.add_argument('--batch-cap', type=int, default=SUBMIT_BATCH_CAP,
                    help=f'safety: submit early if a batch reaches N pending (default {SUBMIT_BATCH_CAP})')
    ap.add_argument('--email', action='store_true',
                    help='email the run summary afterwards (same email the daemon sends)')
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s',
                        datefmt='%Y-%m-%d %H:%M:%S')
    logger.info(f"Biweekly v2 starting: visible={args.visible} dry_run={args.dry_run} "
                f"force_order={args.force_order} force_odd={args.force_odd} "
                f"week_offset={args.week_offset} only_store={args.only_store} "
                f"only_product={args.only_product} batch_cap={args.batch_cap}")

    scraper = BiweeklyCustomersScraper(headless=not args.visible, route=ROUTE)
    rc = 1
    try:
        result = run_biweekly_customers_grid(
            scraper, dry_run=args.dry_run, force_order=args.force_order, force_odd=args.force_odd,
            week_offset=args.week_offset, only_stores=args.only_store,
            only_products=args.only_product, batch_cap=args.batch_cap)
        logger.info("\nRESULT: " + ", ".join(
            f"{k}={result[k]}" for k in ('success', 'order_week', 'target_monday', 'iso_week',
                                         'products', 'written', 'unchanged', 'failed',
                                         'submits_ok', 'submits_failed', 'aborted') if k in result))
        bad = {k: v for k, v in result.get('results', {}).items() if not v.get('success')}
        if bad:
            logger.info("Failures:")
            for k, v in bad.items():
                logger.info(f"  {k}: {v.get('error')}")
        rc = 0 if result.get('success') else 1
        if args.email:
            try:
                from ..biweekly_notifier import send_biweekly_summary
            except ImportError:
                from biweekly_notifier import send_biweekly_summary  # type: ignore
            send_biweekly_summary(result, mode='dry_run' if args.dry_run else 'live', nav='customers')
    except Exception as e:
        logger.exception(f"Biweekly v2 crashed: {e}")
    finally:
        try:
            scraper.close()
        except Exception:
            pass
    return rc


if __name__ == '__main__':
    sys.exit(main())
