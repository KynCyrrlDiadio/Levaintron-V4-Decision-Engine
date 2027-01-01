"""
FIFO projection CLI — exposes mlp_inventory_bridge's runtime FIFO depletion
estimator as a JSON-emitting subprocess for the React dashboard.

Calls the SAME canonical _estimate_fifo_depletion() the production pipeline
uses (via get_inferred_inventory). Multiplier tables and Hormuz config are
read fresh from Postgres on each invocation, so seasonal/macro updates flow
through immediately with zero formula drift.

Hormuz override flow: when --hormuz-global or --hormuz-overrides is supplied
the in-memory _hormuz_cache is seeded BEFORE the projection runs, so
get_hormuz_multiplier() short-circuits to the dashboard preview value
without touching the hormuz_config table. The DB is only written when the
user clicks Save in the dashboard, which uses the existing /api/hormuz PUT.

Usage:
    python -m Application_env.ai_orchestrator.fifo_projection_cli \
        --products 500101,500107,500113 \
        --hormuz-global 0.85 \
        --hormuz-overrides '{"500107": 1.0}' \
        --json

Solve mode (dashboard "Set tokens" dialog): invert the sim to find the
multiplier whose est. remaining matches a physically counted shelf total:
    python -m Application_env.ai_orchestrator.fifo_projection_cli \
        --products 500109 --solve-target 12 --hormuz-global 0.85 --json
"""
import argparse
import contextlib
import json
import logging
import sys
from datetime import datetime

import Application_env.ai_orchestrator.mlp_inventory_bridge as bridge_mod
from Application_env.ai_orchestrator.mlp_inventory_bridge import MLPInventoryBridge


@contextlib.contextmanager
def _stdout_to_stderr():
    """Redirect stdout to stderr so the canonical pipeline's [FIFO RUNTIME]
    print() calls land in stderr instead of contaminating our JSON payload."""
    saved = sys.stdout
    sys.stdout = sys.stderr
    try:
        yield
    finally:
        sys.stdout = saved


def _seed_hormuz_cache(global_val, overrides):
    """Seed bridge_mod._hormuz_cache so get_hormuz_multiplier() returns
    preview values instead of querying hormuz_config. Must be called AFTER
    MLPInventoryBridge() since its __init__ resets the cache to None."""
    bridge_mod._hormuz_cache = {
        'global': float(global_val),
        'products': {str(k): float(v) for k, v in (overrides or {}).items()},
    }


def project(products, hormuz_global=None, hormuz_overrides=None,
            store_id='70012004', include_decisions=False, what_if_pins=None):
    # include_decisions=True loads MLP models so the Save confirmation modal
    # can show the projected HOLD/ORDER decisions for the next pipeline run.
    # Wrap construction + Hormuz seeding + projection loop in the stdout
    # redirect — the bridge __init__ uses print() directly when loading models
    # which would otherwise contaminate the JSON payload.
    results = []
    with _stdout_to_stderr():
        bridge = MLPInventoryBridge(store_id=store_id, lite_mode=not include_decisions)

        if hormuz_global is not None or hormuz_overrides:
            # If only overrides supplied, fall back to current DB global
            if hormuz_global is None:
                current = bridge_mod._load_hormuz_from_db()
                hormuz_global = current['global']
            _seed_hormuz_cache(hormuz_global, hormuz_overrides)

        for pid in products:
            try:
                inv = bridge.get_inferred_inventory(pid)
                burn = inv.get('burn_info', {})
                entry = {
                    'product_id': pid,
                    'active_tokens': inv.get('active_tokens', 0),
                    'estimated_inventory': inv.get('estimated_inventory', 0),
                    'total_tokens': burn.get('total_tokens', 0),
                    'estimated_remaining': burn.get('estimated_remaining', 0),
                    'total_burn': burn.get('total_burn', 0),
                    'fifo_adjustment': burn.get('fifo_adjustment', 0),
                    'days_span': burn.get('days_span', 0),
                    'oldest_batch': burn.get('oldest_batch'),
                    'num_batches': burn.get('num_batches', 0),
                    'hormuz_multiplier': burn.get('hormuz_multiplier', 1.0),
                    'method': burn.get('method', 'unknown'),
                    'batch_breakdown': burn.get('batch_breakdown', []),
                }

                if include_decisions:
                    pins = _pins_for_preview(pid, store_id, what_if_pins)
                    entry['pins'] = pins
                    entry['decisions'] = _project_mlp_decisions(bridge, pid, pins=pins)

                results.append(entry)
            except Exception as e:
                results.append({
                    'product_id': pid,
                    'error': f"{type(e).__name__}: {e}",
                })

    return {
        'generated_at': datetime.now().isoformat(),
        'store_id': store_id,
        'hormuz_preview': bridge_mod._hormuz_cache,
        'include_decisions': include_decisions,
        'projections': results,
    }


