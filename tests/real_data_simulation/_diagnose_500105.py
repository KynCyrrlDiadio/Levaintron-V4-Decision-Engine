#!/usr/bin/env python3
"""
Diagnose 500105 (HB Original / hot dog buns) variance across seeds.

Worst seed (42) → C grade (fill 93.8%, stockout 9.9%, return 6.6%)
Best seed (1234) → A grade (fill 98.1%, stockout 3.6%, return 2.2%)

What changes between them? Where do the stockouts cluster? What weather conditions
correlate with bad decisions? Compare side-by-side per month.
"""
import contextlib
import importlib
import io
import os
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'tests' / 'real_data_simulation'))

os.environ.setdefault('DEMO_DATABASE_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo')

SKU = '500105'
DAYS = 365
START = datetime(2025, 1, 1)


def find_simulator_class(module):
    for name in dir(module):
        obj = getattr(module, name)
        if isinstance(obj, type) and name.endswith('SimulatorV9'):
            return obj
    return None


def run_seed(seed):
    mod_name = f'simulator_{SKU}'
    if mod_name in sys.modules:
        del sys.modules[mod_name]
    mod = importlib.import_module(mod_name)
    cls = find_simulator_class(mod)

    random.seed(seed)
    np.random.seed(seed)

    sim = cls(simulation_days=DAYS, start_date=START, sku=SKU, store_id='70012004')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        results = sim.run(verbose=False)
    return sim, results


def aggregate_monthly(daily_records):
    by_month = defaultdict(lambda: {
        'days': 0, 'demand': 0, 'sold': 0, 'delivered': 0, 'returned': 0,
        'stockouts': 0, 'overstock_days': 0,
        'avg_stock': [], 'wx_scores': [],
        'lost_sales_days': 0, 'lost_sales_qty': 0,
    })
    for r in daily_records:
        m = r['date'].month
        bm = by_month[m]
        bm['days'] += 1
        bm['demand'] += r['demand']
        bm['sold'] += r['sales']
        bm['delivered'] += r['delivery']
        bm['returned'] += r['returns_processed']
        bm['avg_stock'].append(r['stock'])
        bm['wx_scores'].append(r['outdoor_score'])
        if r['stock'] == 0:
            bm['stockouts'] += 1
        if r['stock'] > 24:
            bm['overstock_days'] += 1
        if r['demand'] > r['sales']:
            bm['lost_sales_days'] += 1
            bm['lost_sales_qty'] += (r['demand'] - r['sales'])
    return by_month


def find_stockout_clusters(daily_records):
    """Find consecutive runs of stockout days, return list of (start_date, length, surrounding_wx)."""
    clusters = []
    i = 0
    while i < len(daily_records):
        if daily_records[i]['stock'] == 0:
            start = i
            while i < len(daily_records) and daily_records[i]['stock'] == 0:
                i += 1
            length = i - start
            window_start = max(0, start - 3)
            wx = [daily_records[j]['outdoor_score'] for j in range(window_start, start)]
            avg_wx_before = sum(wx) / len(wx) if wx else 0
            clusters.append({
                'start': daily_records[start]['date'],
                'length': length,
                'avg_wx_3day_before': avg_wx_before,
                'demand_during': sum(daily_records[j]['demand'] for j in range(start, start + length)),
            })
        else:
            i += 1
    return clusters


