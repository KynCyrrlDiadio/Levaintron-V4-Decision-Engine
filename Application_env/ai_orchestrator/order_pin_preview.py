#!/usr/bin/env python3
"""
Order-pin preview for the dashboard's "Order commands" card.

Shows what the NEXT pipeline run would write for one product, with and without
a proposed pin, from the real HUB grid — and writes nothing anywhere:

  * no HUB writes (the grid is only read);
  * no database writes (no token sync, no maturity pass, no mlp_order_log row);
  * the proposed pin is NOT saved — saving is order_pins.set_pin().

The HUB read takes most of a minute, so the grid snapshot it returns can be
handed back with --grid-file to try another date/quantity without a new read.

    python -m Application_env.ai_orchestrator.order_pin_preview --classes
    python -m Application_env.ai_orchestrator.order_pin_preview --product 500101 --save-grid /tmp/g.json
    python -m Application_env.ai_orchestrator.order_pin_preview --product 500101 --grid-file /tmp/g.json \\
        --what-if '{"2027-01-08": 0}'

Machine-readable output is one line:  @@RESULT@@ {json}
(everything else the scraper and bridge print goes to stderr).
"""

import argparse
import contextlib
import json
import sys
from datetime import datetime

RESULT_MARK = '@@RESULT@@'
STORE_ID = '70012004'


@contextlib.contextmanager
def _stdout_to_stderr():
    saved = sys.stdout
    sys.stdout = sys.stderr
    try:
        yield
    finally:
        sys.stdout = saved


def product_classes():
    """{product_id: {name, order_classes, tray_factor, lead_time_days}} for every MLP product."""
    from Application_env.ai_orchestrator.mlp_inventory_bridge import PRODUCT_CONFIGS
    return {
        pid: {
            'name': cfg.get('name', pid),
            'order_classes': [int(c) for c in cfg.get('order_classes', [])],
            'tray_factor': cfg.get('tray_factor'),
            'lead_time_days': cfg.get('lead_time_days'),
        }
        for pid, cfg in PRODUCT_CONFIGS.items()
    }


def read_grid(product_id):
    """Read the product's row from the live HUB grid, exactly as the runner
    does (store guard, week extension on Fri/Sat), then close the browser.
    Returns the snapshot dict or {'error': ...}. Read-only."""
    import tests.run_pipeline_autonomous as runner
    from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper

    scraper = OrderHubScraper(headless=True)
    try:
        if not scraper.setup_driver():
            return {'error': 'Chrome did not start (is another run using the browser profile?)'}
        if not scraper.navigate_to_ordering_hub():
            return {'error': 'could not reach the HUB ordering hub'}
        if not scraper.switch_to_store(runner.HUB_STORE_ID):
            return {'error': f'store switch to {runner.HUB_STORE_ID} was not confirmed — nothing read'}

        lead_time = runner.PRODUCT_LEAD_TIMES.get(product_id, 3)
        use_extended = datetime.now().weekday() in runner.WEEK_SWITCH_DAYS
        if use_extended:
            data = scraper.read_pipeline_extended(product_id=product_id, store_id=runner.HUB_STORE_ID,
                                                  required_future_days=lead_time + 2)
        else:
            data = scraper.read_pipeline(product_id=product_id, store_id=runner.HUB_STORE_ID)
        if not data.get('success'):
            return {'error': f"grid read failed: {data.get('error')}"}
        if use_extended and data.get('week_navigation_used') and data.get('original_week'):
            scraper.navigate_to_week(data['original_week'])   # the paginator is sticky — put it back

        adjustable, skipped = [], []
        for d in data.get('adjustable_dates', []):
            try:
                dt = datetime.strptime(d.get('date', ''), '%Y-%m-%d')
            except ValueError:
                continue
            (adjustable if dt.weekday() in runner.VALID_DELIVERY_DAYS else skipped).append(d)
        return {
            'product_id': product_id,
            'read_at': datetime.now().isoformat(timespec='seconds'),
            'adjustable_dates': adjustable,
            'non_delivery_dates': [d.get('date') for d in skipped],
            'locked_dates': data.get('locked_dates', {}),
            'pipeline_incoming': data.get('pipeline_incoming', 0),
        }
    finally:
        try:
            scraper.close()
        except Exception:
            pass


def _rows(decisions):
    out = []
    for d in decisions:
        qty = int(d.get('final_decision', 0) or 0)
        pinned = bool(d.get('pinned'))
        out.append({
            'date': d.get('delivery_date'),
            'dow': d.get('dow') or datetime.strptime(d.get('delivery_date'), '%Y-%m-%d').strftime('%a'),
            'qty': qty,
            'action': 'PIN' if pinned else ('ORDER' if qty > 0 else 'HOLD'),
            'pinned': pinned,
            'mlp_wanted': d.get('mlp_unpinned_decision') if pinned else qty,
            'shelf': d.get('projected_stock_at_delivery'),
            'on_grid_now': d.get('fo_value'),
            'reason': d.get('override_reason'),
        })
    return out