def _burn_at(bridge, product_id, hormuz_global, overrides, multiplier):
    """Re-seed the Hormuz cache with `multiplier` for this product and run the
    canonical projection once. Returns the burn_info dict. Batches are
    re-queried from Postgres on every call, so repeated evaluations inside one
    process are safe (no memoised state in the bridge)."""
    ov = dict(overrides or {})
    ov[str(product_id)] = float(multiplier)
    _seed_hormuz_cache(hormuz_global, ov)
    inv = bridge.get_inferred_inventory(product_id)
    burn = inv.get('burn_info', {}) or {}
    burn.setdefault('estimated_remaining', inv.get('estimated_inventory', 0))
    burn.setdefault('total_tokens', 0)
    return burn


def solve_target(product_id, target_remaining, hormuz_global=None,
                 hormuz_overrides=None, store_id='70012004',
                 lo=0.0, hi=3.0, step=0.01):
    """Invert the FIFO depletion sim: find the Hormuz multiplier (on the
    dashboard's 0.01 grid, within [lo, hi]) whose est. remaining lands
    closest to `target_remaining` — the token count the operator physically
    counted on the shelf.

    est_remaining(multiplier) is monotone non-increasing (a lower burn rate
    can only leave more on the shelf), but NOT linear: once a batch empties
    on a given day the unfulfilled demand is discarded rather than carried
    forward, so an analytic inversion drifts. Integer bisection on the 0.01
    grid is exact w.r.t. what the slider can express and costs ~9-12 sim
    evaluations.
    """
    target = int(round(target_remaining))
    evaluations = 0

    with _stdout_to_stderr():
        bridge = MLPInventoryBridge(store_id=store_id, lite_mode=True)
        if hormuz_global is None:
            hormuz_global = bridge_mod._load_hormuz_from_db()['global']
        overrides = {str(k): float(v) for k, v in (hormuz_overrides or {}).items()}

        cache = {}

        def remaining_at(k):
            nonlocal evaluations
            if k not in cache:
                cache[k] = _burn_at(bridge, product_id, hormuz_global, overrides, k * step)
                evaluations += 1
            return cache[k]

        k_lo = int(round(lo / step))
        k_hi = int(round(hi / step))

        burn_lo = remaining_at(k_lo)
        burn_hi = remaining_at(k_hi)
        total_tokens = burn_lo.get('total_tokens', 0)
        ceiling = burn_lo['estimated_remaining']   # most stock the sim can show (mult = lo)
        floor = burn_hi['estimated_remaining']     # least stock the sim can show (mult = hi)

        current = overrides.get(str(product_id), float(hormuz_global))
        k_current = min(max(int(round(current / step)), k_lo), k_hi)

        if ceiling == floor:
            # Multiplier has no effect on this product right now (e.g. no
            # batches, or the sim is pinned). Don't move the slider.
            k_best = k_current
            status = 'exact' if target == ceiling else (
                'clamped_low' if target > ceiling else 'clamped_high')
        elif target > ceiling:
            k_best, status = k_lo, 'clamped_low'
        elif target < floor:
            k_best, status = k_hi, 'clamped_high'
        elif target == floor:
            # Many multipliers may all reach the floor (e.g. remaining == 0).
            # Take the SMALLEST one that does — least aggressive override.
            # Invariant: remaining(a) > target >= remaining(b).
            a, b = k_lo, k_hi
            while b - a > 1:
                m = (a + b) // 2
                if remaining_at(m)['estimated_remaining'] <= target:
                    b = m
                else:
                    a = m
            k_best, status = b, 'exact'
        else:
            # floor < target <= ceiling. Find the LARGEST k whose remaining is
            # still >= target (invariant: remaining(a) >= target > remaining(b)),
            # then choose between it and its right neighbour. When
            # target == ceiling this yields the largest multiplier still at the
            # ceiling — again the least aggressive override.
            a, b = k_lo, k_hi
            while b - a > 1:
                m = (a + b) // 2
                if remaining_at(m)['estimated_remaining'] >= target:
                    a = m
                else:
                    b = m
            ra = remaining_at(a)['estimated_remaining']
            rb = remaining_at(b)['estimated_remaining']
            # Closest to target; on a tie keep the lower multiplier (shows
            # >= target, i.e. errs toward the counted stock).
            k_best = a if abs(ra - target) <= abs(rb - target) else b
            achieved = remaining_at(k_best)['estimated_remaining']
            status = 'exact' if achieved == target else 'nearest'

        burn_best = remaining_at(k_best)
        multiplier = round(k_best * step, 2)

    return {
        'generated_at': datetime.now().isoformat(),
        'store_id': store_id,
        'product_id': str(product_id),
        'target_remaining': target,
        'total_tokens': total_tokens,
        'multiplier': multiplier,
        'achieved_remaining': burn_best['estimated_remaining'],
        'ceiling_remaining': ceiling,
        'floor_remaining': floor,
        'multiplier_range': [round(lo, 2), round(hi, 2)],
        'status': status,
        'evaluations': evaluations,
        'projection': {
            'product_id': str(product_id),
            'total_tokens': total_tokens,
            'estimated_remaining': burn_best['estimated_remaining'],
            'total_burn': burn_best.get('total_burn', 0),
            'days_span': burn_best.get('days_span', 0),
            'num_batches': burn_best.get('num_batches', 0),
            'hormuz_multiplier': multiplier,
            'method': burn_best.get('method', 'unknown'),
            'batch_breakdown': burn_best.get('batch_breakdown', []),
        },
    }


