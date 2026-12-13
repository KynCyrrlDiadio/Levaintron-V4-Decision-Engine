#!/usr/bin/env python3
"""
Plot rye bread seasonal trend from daily_sales_log.
Shows actual data points, monthly averages, and interpolated trend.
Highlights gaps in data coverage.

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python scripts/plot_rye_seasonal_trend.py
"""

import os
import sys
from datetime import date, timedelta
from collections import defaultdict

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import psycopg2

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")

SKU = '500107'
STORE_ID = '70012004'

MONTHS_FULL = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
               'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def load_data():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        SELECT sale_date, day_of_week, pieces_sold, month, year
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        ORDER BY sale_date
    """, (SKU, STORE_ID))
    rows = cur.fetchall()

    cur.execute("""
        SELECT month, 
               ROUND(AVG(pieces_sold)::numeric, 2) as avg_sales,
               MIN(pieces_sold) as min_sales,
               MAX(pieces_sold) as max_sales,
               COUNT(*) as sample_days
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        GROUP BY month
        ORDER BY month
    """, (SKU, STORE_ID))
    monthly = cur.fetchall()

    cur.execute("""
        SELECT day_of_week, 
               ROUND(AVG(pieces_sold)::numeric, 2) as avg_sales,
               COUNT(*) as sample_days
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        GROUP BY day_of_week
    """, (SKU, STORE_ID))
    dow = cur.fetchall()

    cur.execute("""
        SELECT ROUND(AVG(pieces_sold)::numeric, 2) FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
    """, (SKU, STORE_ID))
    overall_avg = float(cur.fetchone()[0])

    cur.close()
    conn.close()

    return rows, monthly, dow, overall_avg


def plot_trend(rows, monthly, dow, overall_avg):
    fig, axes = plt.subplots(4, 1, figsize=(16, 20))
    fig.suptitle(f'NB 500 Rye Bread (SKU {SKU}) — Seasonal Data Analysis\n'
                 f'Store {STORE_ID} | {len(rows)} data points | Overall avg: {overall_avg}/day',
                 fontsize=14, fontweight='bold')

    dates = [r[0] for r in rows]
    sales = [r[2] for r in rows]

    ax = axes[0]
    ax.scatter(dates, sales, s=15, alpha=0.6, color='#2196F3', zorder=3, label=f'Daily sales ({len(rows)} points)')

    window = 7
    if len(sales) > window:
        moving_avg = []
        for i in range(len(sales)):
            start = max(0, i - window + 1)
            moving_avg.append(np.mean(sales[start:i+1]))
        ax.plot(dates, moving_avg, 'red', linewidth=2, alpha=0.8, label=f'{window}-day moving avg')

    ax.axhline(y=overall_avg, color='green', linestyle='--', alpha=0.5, label=f'Overall avg ({overall_avg})')

    if len(dates) >= 2:
        all_dates = []
        d = dates[0]
        while d <= dates[-1]:
            all_dates.append(d)
            d += timedelta(days=1)

        recorded_dates = set(dates)
        gap_dates = [d for d in all_dates if d not in recorded_dates]
        if gap_dates:
            ax.scatter(gap_dates, [0]*len(gap_dates), marker='|', color='red', 
                      s=20, alpha=0.3, label=f'Missing days ({len(gap_dates)})')

    ax.set_ylabel('Pieces Sold')
    ax.set_title('Daily Sales Timeline (with gaps highlighted)')
    ax.legend(loc='upper right', fontsize=9)
    ax.grid(axis='y', alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')

    ax = axes[1]
    monthly_dict = {int(r[0]): {'avg': float(r[1]), 'min': int(r[2]), 'max': int(r[3]), 'days': int(r[4])} for r in monthly}

    all_months = list(range(1, 13))
    avgs = []
    mins_vals = []
    maxs_vals = []
    days_count = []
    colors = []
    has_data = []

    for m in all_months:
        if m in monthly_dict:
            avgs.append(monthly_dict[m]['avg'])
            mins_vals.append(monthly_dict[m]['min'])
            maxs_vals.append(monthly_dict[m]['max'])
            days_count.append(monthly_dict[m]['days'])
            has_data.append(True)
            colors.append('#4CAF50')
        else:
            avgs.append(overall_avg)
            mins_vals.append(0)
            maxs_vals.append(0)
            days_count.append(0)
            has_data.append(False)
            colors.append('#FF5722')

    x = np.arange(12)
    bars = ax.bar(x, avgs, color=colors, alpha=0.7, edgecolor='black', linewidth=0.5)

    for m in all_months:
        if m in monthly_dict:
            md = monthly_dict[m]
            ax.plot([m-1, m-1], [md['min'], md['max']], color='black', linewidth=2, alpha=0.5)
            ax.plot([m-1-0.1, m-1+0.1], [md['min'], md['min']], color='black', linewidth=2, alpha=0.5)
            ax.plot([m-1-0.1, m-1+0.1], [md['max'], md['max']], color='black', linewidth=2, alpha=0.5)

    for i, (m, avg, days) in enumerate(zip(all_months, avgs, days_count)):
        label = f'{avg:.1f}\n({days}d)' if days > 0 else f'NO DATA\n(est {avg:.1f})'
        ax.text(i, avg + 0.5, label, ha='center', va='bottom', fontsize=8, fontweight='bold')

    ax.axhline(y=overall_avg, color='blue', linestyle='--', alpha=0.5, label=f'Overall avg ({overall_avg})')
    ax.set_xticks(x)
    ax.set_xticklabels(MONTHS_FULL)
    ax.set_ylabel('Avg Pieces/Day')
    ax.set_title('Monthly Average Sales (green=real data, red=no data/estimated)')
    ax.legend(loc='upper right')
    ax.grid(axis='y', alpha=0.3)

    ax = axes[2]
    multipliers_actual = []
    multipliers_used = {
        1: 1.47, 2: 1.13, 3: 0.95, 4: 0.85,
        5: 1.07, 6: 0.77, 7: 0.97, 8: 1.00,
        9: 1.07, 10: 0.92, 11: 0.95, 12: 0.89
    }

    for m in all_months:
        if m in monthly_dict:
            mult = monthly_dict[m]['avg'] / overall_avg
            multipliers_actual.append(round(mult, 3))
        else:
            multipliers_actual.append(None)

    mult_used_list = [multipliers_used[m] for m in all_months]
    mult_actual_valid = [(m, v) for m, v in zip(all_months, multipliers_actual) if v is not None]

    ax.plot(x, mult_used_list, 'b-o', linewidth=2, markersize=8, label='Used in training', zorder=3)

    if mult_actual_valid:
        actual_x = [m-1 for m, _ in mult_actual_valid]
        actual_y = [v for _, v in mult_actual_valid]
        ax.scatter(actual_x, actual_y, color='red', s=100, zorder=4, label='Actual from data', marker='D')

        for mx, my in zip(actual_x, actual_y):
            ax.annotate(f'{my:.2f}', (mx, my), textcoords="offset points",
                       xytext=(0, 12), ha='center', fontsize=8, color='red', fontweight='bold')

    for i, mu in enumerate(mult_used_list):
        ax.annotate(f'{mu:.2f}', (i, mu), textcoords="offset points",
                   xytext=(0, -15), ha='center', fontsize=8, color='blue')

    no_data_months = [m-1 for m in all_months if m not in monthly_dict]
    if no_data_months:
        for nm in no_data_months:
            ax.axvspan(nm-0.4, nm+0.4, alpha=0.15, color='red')

    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5, label='Baseline (1.0)')
    ax.set_xticks(x)
    ax.set_xticklabels(MONTHS_FULL)
    ax.set_ylabel('Multiplier')
    ax.set_title('Seasonal Multipliers: Training vs Actual (red shading = no data, estimated)')
    ax.legend(loc='upper right')
    ax.grid(axis='y', alpha=0.3)

    ax = axes[3]
    dow_order = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    dow_dict = {r[0]: {'avg': float(r[1]), 'days': int(r[2])} for r in dow}

    dow_avgs = [dow_dict.get(d, {}).get('avg', overall_avg) for d in dow_order]
    dow_days = [dow_dict.get(d, {}).get('days', 0) for d in dow_order]

    dow_mults_actual = [a / overall_avg for a in dow_avgs]
    dow_mults_used = [1.01, 1.17, 0.91, 0.88, 1.05, 0.94, 1.04]

    dx = np.arange(7)
    width = 0.35
    ax.bar(dx - width/2, dow_mults_actual, width, label='Actual from data', color='#F44336', alpha=0.7)
    ax.bar(dx + width/2, dow_mults_used, width, label='Used in training', color='#2196F3', alpha=0.7)

    for i, (act, used, days) in enumerate(zip(dow_mults_actual, dow_mults_used, dow_days)):
        ax.text(i - width/2, act + 0.02, f'{act:.2f}\n({days}d)', ha='center', fontsize=7)
        ax.text(i + width/2, used + 0.02, f'{used:.2f}', ha='center', fontsize=7)

    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax.set_xticks(dx)
    ax.set_xticklabels(dow_order)
    ax.set_ylabel('Multiplier')
    ax.set_title('Day-of-Week Multipliers: Actual vs Training')
    ax.legend()
    ax.grid(axis='y', alpha=0.3)

    plt.tight_layout(rect=[0, 0, 1, 0.96])

    save_path = 'charts/rye_seasonal_trend_analysis.png'
    os.makedirs('charts', exist_ok=True)
    plt.savefig(save_path, dpi=150, bbox_inches='tight', facecolor='white')
    print(f"\nChart saved to: {save_path}")
    plt.close()

    print("\n" + "=" * 60)
    print("  DATA COVERAGE REPORT")
    print("=" * 60)
    total_possible = 0
    total_recorded = len(rows)
    first_date = dates[0] if dates else None
    last_date = dates[-1] if dates else None
    if first_date and last_date:
        total_possible = (last_date - first_date).days + 1

    print(f"  Date range: {first_date} to {last_date}")
    print(f"  Total days in range: {total_possible}")
    print(f"  Days with data:      {total_recorded}")
    print(f"  Missing days:        {total_possible - total_recorded}")
    print(f"  Coverage:            {total_recorded/max(1,total_possible)*100:.1f}%")

    print(f"\n  Monthly coverage:")
    for m in all_months:
        if m in monthly_dict:
            md = monthly_dict[m]
            status = "OK" if md['days'] >= 20 else "SPARSE" if md['days'] >= 10 else "THIN"
            print(f"    {MONTHS_FULL[m-1]:>3}: {md['days']:>3} days | avg {md['avg']:>5.1f} | "
                  f"range {md['min']:>2}-{md['max']:<2} | mult {md['avg']/overall_avg:.3f} | {status}")
        else:
            print(f"    {MONTHS_FULL[m-1]:>3}:   0 days | NO DATA — using estimate {overall_avg:.1f} | mult {multipliers_used[m]:.3f} | ESTIMATED")

    print("=" * 60)


def main():
    print("Loading rye sales data from PostgreSQL...")
    rows, monthly, dow, overall_avg = load_data()
    print(f"  Loaded {len(rows)} daily records, overall avg: {overall_avg}/day")
    plot_trend(rows, monthly, dow, overall_avg)


if __name__ == "__main__":
    main()
