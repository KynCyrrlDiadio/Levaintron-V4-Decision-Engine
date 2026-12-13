#!/usr/bin/env python3
"""
Multi-seed grade sweep for weather-aware MLPs.

Runs each of the 4 weather-aware simulators across N seeds and reports
median + min/max for fill rate, return rate, stockout %, overstock %, and grade.
Single-seed grades shift ±5-10 points; this firms up the absolute call.
"""
import contextlib
import importlib
import io
import os
import random
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'tests' / 'real_data_simulation'))

os.environ.setdefault('DEMO_DATABASE_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo')

WEATHER_SKUS = ['500105', '500104', '500106', '500108']
SEEDS = [42, 7, 13, 99, 1234, 2025, 8675]
DAYS = 365
START = datetime(2025, 1, 1)


def find_simulator_class(module):
    for name in dir(module):
        obj = getattr(module, name)
        if isinstance(obj, type) and name.endswith('SimulatorV9'):
            return obj
    return None


def grade(ret, so, os_pct):
    if ret <= 3 and so < 3 and os_pct < 10: return 'A+'
    if ret <= 5 and so < 5: return 'A'
    if ret <= 8 and so < 8: return 'B'
    if ret <= 12: return 'C'
    return 'D'


def run_one(sku, seed):
    mod_name = f'simulator_{sku}'
    if mod_name in sys.modules:
        del sys.modules[mod_name]
    mod = importlib.import_module(mod_name)
    cls = find_simulator_class(mod)

    random.seed(seed)
    np.random.seed(seed)

    sim = cls(simulation_days=DAYS, start_date=START, sku=sku, store_id='70012004')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        results = sim.run(verbose=False)

    return {
        'fill': results['fill_rate'],
        'ret':  results['return_rate'],
        'so':   results['stockout_pct'],
        'os':   results['overstock_pct'],
        'delivered': results['total_delivered'],
        'sold': results['total_sold'],
        'cancels': results['order_cancellations'],
        'grade': grade(results['return_rate'], results['stockout_pct'], results['overstock_pct']),
    }


def stats(vals):
    return min(vals), statistics.median(vals), max(vals), statistics.stdev(vals) if len(vals) > 1 else 0.0


def main():
    print('=' * 100)
    print(f'  MULTI-SEED GRADE SWEEP — {len(SEEDS)} seeds × {DAYS} days × {len(WEATHER_SKUS)} models')
    print(f'  Seeds: {SEEDS}')
    print('=' * 100)

    summary = {}
    for sku in WEATHER_SKUS:
        print(f'\n--- SKU {sku} ---')
        runs = []
        for seed in SEEDS:
            r = run_one(sku, seed)
            runs.append(r)
            print(f'  seed={seed:5d}: fill={r["fill"]:5.1f}%  ret={r["ret"]:4.1f}%  so={r["so"]:4.1f}%  os={r["os"]:5.1f}%  '
                  f'delivered={r["delivered"]:>5}  cancels={r["cancels"]:>3}  grade={r["grade"]}')

        fills  = [r['fill'] for r in runs]
        rets   = [r['ret']  for r in runs]
        sos    = [r['so']   for r in runs]
        oses   = [r['os']   for r in runs]
        grades = [r['grade'] for r in runs]
        grade_dist = Counter(grades)
        median_grade = max(grade_dist.items(), key=lambda x: (x[1], -'ABCD+'.index(x[0][0]) if x[0] else 0))[0]

        f_min, f_med, f_max, f_std = stats(fills)
        r_min, r_med, r_max, r_std = stats(rets)
        s_min, s_med, s_max, s_std = stats(sos)
        o_min, o_med, o_max, o_std = stats(oses)

        print(f'  ─────────────────────────────────────────────────────────────────────────────')
        print(f'  median:           fill={f_med:5.1f}%  ret={r_med:4.1f}%  so={s_med:4.1f}%  os={o_med:5.1f}%')
        print(f'  range (min-max):  fill={f_min:5.1f}-{f_max:.1f}  ret={r_min:.1f}-{r_max:.1f}  so={s_min:.1f}-{s_max:.1f}  os={o_min:.1f}-{o_max:.1f}')
        print(f'  std dev:          fill={f_std:.2f}  ret={r_std:.2f}  so={s_std:.2f}  os={o_std:.2f}')
        print(f'  grade distribution: {dict(grade_dist)}  →  median grade: {median_grade}')

        summary[sku] = {
            'fill': f_med, 'ret': r_med, 'so': s_med, 'os': o_med,
            'fill_std': f_std, 'grade': median_grade, 'grade_dist': dict(grade_dist),
        }

    print('\n' + '=' * 100)
    print('  SUMMARY')
    print('=' * 100)
    print(f"  {'SKU':<8} {'fill (med)':>10} {'ret':>6} {'stockout':>9} {'overstock':>10}  {'grade':>6}  grade_dist")
    print('  ' + '-' * 96)
    for sku in WEATHER_SKUS:
        s = summary[sku]
        print(f'  {sku:<8} {s["fill"]:>9.1f}% {s["ret"]:>5.1f}% {s["so"]:>8.1f}% {s["os"]:>9.1f}%  {s["grade"]:>6}  {s["grade_dist"]}')


if __name__ == '__main__':
    main()