def _pins_for_preview(product_id, store_id, what_if_pins):
    """Pins the preview should honour: the active rows in order_pins, with
    what_if_pins ({product_id: {date: qty | None}}) laid on top. A None value
    lifts a stored pin for the preview only. Nothing is written."""
    pins = {}
    try:
        from Application_env.ai_orchestrator import order_pins
        for r in order_pins.get_pins(product_id=product_id, store_id=store_id):
            pins[str(r['delivery_date'])[:10]] = int(r['quantity'])
    except Exception as e:
        print(f"order pins unreadable for preview ({type(e).__name__}: {e})", file=sys.stderr)
    for day, qty in ((what_if_pins or {}).get(str(product_id)) or {}).items():
        if qty is None:
            pins.pop(str(day)[:10], None)
        else:
            pins[str(day)[:10]] = int(qty)
    return pins


def _project_mlp_decisions(bridge, product_id, pins=None):
    """Run the MLP against synthetic adjustable_dates (next 6 valid delivery
    days) using pipeline_incoming=0. Mirrors what the next pipeline run would
    decide given the previewed Hormuz value, without needing HUB scrape.
    pins ({date: qty}) are applied exactly as the runner applies them."""
    from datetime import date, timedelta

    today = date.today()
    valid_dows = bridge.DELIVERY_DAYS  # {0, 1, 3, 4} = Mon, Tue, Thu, Fri
    adjustable_dates = []
    offset = 1
    while len(adjustable_dates) < 6 and offset < 14:
        d = today + timedelta(days=offset)
        if d.weekday() in valid_dows:
            # Same shape the HUB scraper hands the bridge: 'date' is a
            # 'YYYY-MM-DD' STRING. (A date object here made the bridge's
            # strptime fail inside its bare except, so every date was skipped
            # and the preview came back empty.)
            adjustable_dates.append({
                'date': d.isoformat(),
                'offset_from_today': offset,
                'dow': d.strftime('%a'),
                'fo_value': 0,
                'current_adj': 0,
                'current_so': 0,
            })
        offset += 1

    try:
        decisions = bridge.get_multi_date_decisions(
            product_id=product_id,
            adjustable_dates=adjustable_dates,
            pipeline_incoming=0,
            pins=pins,
        )
        out = []
        for d in decisions:
            qty = int(d.get('final_decision', 0) or 0)
            out.append({
                'date': d.get('delivery_date'),
                'action': 'PIN' if d.get('pinned') else ('ORDER' if qty > 0 else 'HOLD'),
                'qty': qty,
                # Shelf the MLP saw on the delivery morning, before this order lands.
                'stock_after': d.get('projected_stock_at_delivery', 0),
                'confidence': d.get('confidence', 0),
                'override_reason': d.get('override_reason'),
                'pinned': bool(d.get('pinned')),
                'mlp_unpinned_qty': d.get('mlp_unpinned_decision'),
            })
        return out
    except Exception as e:
        return [{'error': f"{type(e).__name__}: {e}"}]


