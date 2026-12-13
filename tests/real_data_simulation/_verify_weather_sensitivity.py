#!/usr/bin/env python3
"""
Counterfactual harness — does each weather-aware MLP actually use outdoor_score?

For each of the 9-input models (500105, 500104, 500106, 500108):
  Run A: normal weather (real seasonal scores)
  Run B: same seed, but the MLP sees outdoor_score=0.5 every day
         (world demand still responds to real weather — only the model input is neutralized)

Diff: order qty distribution, fill rate, return rate, stockout %.
If A == B → the MLP is ignoring its 9th input.
"""
import os
import sys
import random
import importlib
from collections import Counter
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'tests' / 'real_data_simulation'))

os.environ.setdefault('DEMO_DATABASE_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo')

WEATHER_SKUS = ['500105', '500104', '500106', '500108']
SEED = 42
DAYS = 365
START = '2025-01-01'

NEUTRAL_SCORE = 0.5


def make_neutralized_observable(orig_method):
    """Wrap _get_observable_data so MLP sees outdoor_score=NEUTRAL_SCORE for ALL future dates.
    Patches both the legacy single 'outdoor_score' field and the per-delivery-date dict."""
    def wrapped(self, day, returns_rate, outdoor_score):
        obs = orig_method(self, day, returns_rate, outdoor_score)
        obs['outdoor_score'] = NEUTRAL_SCORE
        if 'outdoor_scores_by_date' in obs:
            obs['outdoor_scores_by_date'] = {d: NEUTRAL_SCORE for d in obs['outdoor_scores_by_date']}
        return obs
    return wrapped


def find_simulator_class(module):
    for name in dir(module):
        obj = getattr(module, name)
        if isinstance(obj, type) and name.endswith('SimulatorV9'):
            return obj
    return None


def run_one(sku, neutralize):
    # Fresh import each run so module-level state (model load, RNG hooks) resets cleanly.
    mod_name = f'simulator_{sku}'
    if mod_name in sys.modules:
        del sys.modules[mod_name]
    from datetime import datetime
    mod = importlib.import_module(mod_name)
    sim_cls = find_simulator_class(mod)
    if sim_cls is None:
        raise RuntimeError(f'No SimulatorV9 class in {mod_name}')

    if neutralize:
        sim_cls._get_observable_data = make_neutralized_observable(sim_cls._get_observable_data)

    random.seed(SEED)
    np.random.seed(SEED)

    sim = sim_cls(
        simulation_days=DAYS,
        start_date=datetime.strptime(START, '%Y-%m-%d'),
        sku=sku,
        store_id='70012004',
    )

    # Suppress per-day verbose; capture results dict
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        results = sim.run(verbose=False)

    # Pull MLP-driven decision history from the operator and the actual delivery schedule
    deliveries = []
    for d in sim.daily_records:
        if d['delivery'] > 0 or d['date'].weekday() in [0,1,3,4]:
            deliveries.append(d['delivery'])

    return {
        'fill_rate': results['fill_rate'],
        'return_rate': results['return_rate'],
        'stockout_pct': results['stockout_pct'],
        'overstock_pct': results['overstock_pct'],
        'total_delivered': results['total_delivered'],
        'total_sold': results['total_sold'],
        'cancellations': results['order_cancellations'],
        'delivery_dist': dict(Counter(deliveries)),
        'mlp_decisions': dict(Counter(d['new_qty'] for d in sim.operator.decision_history)) if hasattr(sim.operator, 'decision_history') and sim.operator.decision_history else {},
    }


def diff(a, b):
    return {
        'fill_rate':     round(b['fill_rate'] - a['fill_rate'], 2),
        'return_rate':   round(b['return_rate'] - a['return_rate'], 2),
        'stockout_pct':  round(b['stockout_pct'] - a['stockout_pct'], 2),
        'overstock_pct': round(b['overstock_pct'] - a['overstock_pct'], 2),
        'delivered':     b['total_delivered'] - a['total_delivered'],
        'sold':          b['total_sold'] - a['total_sold'],
        'cancellations': b['cancellations'] - a['cancellations'],
    }


def main():
    print('=' * 78)
    print(f'  WEATHER COUNTERFACTUAL — seed={SEED}, days={DAYS}, start={START}')
    print(f'  RUN A: real seasonal weather   |   RUN B: MLP forced to outdoor_score=0.5')
    print(f'  World demand uses real weather in BOTH runs (isolates MLP sensitivity)')
    print('=' * 78)

    summary = []
    for sku in WEATHER_SKUS:
        print(f'\n--- SKU {sku} ---')
        a = run_one(sku, neutralize=False)
        b = run_one(sku, neutralize=True)
        d = diff(a, b)

        print(f'  Fill rate:    A={a["fill_rate"]:5.1f}%  B={b["fill_rate"]:5.1f}%  diff={d["fill_rate"]:+.2f}')
        print(f'  Return rate:  A={a["return_rate"]:5.1f}%  B={b["return_rate"]:5.1f}%  diff={d["return_rate"]:+.2f}')
        print(f'  Stockout %:   A={a["stockout_pct"]:5.1f}%  B={b["stockout_pct"]:5.1f}%  diff={d["stockout_pct"]:+.2f}')
        print(f'  Overstock %:  A={a["overstock_pct"]:5.1f}%  B={b["overstock_pct"]:5.1f}%  diff={d["overstock_pct"]:+.2f}')
        print(f'  Delivered:    A={a["total_delivered"]:5d}    B={b["total_delivered"]:5d}    diff={d["delivered"]:+d}')
        print(f'  Sold:         A={a["total_sold"]:5d}    B={b["total_sold"]:5d}    diff={d["sold"]:+d}')
        print(f'  Cancellations:A={a["cancellations"]:5d}    B={b["cancellations"]:5d}    diff={d["cancellations"]:+d}')
        print(f'  Delivery distribution:')
        all_keys = sorted(set(a['delivery_dist'].keys()) | set(b['delivery_dist'].keys()))
        for k in all_keys:
            ax, bx = a['delivery_dist'].get(k, 0), b['delivery_dist'].get(k, 0)
            print(f'    qty={k:3d}:  A={ax:4d}  B={bx:4d}  diff={bx-ax:+d}')

        # Quick verdict
        total_diff = abs(d['delivered']) + abs(d['cancellations'])
        if total_diff == 0 and abs(d['fill_rate']) < 0.1 and abs(d['return_rate']) < 0.1:
            verdict = 'IGNORING WEATHER (identical outputs)'
        elif total_diff < 5 and abs(d['fill_rate']) < 0.5:
            verdict = 'WEAK weather signal'
        elif total_diff < 20:
            verdict = 'MODERATE weather signal'
        else:
            verdict = 'STRONG weather signal'
        print(f'  >>> Verdict: {verdict}')
        summary.append((sku, verdict, d))

    print('\n' + '=' * 78)
    print('  SUMMARY')
    print('=' * 78)
    print(f"  {'SKU':<8} {'verdict':<40} {'Δdelivered':>11} {'Δfill%':>8}")
    for sku, verdict, d in summary:
        print(f'  {sku:<8} {verdict:<40} {d["delivered"]:+11d} {d["fill_rate"]:+8.2f}')


if __name__ == '__main__':
    main()
