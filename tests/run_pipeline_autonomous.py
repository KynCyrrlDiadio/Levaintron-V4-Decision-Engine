#!/usr/bin/env python3
"""
Levaintron Autonomous Pipeline Runner

Fully non-interactive, headless pipeline execution for systemd/cron.
No manual inputs, no confirmations — runs deterministically.

Usage:
    python -m tests.run_pipeline_autonomous
    python -m tests.run_pipeline_autonomous --mode dry_run
    python -m tests.run_pipeline_autonomous --mode live --product 500101
    python -m tests.run_pipeline_autonomous --all-products

Environment:
    PIPELINE_MODE=live|dry_run   (default: live)
    PIPELINE_PRODUCT=500101      (default: 500101)
"""

try:
    import importlib as _sig_il
    for _sig_mod in ("test_env.load_pipeline", "Application_env.ai_orchestrator.test_env.load_pipeline"):
        try:
            _sig_il.import_module(_sig_mod).mark("run_pipeline_autonomous")
            break
        except Exception:
            continue
except Exception:
    pass

import sys
import os
import json
import time
import argparse
import logging
from datetime import datetime, timedelta

sys.path.insert(0, '.')

from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper
from Application_env.ai_orchestrator.mlp_inventory_bridge import MLPInventoryBridge
from Application_env.ai_orchestrator.returns_invoice_parser import ReturnsInvoiceParser
from Application_env.ai_orchestrator.pipeline_notifier import send_pipeline_summary, send_email
from Application_env.ai_orchestrator.mlp_kill_switch import get_disabled_products
from Application_env.ai_orchestrator import order_pins

STORE_ID = '70012004'
HUB_STORE_ID = '70012004'

# Post-submit repair: dates that read back NOT VERIFIED get the SAME decision
# rewritten + resubmitted, up to this many extra rounds. 0 disables the repair
# (verification still runs and reports).
MAX_VERIFY_REPAIR_ROUNDS = int(os.environ.get('PIPELINE_VERIFY_REPAIR_ROUNDS', '2'))

# HUB's own order bot disables the submit button daily ~12:00–12:45. No repair
# round is started inside this window (minutes since midnight, padded).
SUBMIT_BLACKOUT = (11 * 60 + 55, 12 * 60 + 50)

VALID_DELIVERY_DAYS = {0, 1, 3, 4}  # Mon=0, Tue=1, Thu=3, Fri=4

WEEK_SWITCH_DAYS = {4, 5}  # Fri=4, Sat=5 — days when extended read is needed

PRODUCT_LEAD_TIMES = {
    '500101': 3,
    '500107': 7,
    '500102': 3,
    '500103': 3,
    '500104': 3,
    '500105': 3,
    '500106': 3,
    '500108': 3,
    '500109': 3,
    '500110': 3,
    '500111': 7,
    '500112': 3,
    '500113': 3,
    '500116': 3,
    '500117': 3,
}


def _alert_pipeline_blocked(subject, body):
    """Email an actionable alert when the pipeline aborts before it can order.
    Best-effort: a mail failure must never crash the run. Reuses pipeline_notifier
    SMTP creds (auto-loaded from /etc/levaintron/env)."""
    try:
        ok = send_email(subject, body)
        logger.info(f"Failure alert email {'sent' if ok else 'NOT sent'}: {subject}")
    except Exception as e:
        logger.warning(f"Failure alert email error: {e}")

DEFAULT_PRODUCTS = ['500101', '500107', '500102', '500103', '500104', '500105', '500106', '500108', '500109', '500110', '500111', '500112', '500113', '500114', '500115', '500116', '500117']

ALL_PRODUCTS = {
    '500101': 'Mock up White 570G',
    '500107': 'Mock up Canada Rye 500G',
    '500102': 'Mock up Bread White 510G',
    '500103': 'Mock up Bread 100 PCT WW 675G',
    '500104': 'Mock up HD Original 12PK',
    '500105': 'Mock up HD Whole Wheat 12PK',
    '500106': 'Mock up Sausage Original 6PK',
    '500108': 'Mock up Sausage Sesame 6PK',
    '500109': 'Mock up Bagels Everything 6PK',
    '500110': 'Mock up Bagels Original 6PK',
    '500111': 'Mock up Canada Rye 900G',
    '500112': 'Mock up Tortilla Original 10IN 10PK',
    '500113': 'Mock up English Muffin Extra Crisp 6PK',
    '500114': 'Mock up Signature HB White 8PK',
    '500115': 'Mock up Sig Hamburger Gold 8PK',
    '500116': 'Mock up Ancient Grain WG 600G',
    '500117': 'Mock up WG Bread 12 Grain 600G',
}

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('levaintron-pipeline')

token_parser = ReturnsInvoiceParser(store_id=STORE_ID, enforce_return_days=False)


def run_pre_pipeline_maintenance(product_id):
    logger.info(f"Running token inventory maintenance for {product_id}...")

    expire_result = token_parser.expire_tokens(product_id)
    if expire_result.get('success'):
        matured_count = expire_result.get('tokens_matured_to_sold', 0)
        if matured_count > 0:
            logger.info(f"  {matured_count} tokens reached their shelf life — marked as sold")
    else:
        logger.warning(f"  Token maturity check failed: {expire_result.get('error')}")

    summary = token_parser.get_inventory_summary(product_id)
    if summary.get('success'):
        logger.info(f"  Token Inventory: {summary.get('in_stock', 0)} in_stock, "
                     f"{summary.get('sold', 0)} sold, {summary.get('returned', 0)} returned, "
                     f"{summary.get('expired', 0)} expired")
        logger.info(f"  14-day return rate: {summary.get('return_rate_14d', 0)}%")
        if summary.get('oldest_stock_date'):
            logger.info(f"  Stock age: oldest={summary['oldest_stock_date']}, newest={summary.get('newest_stock_date')}")
    else:
        logger.warning(f"  Could not read token inventory: {summary.get('error')}")
        logger.info("  MLP will use fallback inventory estimates")

    return summary