def main():
    parser = argparse.ArgumentParser(description='FIFO depletion projection for dashboard preview')
    parser.add_argument('--products', required=True,
                        help='Comma-separated product IDs (e.g. 500101,500107)')
    parser.add_argument('--hormuz-global', type=float, default=None,
                        help='Override global Hormuz multiplier (preview only)')
    parser.add_argument('--hormuz-overrides', type=str, default=None,
                        help='JSON dict of per-product Hormuz overrides')
    parser.add_argument('--store-id', default='70012004')
    parser.add_argument('--include-decisions', action='store_true',
                        help='Also run MLP for projected HOLD/ORDER decisions (slower)')
    parser.add_argument('--what-if-pins', type=str, default=None,
                        help='Preview-only operator pins laid over the stored ones, JSON '
                             '{"PRODUCT": {"YYYY-MM-DD": QTY}} (QTY null lifts a stored pin). '
                             'Needs --include-decisions. Nothing is saved.')
    parser.add_argument('--json', action='store_true',
                        help='Emit JSON to stdout (default: pretty-print)')
    parser.add_argument('--solve-target', type=int, default=None,
                        help='Solve mode: find the Hormuz multiplier whose est. '
                             'remaining hits this token count for the (single) '
                             'product in --products')
    args = parser.parse_args()

    # Silence info-level logging on stderr noise to keep stdout clean for JSON
    logging.getLogger().setLevel(logging.WARNING)

    products = [p.strip() for p in args.products.split(',') if p.strip()]
    overrides = json.loads(args.hormuz_overrides) if args.hormuz_overrides else {}

    if args.solve_target is not None:
        if len(products) != 1:
            parser.error('--solve-target requires exactly one product in --products')
        if args.solve_target < 0:
            parser.error('--solve-target must be >= 0')
        payload = solve_target(
            product_id=products[0],
            target_remaining=args.solve_target,
            hormuz_global=args.hormuz_global,
            hormuz_overrides=overrides,
            store_id=args.store_id,
        )
    else:
        payload = project(
            products=products,
            hormuz_global=args.hormuz_global,
            hormuz_overrides=overrides,
            store_id=args.store_id,
            include_decisions=args.include_decisions,
            what_if_pins=json.loads(args.what_if_pins) if args.what_if_pins else None,
        )

    if args.json:
        json.dump(payload, sys.stdout, default=str)
        sys.stdout.write('\n')
    else:
        json.dump(payload, sys.stdout, default=str, indent=2)
        sys.stdout.write('\n')


if __name__ == '__main__':
    main()