def main():
    print('=' * 100)
    print(f'  500105 DIAGNOSTIC — comparing worst seed (42, C) vs best seed (1234, A)')
    print('=' * 100)

    sim_bad, res_bad = run_seed(42)
    sim_good, res_good = run_seed(1234)

    by_month_bad = aggregate_monthly(sim_bad.daily_records)
    by_month_good = aggregate_monthly(sim_good.daily_records)

    print(f'\n{"Month":<6} {"Bad: SO/days":>12} {"Bad: fill%":>10} {"Bad: ret%":>10} {"Bad: avgWx":>11}  ||  '
          f'{"Good: SO/days":>13} {"Good: fill%":>11} {"Good: ret%":>11} {"Good: avgWx":>12}  Δstockouts')
    print('-' * 130)

    month_names = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    bad_total_so, good_total_so = 0, 0
    for m in range(1, 13):
        b = by_month_bad[m]
        g = by_month_good[m]
        b_fill = (b['sold'] / max(1, b['demand'])) * 100
        g_fill = (g['sold'] / max(1, g['demand'])) * 100
        b_ret = (b['returned'] / max(1, b['delivered'])) * 100
        g_ret = (g['returned'] / max(1, g['delivered'])) * 100
        b_wx = sum(b['wx_scores']) / len(b['wx_scores']) if b['wx_scores'] else 0
        g_wx = sum(g['wx_scores']) / len(g['wx_scores']) if g['wx_scores'] else 0
        delta = b['stockouts'] - g['stockouts']
        bad_total_so += b['stockouts']
        good_total_so += g['stockouts']
        marker = ' ⚠️' if delta >= 3 else ''
        print(f'{month_names[m-1]:<6} {b["stockouts"]:>5}/{b["days"]:<6} {b_fill:>9.1f}% {b_ret:>9.1f}% {b_wx:>10.3f}  ||  '
              f'{g["stockouts"]:>5}/{g["days"]:<7} {g_fill:>10.1f}% {g_ret:>10.1f}% {g_wx:>11.3f}  {delta:+d}{marker}')

    print(f'\nTotal stockout days: bad={bad_total_so}, good={good_total_so}, delta={bad_total_so - good_total_so}')

    print(f'\n{"=" * 100}')
    print('  STOCKOUT CLUSTERS in worst seed (42)')
    print('=' * 100)
    clusters_bad = find_stockout_clusters(sim_bad.daily_records)
    print(f'  Total clusters: {len(clusters_bad)} | Total stockout days: {sum(c["length"] for c in clusters_bad)}')
    for c in clusters_bad:
        print(f'  {c["start"].strftime("%a %b %d")}  length={c["length"]}d  avg_wx_3d_before={c["avg_wx_3day_before"]:.3f}  unmet_demand={c["demand_during"]}')

    print(f'\n{"=" * 100}')
    print('  STOCKOUT CLUSTERS in best seed (1234)')
    print('=' * 100)
    clusters_good = find_stockout_clusters(sim_good.daily_records)
    print(f'  Total clusters: {len(clusters_good)} | Total stockout days: {sum(c["length"] for c in clusters_good)}')
    for c in clusters_good:
        print(f'  {c["start"].strftime("%a %b %d")}  length={c["length"]}d  avg_wx_3d_before={c["avg_wx_3day_before"]:.3f}  unmet_demand={c["demand_during"]}')

    print(f'\n{"=" * 100}')
    print('  ORDER CLASS DISTRIBUTION — bad vs good')
    print('=' * 100)
    from collections import Counter
    bad_orders = Counter(r['delivery'] for r in sim_bad.daily_records if r['delivery'] > 0 or r['date'].weekday() in [0,1,3,4])
    good_orders = Counter(r['delivery'] for r in sim_good.daily_records if r['delivery'] > 0 or r['date'].weekday() in [0,1,3,4])
    all_keys = sorted(set(bad_orders.keys()) | set(good_orders.keys()))
    print(f'  qty   bad  good  delta')
    for k in all_keys:
        b = bad_orders.get(k, 0)
        g = good_orders.get(k, 0)
        print(f'  {k:>3}  {b:>4}  {g:>4}  {b-g:+d}')

    print(f'\n  Total delivered: bad={res_bad["total_delivered"]}, good={res_good["total_delivered"]}, delta={res_bad["total_delivered"] - res_good["total_delivered"]}')
    print(f'  Total demand:    bad={res_bad["total_demand"]}, good={res_good["total_demand"]}, delta={res_bad["total_demand"] - res_good["total_demand"]}')
    print(f'  Total sold:      bad={res_bad["total_sold"]}, good={res_good["total_sold"]}, delta={res_bad["total_sold"] - res_good["total_sold"]}')
    print(f'  Total lost:      bad={res_bad["total_lost_sales"]}, good={res_good["total_lost_sales"]}, delta={res_bad["total_lost_sales"] - res_good["total_lost_sales"]}')


if __name__ == '__main__':
    main()