def sync_delivery_tokens_from_hub(product_id, delivered_dates):
    if not delivered_dates:
        logger.info(f"  No delivered dates from HUB for {product_id} — skipping token sync")
        return 0

    today_str = datetime.now().strftime('%Y-%m-%d')
    tokens_created = 0
    skipped = 0
    for dd in delivered_dates:
        date_str = dd.get('date')
        total = dd.get('total_delivered', 0)
        if total <= 0:
            continue

        if date_str != today_str:
            logger.info(f"  Skipping {date_str} — only syncing today's delivery ({today_str})")
            skipped += 1
            continue

        batch_id = f"HUB-DELIVERED-{date_str}-{product_id}"

        # Dedup on arrival DATE, not just batch_id: a delivery can already be in the DB
        # under another prefix (MANUAL-ADD-* from the dashboard, HUB-BIWEEKLY-*, a
        # legacy id). Cancelled rows count as "exists" on purpose — resync must never
        # resurrect a delivery the operator cancelled.
        existing = token_parser.get_tokens_by_arrival_date(product_id, date_str)
        if existing and len(existing) > 0:
            skipped += 1
            by_batch = {}
            for t in existing:
                by_batch.setdefault(t.get('batch_id') or '<null>', []).append(t.get('status'))
            desc = ', '.join(f"{b}: {len(s)} ({', '.join(sorted(set(s)))})" for b, s in by_batch.items())
            live = sum(1 for t in existing if t.get('status') != 'cancelled')
            if live != total:
                logger.warning(f"  {date_str} already has {live} live tokens but HUB reports "
                               f"{total} delivered — NOT syncing (manual review): {desc}")
            else:
                logger.info(f"  {date_str} already has {len(existing)} tokens — skipping ({desc})")
            continue

        result = token_parser.add_delivery_tokens(
            product_id=product_id,
            quantity=total,
            arrival_date=date_str,
            batch_id=batch_id,
        )
        if result.get('success'):
            logger.info(f"  Added {total} tokens from {date_str} "
                         f"(batch {batch_id}, expires {result.get('expiration_date')})")
            tokens_created += total
        else:
            logger.warning(f"  Failed to add tokens for {date_str}: {result.get('error')}")

    logger.info(f"  Token sync complete: {tokens_created} new tokens added, "
                 f"{skipped} batches already existed")
    return tokens_created


def create_delivery_tokens_for_verified_orders(decisions):
    today_str = datetime.now().strftime('%Y-%m-%d')
    tokens_created = 0
    for d in decisions:
        if not d.get('verified'):
            continue
        qty = d.get('final_decision', 0)
        if qty <= 0:
            continue

        delivery_date = d.get('delivery_date')
        if not delivery_date:
            continue

        if delivery_date > today_str:
            logger.info(f"  Skipping future token creation for {delivery_date} "
                         f"(qty={qty}) — will sync when delivered")
            continue

        pid = d.get('product_id', '500101')
        # Same convention as sync_delivery_tokens_from_hub so the two paths dedup
        # against each other (previously 'HUB-{date}-{sku}' — a third prefix that
        # the sync could not see, so a same-day delivery was created twice).
        batch_id = f"HUB-DELIVERED-{delivery_date}-{pid}"
        existing = token_parser.get_tokens_by_arrival_date(pid, delivery_date)
        if existing and len(existing) > 0:
            logger.info(f"  {delivery_date} already has {len(existing)} tokens for {pid} — skipping")
            continue
        result = token_parser.add_delivery_tokens(
            product_id=pid,
            quantity=qty,
            arrival_date=delivery_date,
            batch_id=batch_id,
        )
        if result.get('success'):
            logger.info(f"  Created {qty} delivery tokens for {delivery_date} "
                         f"(batch {batch_id}, expires {result.get('expiration_date')})")
            tokens_created += qty
        else:
            logger.warning(f"  Failed to create tokens for {delivery_date}: {result.get('error')}")

    if tokens_created > 0:
        logger.info(f"  Total delivery tokens created: {tokens_created}")
    return tokens_created


def load_operator_pins(product_id):
    """Active operator pins for this product at this store as {date_str: qty}.

    Returns None when the order_pins table cannot be read. The caller must then
    leave the product's grid alone: every adjustable cell is rewritten each run,
    so running blind could overwrite a delivery the operator cancelled or fixed.
    """
    try:
        rows = order_pins.get_pins(product_id=product_id, store_id=STORE_ID)
        return {str(r['delivery_date'])[:10]: int(r['quantity']) for r in rows}
    except Exception as e:
        logger.error(f"Operator pins could not be read for {product_id} "
                     f"({type(e).__name__}: {e})")
        return None


def _in_submit_blackout(now=None):
    now = now or datetime.now()
    minutes = now.hour * 60 + now.minute
    return SUBMIT_BLACKOUT[0] <= minutes < SUBMIT_BLACKOUT[1]


def _ensure_week(scraper, week):
    """Put the browser on `week` if it is not already there (paginator is sticky)."""
    if not week:
        return
    current_week, _ = scraper.get_current_week_number()
    if current_week != week:
        logger.info(f"Navigating to week {week}...")
        scraper.navigate_to_week(week)
        scraper._wait_for_page_ready(timeout=15)
        time.sleep(2)


SUBMIT_MAX_ATTEMPTS = 3
SUBMIT_COUNTER_WAIT_S = 10   # seconds to wait for the pending counter to clear after a submit


def _open_dialog_texts(scraper):
    """Visible text of every open HUB dialog (trimmed) — for the log."""
    from selenium.webdriver.common.by import By
    texts = []
    try:
        for el in scraper.driver.find_elements(By.CSS_SELECTOR, 'mat-dialog-container'):
            if el.is_displayed():
                texts.append(' '.join((el.text or '').split())[:300])
    except Exception:
        pass
    return texts


