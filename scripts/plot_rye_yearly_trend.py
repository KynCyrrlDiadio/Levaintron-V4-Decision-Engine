#!/usr/bin/env python3
"""
Plot a clean yearly trend line for rye bread demand, divided into 12 months.
Shows interpolated curve with actual data points overlaid.

Usage:
    python scripts/plot_rye_yearly_trend.py
"""

import os
from collections import defaultdict

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from scipy.interpolate import CubicSpline
import psycopg2

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")
SKU = '500107'
STORE_ID = '70012004'
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
          'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def load_data():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        SELECT sale_date, pieces_sold, month
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        ORDER BY sale_date
    """, (SKU, STORE_ID))
    rows = cur.fetchall()

    cur.execute("""
        SELECT ROUND(AVG(pieces_sold)::numeric, 2)
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
    """, (SKU, STORE_ID))
    overall_avg = float(cur.fetchone()[0])

    cur.close()
    conn.close()
    return rows, overall_avg


def main():
    rows, overall_avg = load_data()
    print(f"Loaded {len(rows)} records, overall avg: {overall_avg}/day")

    monthly_data = defaultdict(list)
    for _, sold, month in rows:
        monthly_data[month].append(sold)

    monthly_avgs = {}
    monthly_counts = {}
    for m in range(1, 13):
        if m in monthly_data and len(monthly_data[m]) >= 3:
            monthly_avgs[m] = np.mean(monthly_data[m])
            monthly_counts[m] = len(monthly_data[m])
        else:
            monthly_avgs[m] = None
            monthly_counts[m] = 0

    known_m = [m for m in range(1, 13) if monthly_avgs[m] is not None]
    known_v = [monthly_avgs[m] for m in known_m]

    all_m = list(range(1, 13))
    all_v = []
    for m in all_m:
        if monthly_avgs[m] is not None:
            all_v.append(monthly_avgs[m])
        else:
            nbrs = []
            for delta in range(1, 7):
                before = ((m - 1 - delta) % 12) + 1
                after = ((m - 1 + delta) % 12) + 1
                if monthly_avgs[before] is not None:
                    nbrs.append((delta, monthly_avgs[before]))
                if monthly_avgs[after] is not None:
                    nbrs.append((delta, monthly_avgs[after]))
                if len(nbrs) >= 4:
                    break
            if nbrs:
                weights = [1.0 / d for d, _ in nbrs]
                vals = [v for _, v in nbrs]
                all_v.append(sum(w * v for w, v in zip(weights, vals)) / sum(weights))
            else:
                all_v.append(overall_avg)

    ext_m = [m - 12 for m in all_m] + all_m + [m + 12 for m in all_m]
    ext_v = list(all_v) + list(all_v) + list(all_v)

    cs = CubicSpline(ext_m, ext_v, bc_type='not-a-knot')

    x_smooth = np.linspace(1, 12, 365)
    y_smooth = cs(x_smooth)
    y_smooth = np.clip(y_smooth, min(all_v) * 0.85, max(all_v) * 1.05)

    interp_avgs = {}
    for m in range(1, 13):
        interp_avgs[m] = monthly_avgs[m] if monthly_avgs[m] is not None else max(1.0, float(cs(m)))

    fig, ax = plt.subplots(figsize=(16, 7))

    ax.fill_between(x_smooth, overall_avg, y_smooth,
                    where=(y_smooth >= overall_avg),
                    color='#4CAF50', alpha=0.15, interpolate=True)
    ax.fill_between(x_smooth, overall_avg, y_smooth,
                    where=(y_smooth < overall_avg),
                    color='#F44336', alpha=0.15, interpolate=True)

    ax.plot(x_smooth, y_smooth, color='#1565C0', linewidth=3, zorder=3,
            label='Interpolated seasonal trend')

    data_x, data_y, nodata_x, nodata_y = [], [], [], []
    for m in range(1, 13):
        if monthly_avgs[m] is not None:
            data_x.append(m)
            data_y.append(monthly_avgs[m])
        else:
            nodata_x.append(m)
            nodata_y.append(interp_avgs[m])

    ax.scatter(data_x, data_y, s=120, color='#1B5E20', zorder=5, marker='o',
               edgecolors='white', linewidths=2, label='Actual monthly avg')
    ax.scatter(nodata_x, nodata_y, s=120, color='#FF9800', zorder=5, marker='D',
               edgecolors='white', linewidths=2, label='Interpolated (no data)')

    for m in range(1, 13):
        val = interp_avgs[m]
        days = monthly_counts[m]
        if monthly_avgs[m] is not None:
            label = f'{val:.1f}\n({days}d)'
            color = '#1B5E20'
        else:
            label = f'{val:.1f}\n(est)'
            color = '#E65100'
        ax.annotate(label, (m, val), textcoords="offset points",
                   xytext=(0, 18), ha='center', fontsize=9, fontweight='bold',
                   color=color)

    ax.axhline(y=overall_avg, color='gray', linestyle='--', linewidth=1.5, alpha=0.6,
               label=f'Overall avg ({overall_avg}/day)')

    for m in range(1, 13):
        ax.axvline(x=m - 0.5, color='#E0E0E0', linewidth=0.5, alpha=0.5)
    ax.axvline(x=12.5, color='#E0E0E0', linewidth=0.5, alpha=0.5)

    for m in range(1, 13):
        if monthly_avgs[m] is None:
            ax.axvspan(m - 0.5, m + 0.5, alpha=0.08, color='#FF9800')

    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(MONTHS, fontsize=12, fontweight='bold')
    ax.set_xlim(0.5, 12.5)

    y_min = min(y_smooth) - 2
    y_max = max(max(y_smooth), max(data_y)) + 4
    ax.set_ylim(y_min, y_max)

    ax.set_ylabel('Average Pieces Sold / Day', fontsize=13, fontweight='bold')
    ax.set_xlabel('Month', fontsize=13, fontweight='bold')

    ax.set_title(
        'Mock up Canada Rye 500G (SKU 500107) — Yearly Demand Trend\n'
        f'Store 70012004 | {len(rows)} data points | Overall avg: {overall_avg}/day | '
        f'Peak: Jan ({interp_avgs[1]:.1f}) | Low: Jun ({interp_avgs[6]:.1f})',
        fontsize=14, fontweight='bold', pad=15
    )

    above_patch = mpatches.Patch(color='#4CAF50', alpha=0.3, label='Above average')
    below_patch = mpatches.Patch(color='#F44336', alpha=0.3, label='Below average')
    handles, labels = ax.get_legend_handles_labels()
    handles.extend([above_patch, below_patch])
    ax.legend(handles=handles, loc='upper right', fontsize=10,
              framealpha=0.9, edgecolor='gray')

    ax.grid(axis='y', alpha=0.3, linestyle='-')
    ax.set_facecolor('#FAFAFA')
    fig.patch.set_facecolor('white')

    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim())
    ax2.set_xticks(range(1, 13))
    mults = [interp_avgs[m] / overall_avg for m in range(1, 13)]
    ax2.set_xticklabels([f'×{m:.2f}' for m in mults], fontsize=9, color='#666')
    ax2.set_xlabel('Seasonal Multiplier', fontsize=10, color='#666')

    plt.tight_layout()

    save_path = 'charts/rye_yearly_trend.png'
    os.makedirs('charts', exist_ok=True)
    plt.savefig(save_path, dpi=150, bbox_inches='tight', facecolor='white')
    print(f"Chart saved to: {save_path}")
    plt.close()


if __name__ == "__main__":
    main()