def preview(product_id, grid, what_if=None):
    """Decisions the next run would make from `grid`: 'before' uses the pins
    stored in order_pins, 'after' lays `what_if` ({date: qty | None}) on top
    (None lifts a stored pin). Pure computation — nothing is saved."""
    from Application_env.ai_orchestrator import order_pins
    from Application_env.ai_orchestrator.mlp_inventory_bridge import MLPInventoryBridge, PRODUCT_CONFIGS
    from Application_env.ai_orchestrator.mlp_kill_switch import get_disabled_products

    cfg = PRODUCT_CONFIGS.get(product_id)
    if cfg is None:
        return {'error': f'{product_id} has no MLP model — pins only apply to MLP products'}
    classes = [int(c) for c in cfg['order_classes']]
    what_if = {str(k)[:10]: (None if v is None else int(v)) for k, v in (what_if or {}).items()}

    stored = {str(r['delivery_date'])[:10]: int(r['quantity'])
              for r in order_pins.get_pins(product_id=product_id, store_id=STORE_ID)}
    proposed = dict(stored)
    for day, qty in what_if.items():
        if qty is None:
            proposed.pop(day, None)
        else:
            proposed[day] = qty

    adjustable = grid.get('adjustable_dates', [])
    locked = grid.get('locked_dates', {}) or {}
    open_dates = {d.get('date') for d in adjustable}
    warnings, errors = [], []

    for day, qty in what_if.items():
        if qty is not None and qty not in classes:
            errors.append(f'{qty} is not an order size for this product (allowed: {classes})')
        if day not in open_dates:
            if day in locked:
                errors.append(f"{day} is already locked on HUB at {locked[day].get('fo_value')} pcs — it can no longer be changed")
            elif day in (grid.get('non_delivery_dates') or []):
                errors.append(f'{day} is not a delivery day for this store')
            else:
                errors.append(f'{day} is not an adjustable date on the grid (locked at 0, or outside the order window)')
    for day in sorted(set(stored) - open_dates):
        warnings.append(f'stored pin for {day} ({stored[day]} pcs) is no longer adjustable and will not be written')

    disabled = get_disabled_products()
    if product_id in disabled:
        warnings.append('MLP kill switch is ON for this product — the pipeline writes nothing for it, pins included')

    bridge = MLPInventoryBridge(store_id=STORE_ID)
    common = dict(product_id=product_id, adjustable_dates=adjustable,
                  pipeline_incoming=grid.get('pipeline_incoming', 0), locked_pipeline_by_date=locked)
    before = _rows(bridge.get_multi_date_decisions(pins=stored, **common))
    after = _rows(bridge.get_multi_date_decisions(pins=proposed, **common)) if not errors else []

    for r in after:
        if r['shelf'] is not None and r['shelf'] <= 0 and r['qty'] == 0:
            warnings.append(f"shelf projected EMPTY on {r['date']} ({r['dow']}) with nothing arriving that day")
    if after:
        ordered = [r for r in after if r['qty'] > 0]
        if not ordered:
            warnings.append('no delivery on any adjustable date after this change')

    return {
        'product_id': product_id,
        'product_name': cfg.get('name', product_id),
        'order_classes': classes,
        'tray_factor': cfg.get('tray_factor'),
        'grid_read_at': grid.get('read_at'),
        'adjustable_dates': [{'date': d.get('date'), 'dow': d.get('dow'), 'on_grid_now': d.get('fo_value')}
                             for d in sorted(adjustable, key=lambda x: x.get('date', ''))],
        'locked_dates': [{'date': k, 'on_grid_now': (v or {}).get('fo_value')} for k, v in sorted(locked.items())],
        'stored_pins': stored,
        'what_if': what_if,
        'before': before,
        'after': after,
        'changed': [a['date'] for a, b in zip(after, before) if a['qty'] != b['qty']],
        'total_before': sum(r['qty'] for r in before),
        'total_after': sum(r['qty'] for r in after),
        'warnings': warnings,
        'errors': errors,
    }


def main():
    ap = argparse.ArgumentParser(description='Order-pin preview (read-only)')
    ap.add_argument('--classes', action='store_true', help='Print every MLP product with its order sizes')
    ap.add_argument('--product', help='Product ID')
    ap.add_argument('--grid-file', help='Reuse a grid snapshot saved earlier instead of reading HUB')
    ap.add_argument('--save-grid', help='Write the grid snapshot that was read to this file')
    ap.add_argument('--what-if', default=None, help='JSON {"YYYY-MM-DD": QTY} (QTY null lifts a stored pin)')
    args = ap.parse_args()

    try:
        with _stdout_to_stderr():
            if args.classes:
                payload = {'products': product_classes()}
            else:
                if not args.product:
                    ap.error('--product is required')
                product_id = str(args.product).strip()
                if args.grid_file:
                    with open(args.grid_file) as fh:
                        grid = json.load(fh)
                    if str(grid.get('product_id')) != product_id:
                        raise ValueError('grid snapshot belongs to another product')
                else:
                    grid = read_grid(product_id)
                    if not grid.get('error') and args.save_grid:
                        with open(args.save_grid, 'w') as fh:
                            json.dump(grid, fh, default=str)
                if grid.get('error'):
                    payload = {'error': grid['error']}
                else:
                    payload = preview(product_id, grid, json.loads(args.what_if) if args.what_if else None)
    except Exception as e:   # the dashboard needs a readable reason, not a traceback
        import traceback
        traceback.print_exc(file=sys.stderr)
        payload = {'error': f'{type(e).__name__}: {e}'}

    sys.stdout.write(f'{RESULT_MARK} {json.dumps(payload, default=str)}\n')
    return 0 if not payload.get('error') else 1


if __name__ == '__main__':
    sys.exit(main())