def _clear_overlays(scraper, timeout=20, label='overlay'):
    """Wait until nothing covers the grid: the loading curtain (div.loading) or
    a dialog backdrop. A dialog left open with nothing loading is logged with
    its text and closed with Escape. Returns True once the grid is clickable.

    2027-01-01: a dialog left over after a submit made every repair write fail
    with 'element click intercepted', so the repair round never really ran."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.common.action_chains import ActionChains

    end = time.time() + timeout
    reported = False
    last = ''
    while time.time() < end:
        blocking = []
        try:
            if any(el.is_displayed() for el in scraper.driver.find_elements(By.CSS_SELECTOR, 'div.loading')):
                blocking.append('loading')
            if any(el.is_displayed() for el in
                   scraper.driver.find_elements(By.CSS_SELECTOR, '.cdk-overlay-backdrop-showing')):
                blocking.append('dialog')
        except Exception:
            pass
        if not blocking:
            if last:
                logger.info(f"[{label}] {last} cleared — grid is free")
            return True
        if blocking == ['dialog']:
            if not reported:
                for text in _open_dialog_texts(scraper) or ['(no readable text)']:
                    logger.warning(f"[{label}] dialog still open over the grid: {text}")
                reported = True
            try:
                ActionChains(scraper.driver).send_keys(Keys.ESCAPE).perform()
            except Exception:
                pass
        last = '+'.join(blocking)
        time.sleep(0.5)
    logger.error(f"[{label}] grid still covered by {last} after {timeout}s")
    return False


def _submit_and_confirm(scraper, write_weeks):
    """Click the green submit button and confirm the two-step popup.
    Returns {'ok': bool, 'error': str|None}.

    HUB sometimes drops the click on the final dialog and leaves the changes
    pending. After each attempt the pending-changes counter is read; while it
    still shows a number the dialog is closed and the submit is repeated (up to
    SUBMIT_MAX_ATTEMPTS). Whatever happens, the grid is left with no dialog
    over it so verification and repair can click cells."""
    if write_weeks:
        submit_week = max(write_weeks)
        current_week, _ = scraper.get_current_week_number()
        if current_week != submit_week:
            logger.info(f"Navigating to week {submit_week} where changes were written...")
            scraper.navigate_to_week(submit_week)
            scraper._wait_for_page_ready(timeout=15)
            time.sleep(2)
        else:
            logger.info(f"Already on week {submit_week} — ready to submit")

    logger.info("Clearing product filter before submit...")
    scraper.search_product('')
    time.sleep(2)

    outcome = {'ok': False, 'error': 'submit was not attempted'}
    for attempt in range(1, SUBMIT_MAX_ATTEMPTS + 1):
        submit_result = scraper.click_green_submit_button()

        if not submit_result.get('success') or not submit_result.get('popup_appeared'):
            err = submit_result.get('error', submit_result.get('message'))
            if attempt > 1 and not (scraper.read_submit_counter() or {}).get('count'):
                logger.info(f"Submit attempt {attempt}: nothing left pending — the earlier attempt went through")
                outcome = {'ok': True, 'error': None}
            else:
                logger.error(f"Submit button issue: {err}")
                outcome = {'ok': False, 'error': err}
            break

        orders = submit_result.get('orders', [])
        logger.info(f"Popup shows {len(orders)} changed orders across all products")

        # Every cell already held the value that was written (e.g. a pin equal to
        # what is on the grid): HUB lists no changed orders and has nothing
        # pending, so there is nothing to confirm. Not a failure, and not worth
        # retrying (2027-01-01: three pointless attempts + a false ERROR).
        if not orders and not (scraper.read_submit_counter() or {}).get('count'):
            logger.info("Nothing to submit — the grid already holds every value that was written")
            outcome = {'ok': True, 'error': None, 'nothing_to_submit': True}
            break

        logger.info("Auto-confirming submission (two-step)...")
        confirm_result = scraper.confirm_popup_submit()
        if confirm_result.get('second_dialog'):
            logger.info("Bread Store Demo confirmation dialog handled")
        time.sleep(3)

        # Give HUB a few seconds to process the submit before calling it dropped.
        pending = None
        for _ in range(SUBMIT_COUNTER_WAIT_S):
            pending = (scraper.read_submit_counter() or {}).get('count')
            if not pending:
                break
            time.sleep(1)
        if confirm_result.get('success') and not pending:
            logger.info(f"Submit confirmed: {confirm_result.get('message')}")
            outcome = {'ok': True, 'error': None}
            break

        why = (f"{pending} change(s) still pending after the final Submit" if pending
               else f"confirm failed: {confirm_result.get('error')}")
        outcome = {'ok': False, 'error': why}
        if attempt < SUBMIT_MAX_ATTEMPTS:
            logger.warning(f"Submit attempt {attempt}/{SUBMIT_MAX_ATTEMPTS} did not go through ({why}) — "
                           f"closing the dialog and retrying")
            _clear_overlays(scraper, label=f'submit retry {attempt}')
        else:
            logger.error(f"Submit did not go through after {SUBMIT_MAX_ATTEMPTS} attempts ({why})")

    _clear_overlays(scraper, label='post-submit')
    return outcome


def _adjustable_entry(pipeline_data, target_date):
    if not pipeline_data or not pipeline_data.get('success'):
        return None
    for date_info in pipeline_data.get('adjustable_dates', []):
        if date_info.get('date') == target_date:
            return date_info
    return None


def _locked_fo(pipeline_data, target_date):
    if not pipeline_data or not pipeline_data.get('success'):
        return None
    locked = (pipeline_data.get('locked_dates') or {}).get(target_date)
    return locked.get('fo_value') if locked else None


def _verify_product_writes(scraper, pid, to_check, write_week=None):
    """Read the product's grid back twice and mark each decision in `to_check`
    verified True/False. Returns the decisions that did NOT verify.

    Reads on the week the product was written on, so the dates are in view and
    the column indices recorded for a repair are valid there. A date that has
    locked since the write counts as verified when its F.O. equals the decision.
    """
    if not to_check:
        return []
    _ensure_week(scraper, write_week)
    verify_pass_1 = scraper.read_pipeline(product_id=pid, store_id=HUB_STORE_ID)
    time.sleep(2)
    verify_pass_2 = scraper.read_pipeline(product_id=pid, store_id=HUB_STORE_ID)

    unverified = []
    for d in to_check:
        expected = d.get('final_decision', 0)
        date = d.get('delivery_date')
        p1_val = get_adj_for_date(verify_pass_1, date)
        p2_val = get_adj_for_date(verify_pass_2, date)
        entry = _adjustable_entry(verify_pass_2, date) or _adjustable_entry(verify_pass_1, date)
        d['verify_col'] = entry.get('column_index') if entry else None

        if p1_val == expected or p2_val == expected:
            d['verified'] = True
            logger.info(f"  {date}: VERIFIED (ADJ={expected})")
            continue

        locked_vals = (_locked_fo(verify_pass_1, date), _locked_fo(verify_pass_2, date))
        if expected > 0 and expected in locked_vals:
            d['verified'] = True
            logger.info(f"  {date}: VERIFIED (locked since write, F.O.={expected})")
            continue

        d['verified'] = False
        if entry is None:
            reads_ok = bool(verify_pass_1.get('success') or verify_pass_2.get('success'))
            why = 'date not adjustable in view' if reads_ok else 'grid read failed'
            logger.warning(f"  {date}: NOT VERIFIED (expected={expected}, got p1={p1_val} p2={p2_val}) — {why}")
        else:
            logger.warning(f"  {date}: NOT VERIFIED (expected={expected}, got p1={p1_val} p2={p2_val})")
        unverified.append(d)
    return unverified


def _repair_unverified(scraper, unverified, results, round_no):
    """One repair round: rewrite the SAME decision into every unverified cell,
    resubmit, read back again. Returns (still_unverified, rewrote_any)."""
    logger.info(f"\n{'='*60}")
    logger.info(f"VERIFY REPAIR round {round_no}/{MAX_VERIFY_REPAIR_ROUNDS} — "
                f"{sum(len(v) for v in unverified.values())} unverified date(s) "
                f"across {len(unverified)} product(s)")
    logger.info(f"{'='*60}")

    rewritten = 0
    repair_weeks = set()
    _clear_overlays(scraper, label='pre-repair')
    for pid, bad in unverified.items():
        week = (results.get(pid) or {}).get('write_week')
        _ensure_week(scraper, week)
        scraper._wait_for_page_ready(timeout=15)
        _clear_overlays(scraper, label=f'repair {pid}')
        if not scraper.search_product(pid):
            logger.error(f"  {pid}: product filter failed — cannot repair this round")
            continue
        time.sleep(2)

        for d in bad:
            date = d.get('delivery_date')
            expected = d.get('final_decision', 0)
            d['repair_attempts'] = round_no
            col = d.get('verify_col')
            if col is None:
                logger.warning(f"  {pid} {date}: no adjustable cell in view — cannot rewrite")
                continue
            result = scraper.write_adj_cell_by_index(
                product_id=pid, column_index=col, adj_value=expected)
            if result.get('success'):
                logger.info(f"  {pid} {date}: re-wrote ADJ={expected} to col {col}")
                rewritten += 1
                if week:
                    repair_weeks.add(week)
            else:
                logger.error(f"  {pid} {date}: re-write FAILED — {result.get('error')}")

    if rewritten == 0:
        logger.warning("Repair round rewrote nothing — stopping repair")
        return unverified, False

    submit = _submit_and_confirm(scraper, repair_weeks)
    if not submit['ok']:
        # Still read back: HUB commits ADJ keystrokes before the final submit,
        # and "no pending changes" means the cell already held the value.
        logger.warning(f"Repair resubmit did not confirm ({submit['error']}) — reading back anyway")

    still = {}
    for pid, bad in unverified.items():
        logger.info(f"\nRe-verifying {pid} — {ALL_PRODUCTS.get(pid, pid)}...")
        remaining = _verify_product_writes(
            scraper, pid, bad, (results.get(pid) or {}).get('write_week'))
        if remaining:
            still[pid] = remaining
    return still, True


def run_autonomous_pipeline(mode='live', products=None, headless=True, force_extended=False,
                            ignore_kill_switch=False):
    if products is None:
        products = DEFAULT_PRODUCTS

    dry_run = (mode != 'live')
    run_id = f"auto_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    try:
        import importlib as _sig_il
        for _sig_mod in ("test_env.load_pipeline", "Application_env.ai_orchestrator.test_env.load_pipeline"):
            try:
                _sig_il.import_module(_sig_mod).mark("run_pipeline_autonomous")
                break
            except Exception:
                continue
    except Exception:
        pass

    logger.info(f"{'='*60}")
    logger.info(f"Levaintron Autonomous Pipeline — Run {run_id}")
    logger.info(f"  Mode:     {'LIVE' if not dry_run else 'DRY RUN'}")
    logger.info(f"  Products: {products}")
    logger.info(f"  Chrome:   {'visible' if not headless else 'headless'}")
    if force_extended:
        logger.info(f"  Extended: FORCED (week switch on any day)")
    logger.info(f"  Store:    {STORE_ID} (internal) / {HUB_STORE_ID} (HUB)")
    logger.info(f"  Time:     {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"{'='*60}")

    logger.info("Initializing MLP bridge (v9.0 multi-product)...")
    try:
        bridge = MLPInventoryBridge(model_path=None, store_id=STORE_ID)
        loaded = list(bridge.models.keys())
        if loaded:
            logger.info(f"MLP models loaded: {loaded} on {bridge.device}")
        else:
            logger.info("No MLP models found — using fallback logic for all products")
    except Exception as e:
        logger.warning(f"Bridge init warning: {e} — continuing with fallback")
        bridge = None

    # Per-product MLP kill switch — read once per run (dashboard Control page / CLI).
    if ignore_kill_switch:
        disabled_products = {}
        logger.info("MLP kill switch: IGNORED for this run (--ignore-kill-switch)")
    else:
        disabled_products = get_disabled_products()
    killed_here = [p for p in products if p in disabled_products]
    if killed_here:
        logger.info(f"MLP kill switch ON for {killed_here} — token sync only, no MLP, no HUB writes")

    logger.info(f"Starting {'visible' if not headless else 'headless'} Chrome + HUB navigation...")
    scraper = OrderHubScraper(headless=headless)

    results = {}

    try:
        if not scraper.setup_driver():
            logger.error("FAILED: Could not start Chrome driver")
            _alert_pipeline_blocked(
                "[Levaintron] Pipeline FAILED — Chrome driver did not start",
                "scraper.setup_driver() failed — NO orders went in this run.\n"
                "Check Xvfb/Chrome on the Beelink:\n"
                "  journalctl -u levaintron-pipeline --no-pager | tail -50")
            return {'success': False, 'error': 'Chrome driver failed'}

        if not scraper.navigate_to_ordering_hub():
            logger.error("FAILED: Could not reach HUB ordering hub")
            kind = getattr(scraper, 'last_block_kind', None)
            if kind == 'botcheck':
                _alert_pipeline_blocked(
                    "[Levaintron] Pipeline BLOCKED — Bot-check challenge",
                    "HUB is showing the Bot-check 'Verify you are human' challenge — "
                    "NO orders went in this run.\n\n"
                    "Fix: on the Beelink run\n"
                    "  python -m tests.solve_challenge\n"
                    "then VNC to 100.64.0.10:5900 and click the checkbox once.\n"
                    "(See project_hub_botcheck_botcheck.)")
            else:
                _alert_pipeline_blocked(
                    "[Levaintron] Pipeline FAILED — could not reach HUB (possible UI change)",
                    "navigate_to_ordering_hub() failed and no Bot-check markers were found — "
                    "likely an HUB UI/selector change, not the bot challenge. "
                    "NO orders went in this run.\n\n"
                    "Check:\n  journalctl -u levaintron-pipeline --no-pager | tail -50")
            return {'success': False, 'error': 'HUB navigation failed'}

        logger.info(f"Switching to store {HUB_STORE_ID}...")
        if not scraper.switch_to_store(HUB_STORE_ID):
            logger.error("FAILED: Store switch not confirmed — aborting before any reads/writes")
            _alert_pipeline_blocked(
                "[Levaintron] Pipeline ABORTED — store switch failed",
                f"switch_to_store({HUB_STORE_ID}) could not confirm the session is on Market Demo — "
                "NO orders went in this run.\n\n"
                "The hub session is likely parked on its landing store (DEMO-LANDING 70012099). "
                "This abort is the guard added after the 2026-07-18 wrong-store incident.\n\n"
                "Check:\n  journalctl -u levaintron-pipeline --no-pager | tail -80")
            return {'success': False, 'error': 'Store switch failed'}
        time.sleep(2)
        logger.info(f"Ready on store {HUB_STORE_ID}")

        all_decisions = {}
        total_written = 0
        write_weeks = set()

        for i, product_id in enumerate(products):
            is_last_product = (i == len(products) - 1)
            product_name = ALL_PRODUCTS.get(product_id, f'Unknown ({product_id})')
            logger.info(f"\n{'─'*60}")
            logger.info(f"Processing: {product_id} — {product_name}")
            logger.info(f"{'─'*60}")

            try:
                result = run_product_autonomous(
                    scraper, bridge, product_id, dry_run=dry_run,
                    force_extended=force_extended,
                    is_last_product=is_last_product,
                    run_id=run_id,
                    mlp_disabled=(product_id in disabled_products),
                    disabled_reason=disabled_products.get(product_id),
                )
                results[product_id] = result
                if result.get('decisions_data'):
                    all_decisions[product_id] = result['decisions_data']
                total_written += result.get('written', 0)
                if result.get('write_week'):
                    write_weeks.add(result['write_week'])
            except Exception as e:
                logger.error(f"Error processing {product_id}: {e}")
                import traceback
                traceback.print_exc()
                results[product_id] = {'success': False, 'error': str(e)}

        if dry_run or total_written == 0:
            if total_written == 0 and not dry_run:
                logger.info("No writes across any product — skipping submit")
        else:
            logger.info(f"\n{'='*60}")
            logger.info(f"ALL PRODUCTS WRITTEN — {total_written} total ADJ values")
            logger.info(f"Submitting all changes with one click...")
            logger.info(f"{'='*60}")

            submit = _submit_and_confirm(scraper, write_weeks)

            if not submit['ok']:
                for pid, decs in all_decisions.items():
                    log_decisions(bridge, decs, submitted=False)
            else:
                # ── Verify every written cell by reading the grid back ──
                unverified = {}
                for pid, decs in all_decisions.items():
                    product_name = ALL_PRODUCTS.get(pid, pid)
                    logger.info(f"\nVerifying {pid} — {product_name}...")
                    to_check = [d for d in decs if d.get('hub_action') == 'written']
                    for d in to_check:
                        d['hub_action'] = 'submitted'
                    bad = _verify_product_writes(
                        scraper, pid, to_check, results[pid].get('write_week'))
                    if bad:
                        unverified[pid] = bad

                # ── Repair: rewrite the same decisions until HUB reads back right ──
                for round_no in range(1, MAX_VERIFY_REPAIR_ROUNDS + 1):
                    if not unverified:
                        break
                    if _in_submit_blackout():
                        logger.warning("Inside HUB submit blackout (~12:00–12:45) — "
                                       "not starting a repair round")
                        break
                    try:
                        unverified, rewrote = _repair_unverified(
                            scraper, unverified, results, round_no)
                    except Exception as e:
                        logger.error(f"Verify repair round {round_no} crashed: {e}")
                        break
                    if not rewrote:
                        break

                if unverified:
                    left = {pid: [d.get('delivery_date') for d in bad]
                            for pid, bad in unverified.items()}
                    logger.error(f"STILL NOT VERIFIED after repair: {left}")

                # ── Log once, with the final verified status, then create tokens ──
                for pid, decs in all_decisions.items():
                    verified_count = sum(1 for d in decs if d.get('verified') is True)
                    unverified_count = sum(1 for d in decs if d.get('verified') is False)

                    log_decisions(bridge, decs, submitted=True)

                    if verified_count > 0:
                        logger.info(f"Creating delivery tokens for {pid} verified orders...")
                        tokens_created = create_delivery_tokens_for_verified_orders(decs)
                        post_summary = token_parser.get_inventory_summary(pid)
                        if post_summary.get('success'):
                            logger.info(f"  Post-submit token inventory: {post_summary.get('in_stock', 0)} in_stock")

                    results[pid]['verified'] = verified_count
                    results[pid]['unverified'] = unverified_count
                    results[pid]['submitted'] = True

    except Exception as e:
        logger.error(f"Pipeline error: {e}")
        import traceback
        traceback.print_exc()
        try:
            send_pipeline_summary(
                run_id, results, mode=('dry_run' if dry_run else 'live'),
                product_names=ALL_PRODUCTS, error=str(e), dry_run=dry_run,
            )
        except Exception:
            pass
        return {'success': False, 'error': str(e), 'results': results}
    finally:
        logger.info("Closing Chrome...")
        try:
            scraper.close()
        except:
            pass

    success_count = sum(1 for r in results.values() if r.get('success', False))
    total = len(results)
    logger.info(f"\n{'='*60}")
    logger.info(f"PIPELINE COMPLETE — {success_count}/{total} products processed")
    logger.info(f"{'='*60}")

    # Email a detailed decision/write summary for every live run (incl. all-HOLD).
    # Wrapped so a mail failure never affects the pipeline outcome.
    try:
        notify = send_pipeline_summary(
            run_id, results, mode=('dry_run' if dry_run else 'live'),
            product_names=ALL_PRODUCTS, dry_run=dry_run,
        )
        if notify.get('email_sent'):
            logger.info(f"Summary email sent — {notify.get('ordered')} pcs, "
                        f"{notify.get('failures')} write failures")
        elif not dry_run:
            logger.warning(f"Summary email NOT sent: {notify}")
    except Exception as e:
        logger.warning(f"Summary email step failed (non-fatal): {e}")

    return {'success': True, 'run_id': run_id, 'results': results}


def run_product_autonomous(scraper, bridge, product_id, dry_run=False, force_extended=False, is_last_product=False, run_id=None,
                           mlp_disabled=False, disabled_reason=None):
    start_time = time.time()

    if mlp_disabled:
        # Kill switch: keep the token inventory current, touch nothing on HUB.
        # A plain current-week read is enough — deliveries live there, and no
        # week navigation means nothing to undo afterwards.
        note = f" ({disabled_reason})" if disabled_reason else ""
        logger.info(f"[KILL SWITCH] MLP disabled for {product_id}{note} — token sync only")
        pipeline_data = scraper.read_pipeline(product_id=product_id, store_id=HUB_STORE_ID)
        if not pipeline_data.get('success'):
            logger.error(f"Pipeline read failed: {pipeline_data.get('error')}")
            return {'success': False, 'error': pipeline_data.get('error'), 'mlp_disabled': True}
        logger.info("Syncing delivery tokens from HUB (additive — no reset)...")
        sync_delivery_tokens_from_hub(product_id, pipeline_data.get('delivered_dates', []))
        run_pre_pipeline_maintenance(product_id)
        logger.info(f"[KILL SWITCH] {product_id}: no MLP decisions, no S.O./ADJ writes — grid left as-is")
        killed_pins = load_operator_pins(product_id)
        if killed_pins:
            logger.warning(f"[KILL SWITCH] {product_id} has operator pins {killed_pins} that are NOT "
                           f"being written — the kill switch stops every HUB write for this product")
        return {
            'success': True,
            'mlp_disabled': True,
            'disabled_reason': disabled_reason,
            'decisions': 0,
            'written': 0,
            'skipped': 0,
            'duration': round(time.time() - start_time, 1),
        }

    # Operator pins — read before the browser moves so a failure costs nothing.
    pins = load_operator_pins(product_id)
    if pins is None:
        logger.error(f"[PINS] {product_id}: skipping this product — no MLP decisions, no HUB writes, "
                     f"grid left as-is (pins unreadable)")
        return {'success': False, 'error': 'operator pins unreadable — product skipped, grid untouched'}
    if pins:
        logger.info(f"[PINS] {product_id}: operator pins {pins}")

    lead_time = PRODUCT_LEAD_TIMES.get(product_id, 3)
    today_dow = datetime.now().weekday()
    use_extended = force_extended or (today_dow in WEEK_SWITCH_DAYS)

    if use_extended:
        day_name = datetime.now().strftime('%A')
        reason = "FORCED" if force_extended else f"{day_name} in WEEK_SWITCH_DAYS"
        logger.info(f"[WEEK SWITCH] {reason} + lead time {lead_time}d → using extended pipeline read")
        required_days = 999 if force_extended else lead_time + 2
        pipeline_data = scraper.read_pipeline_extended(
            product_id=product_id,
            store_id=HUB_STORE_ID,
            required_future_days=required_days,
        )
    else:
        logger.info(f"Reading HUB pipeline for {product_id}...")
        pipeline_data = scraper.read_pipeline(
            product_id=product_id,
            store_id=HUB_STORE_ID,
        )

    if not pipeline_data.get('success'):
        logger.error(f"Pipeline read failed: {pipeline_data.get('error')}")
        return {'success': False, 'error': pipeline_data.get('error')}

    pipeline_incoming = pipeline_data.get('pipeline_incoming', 0)
    locked_dates = pipeline_data.get('locked_dates', {})
    adjustable_dates = pipeline_data.get('adjustable_dates', [])
    delivered_dates = pipeline_data.get('delivered_dates', [])
    delivered_total = pipeline_data.get('delivered_total', 0)
    logger.info(f"Pipeline incoming (future only): {pipeline_incoming} pieces "
                 f"across {len(locked_dates)} locked dates, "
                 f"{len(adjustable_dates)} adjustable dates")
    logger.info(f"Delivered (past+today): {delivered_total} pieces across "
                 f"{len(delivered_dates)} dates")

    logger.info("Syncing delivery tokens from HUB (additive — no reset)...")
    rebuilt_tokens = sync_delivery_tokens_from_hub(product_id, delivered_dates)

    inv_summary = run_pre_pipeline_maintenance(product_id)

    filtered_dates = []
    skipped_days = []
    for d in adjustable_dates:
        date_str = d.get('date', '')
        try:
            dt = datetime.strptime(date_str, '%Y-%m-%d')
            if dt.weekday() in VALID_DELIVERY_DAYS:
                filtered_dates.append(d)
            else:
                day_name = dt.strftime('%A')
                skipped_days.append(f"{date_str} ({day_name})")
        except ValueError:
            filtered_dates.append(d)

    if skipped_days:
        logger.info(f"Skipping non-delivery days: {', '.join(skipped_days)}")
    adjustable_dates = filtered_dates
    logger.info(f"Valid delivery dates: {len(adjustable_dates)} (Mon/Tue/Thu/Fri only)")

    if not adjustable_dates:
        logger.info("No adjustable dates on valid delivery days — nothing to order")
        return {'success': True, 'decisions': [], 'written': 0, 'skipped': 0}

    if pins:
        open_dates = {d.get('date') for d in adjustable_dates}
        for pin_date, pin_qty in sorted(pins.items()):
            if pin_date in open_dates:
                continue
            if pin_date in locked_dates:
                why = f"already locked on HUB at F.O. {locked_dates[pin_date].get('fo_value')}"
            elif any(pin_date in s for s in skipped_days):
                why = "not a delivery day for this store"
            else:
                why = "not an adjustable cell in the grid that was read (locked at 0, or outside this window)"
            logger.warning(f"[PINS] {product_id}: pin {pin_date} = {pin_qty} NOT applied — {why}")

    logger.info(f"Running MLP v8.5 for {len(adjustable_dates)} dates...")
    decisions = bridge.get_multi_date_decisions(
        product_id=product_id,
        adjustable_dates=adjustable_dates,
        pipeline_incoming=pipeline_incoming,
        locked_pipeline_by_date=locked_dates,
        pins=pins,
    )

    for d in decisions:
        qty = d.get('final_decision', 0)
        date = d.get('delivery_date', '?')
        stock = d.get('projected_stock_at_delivery', d.get('inputs', {}).get('current_stock', '?'))
        conf = d.get('confidence', 0)
        method = d.get('method', '?')
        action = 'HOLD' if qty == 0 else f'ORDER {qty}'
        if d.get('pinned'):
            action = f"PIN {qty} (MLP wanted {d.get('mlp_unpinned_decision')})"
        inputs = d.get('inputs', {})
        wx_str = ''
        if inputs.get('weather_aware') and inputs.get('outdoor_score') is not None:
            wx_str = f' wx={inputs["outdoor_score"]:.3f}'
        logger.info(f"  {date}: {action} qty={qty} (stock={stock}{wx_str}) [{method} {conf:.0%}]")

    def _needs_hub_write(d):
        """MLP owns all cells — every adjustable date gets written."""
        return True

    has_writes = any(_needs_hub_write(d) for d in decisions)

    if not has_writes:
        logger.info("MLP says no adjustments needed — pipeline covers demand")
        if use_extended and pipeline_data.get('week_navigation_used'):
            original_week = pipeline_data.get('original_week')
            if original_week:
                logger.info(f"Returning to week {original_week}...")
                scraper.navigate_to_week(original_week)
                time.sleep(1)
        log_decisions(bridge, decisions, submitted=False)
        return {
            'success': True,
            'decisions': len(decisions),
            'written': 0,
            'skipped': len(decisions),
        }

    if dry_run:
        logger.info("DRY RUN — skipping writes")
        if use_extended and pipeline_data.get('week_navigation_used'):
            original_week = pipeline_data.get('original_week')
            if original_week:
                logger.info(f"Returning to week {original_week}...")
                scraper.navigate_to_week(original_week)
                time.sleep(1)
        log_decisions(bridge, decisions, submitted=False)
        return {
            'success': True,
            'mode': 'dry_run',
            'decisions': len(decisions),
            'written': 0,
            'skipped': len(decisions),
        }

    write_count = sum(1 for d in decisions if _needs_hub_write(d))
    zero_count = sum(1 for d in decisions if d.get('final_decision', 0) == 0 and _needs_hub_write(d))
    if zero_count:
        logger.info(f"LIVE MODE — writing {write_count} ADJ values to HUB ({zero_count} zero overrides)...")
    else:
        logger.info(f"LIVE MODE — writing {write_count} ADJ values to HUB...")

    original_week = pipeline_data.get('original_week')

    write_week = None

    if use_extended and pipeline_data.get('week_navigation_used'):
        write_week = pipeline_data.get('currently_on_week')
        logger.info(f"Extended read — browser on week {write_week}, "
                     f"writing all ADJ values here")

        scraper._wait_for_page_ready(timeout=15)
        if not scraper.search_product(product_id):
            logger.error(f"Failed to filter product {product_id} on extended week")
            return {'success': False, 'error': 'Product filter failed on extended week'}

        time.sleep(2)

        written = 0
        failed = 0
        for d in decisions:
            qty = d.get('final_decision', 0)
            current_so = d.get('current_so', 0)

            col_index = d.get('column_index')
            if col_index is None:
                logger.warning(f"  {d.get('delivery_date')}: No column index — skipping")
                d['hub_action'] = 'skipped'
                failed += 1
                continue

            # ── Zero S.O. if it has a value ──
            if current_so > 0:
                so_result = scraper.write_so_cell_by_index(product_id, col_index, so_value=0)
                if so_result.get('success'):
                    logger.info(f"  {d.get('delivery_date')}: Zeroed S.O. (was {current_so}) col {col_index}")
                else:
                    logger.warning(f"  {d.get('delivery_date')}: S.O. zero FAILED — {so_result.get('error')}")

            # ── Write ADJ = MLP decision ──
            result = scraper.write_adj_cell_by_index(
                product_id=product_id,
                column_index=col_index,
                adj_value=qty
            )

            if result.get('success'):
                action_label = f"ADJ={qty}" if qty > 0 else "ADJ=0 (HOLD)"
                logger.info(f"  {d.get('delivery_date')}: Wrote {action_label} to col {col_index}")
                d['hub_action'] = 'written'
                written += 1
            else:
                logger.error(f"  {d.get('delivery_date')}: Write FAILED — {result.get('error')}")
                d['hub_action'] = 'failed'
                failed += 1

        if original_week and not is_last_product:
            logger.info(f"Returning to week {original_week} for next product...")
            scraper.navigate_to_week(original_week)
            time.sleep(1)
        elif is_last_product:
            logger.info(f"Last product — staying on week {write_week} for submit")
    else:
        current_week, _ = scraper.get_current_week_number()
        write_week = current_week

        written = 0
        failed = 0
        for d in decisions:
            qty = d.get('final_decision', 0)
            current_so = d.get('current_so', 0)

            col_index = d.get('column_index')
            if col_index is None:
                logger.warning(f"  {d.get('delivery_date')}: No column index — skipping")
                d['hub_action'] = 'skipped'
                failed += 1
                continue

            # ── Zero S.O. if it has a value ──
            if current_so > 0:
                so_result = scraper.write_so_cell_by_index(product_id, col_index, so_value=0)
                if so_result.get('success'):
                    logger.info(f"  {d.get('delivery_date')}: Zeroed S.O. (was {current_so}) col {col_index}")
                else:
                    logger.warning(f"  {d.get('delivery_date')}: S.O. zero FAILED — {so_result.get('error')}")

            # ── Write ADJ = MLP decision ──
            result = scraper.write_adj_cell_by_index(
                product_id=product_id,
                column_index=col_index,
                adj_value=qty
            )

            if result.get('success'):
                action_label = f"ADJ={qty}" if qty > 0 else "ADJ=0 (HOLD)"
                logger.info(f"  {d.get('delivery_date')}: Wrote {action_label} to col {col_index}")
                d['hub_action'] = 'written'
                written += 1
            else:
                logger.error(f"  {d.get('delivery_date')}: Write FAILED — {result.get('error')}")
                d['hub_action'] = 'failed'
                failed += 1

    duration = time.time() - start_time
    logger.info(f"Product {product_id} write phase complete: {written} written, {failed} failed, {duration:.1f}s")

    return {
        'success': written > 0 or failed == 0,
        'written': written,
        'failed': failed,
        'decisions_data': decisions,
        'write_week': write_week,
        'duration': round(duration, 1),
    }


def get_adj_for_date(pipeline_data, target_date):
    if not pipeline_data or not pipeline_data.get('success'):
        return None
    for date_info in pipeline_data.get('adjustable_dates', []):
        if date_info.get('date') == target_date:
            return date_info.get('current_adj', date_info.get('adj',
                   date_info.get('fo_value', date_info.get('fo'))))
    return None


def log_decisions(bridge, decisions, submitted=False):
    if bridge is None:
        return
    try:
        from tests.test_full_pipeline_live import log_all_decisions_to_db
        log_all_decisions_to_db(bridge, decisions, submitted=submitted)
    except Exception as e:
        logger.warning(f"DB logging failed: {e}")


def validate_products_against_db(products):
    """Filter the requested SKU list to only those with a row in the products table.

    Any unknown SKU is logged as an ERROR and dropped. This prevents phantom token
    creation when PIPELINE_PRODUCTS contains a typo or stale entry (see incident
    2026-04-13 where SKU '500502' created 549 phantom tokens).
    """
    if not products:
        return list(products), []
    try:
        from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
        db = get_database()
        db.cursor.execute(
            'SELECT product_id FROM products WHERE product_id = ANY(%s)',
            (list(products),)
        )
        known = {row['product_id'] for row in db.cursor.fetchall()}
        db.close()
    except Exception as e:
        logger.warning(f"Could not validate PIPELINE_PRODUCTS against DB ({e}) — proceeding with raw list")
        return list(products), []

    valid = [p for p in products if p in known]
    unknown = [p for p in products if p not in known]
    for sku in unknown:
        logger.error(f"REJECTED unknown SKU '{sku}' — not found in products table. Skipping to prevent phantom tokens.")
    return valid, unknown


def parse_args():
    parser = argparse.ArgumentParser(description='Levaintron Autonomous Pipeline Runner')
    parser.add_argument('--mode', choices=['live', 'dry_run'], default=None,
                        help='Run mode (default: from PIPELINE_MODE env or live)')
    parser.add_argument('--product', type=str, nargs='+', default=None,
                        help='Product ID(s) — pass one or more (e.g. --product 500101 500107)')
    parser.add_argument('--all-products', action='store_true',
                        help='Run all known products')
    parser.add_argument('--visible', action='store_true',
                        help='Run Chrome in visible (non-headless) mode for debugging')
    parser.add_argument('--force-extended', action='store_true',
                        help='Force extended pipeline read with week switch regardless of day')
    parser.add_argument('--ignore-kill-switch', action='store_true',
                        help='Run the MLP even for products switched off in mlp_kill_switch')
    return parser.parse_args()


def main():
    args = parse_args()

    mode = args.mode or os.environ.get('PIPELINE_MODE', 'live')
    if args.all_products:
        products = list(ALL_PRODUCTS.keys())
    elif args.product:
        products = args.product
    else:
        products_env = os.environ.get('PIPELINE_PRODUCTS', '')
        if products_env:
            products = [p.strip() for p in products_env.split(',') if p.strip()]
        else:
            env_product = os.environ.get('PIPELINE_PRODUCT', '')
            products = [env_product] if env_product else DEFAULT_PRODUCTS

    products, dropped = validate_products_against_db(products)
    if dropped:
        logger.error(f"Dropped {len(dropped)} unknown SKU(s) from run: {dropped}")
    if not products:
        logger.error("No valid SKUs to process after validation — aborting")
        sys.exit(2)

    result = run_autonomous_pipeline(
        mode=mode, products=products,
        headless=not args.visible,
        force_extended=args.force_extended,
        ignore_kill_switch=args.ignore_kill_switch,
    )

    result_file = f"/tmp/levaintron_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    try:
        with open(result_file, 'w') as f:
            json.dump(result, f, indent=2, default=str)
        logger.info(f"Results saved to {result_file}")
    except Exception as e:
        logger.warning(f"Could not save results: {e}")

    sys.exit(0 if result.get('success') else 1)


if __name__ == '__main__':
    main()
