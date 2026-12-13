#!/usr/bin/env python3
"""
Seasonal Sales Chart Generator
Generates trend analysis charts from daily_sales_log data in PostgreSQL.

Usage:
    python -m ai_orchestrator.generate_seasonal_chart --sku 500101
    python -m ai_orchestrator.generate_seasonal_chart --sku 500101 --output ~/charts/
    python -m ai_orchestrator.generate_seasonal_chart --sku 500101 --show
"""

import argparse
import calendar
import os
import sys
from pathlib import Path

import psycopg2
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron")

MONTH_NAMES = ['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']


def fetch_data(sku):
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        SELECT sale_date, pieces_sold, day_of_week 
        FROM daily_sales_log 
        WHERE sku = %s 
        ORDER BY sale_date
    """, (sku,))
    daily = cur.fetchall()

    if not daily:
        print(f"  No data found for SKU {sku}")
        cur.close()
        conn.close()
        return None

    cur.execute("""
        SELECT month, year, ROUND(AVG(pieces_sold)::numeric, 1), SUM(pieces_sold), COUNT(*)
        FROM daily_sales_log WHERE sku = %s
        GROUP BY year, month ORDER BY year, month
    """, (sku,))
    monthly = cur.fetchall()

    cur.execute("""
        SELECT day_of_week, ROUND(AVG(pieces_sold)::numeric, 1), COUNT(*), MIN(pieces_sold), MAX(pieces_sold)
        FROM daily_sales_log WHERE sku = %s
        GROUP BY day_of_week
        ORDER BY CASE day_of_week 
            WHEN 'Mon' THEN 1 WHEN 'Tue' THEN 2 WHEN 'Wed' THEN 3 
            WHEN 'Thu' THEN 4 WHEN 'Fri' THEN 5 WHEN 'Sat' THEN 6 WHEN 'Sun' THEN 7 
        END
    """, (sku,))
    dow = cur.fetchall()

    cur.execute("""
        SELECT DISTINCT product_name FROM daily_sales_log WHERE sku = %s LIMIT 1
    """, (sku,))
    name_row = cur.fetchone()
    product_name = name_row[0] if name_row else sku

    cur.close()
    conn.close()

    return {
        'daily': daily,
        'monthly': monthly,
        'dow': dow,
        'product_name': product_name
    }


def generate_chart(sku, data, output_dir, show=False):
    daily = data['daily']
    monthly = data['monthly']
    dow = data['dow']
    product_name = data['product_name']

    dates = [r[0] for r in daily]
    sales = [r[1] for r in daily]

    x_numeric = np.array([(d - dates[0]).days for d in dates], dtype=float)
    y = np.array(sales, dtype=float)
    overall_avg = np.mean(y)

    z = np.polyfit(x_numeric, y, 1)
    trend_line = np.poly1d(z)

    window = 7
    rolling_avg = []
    for i in range(len(sales)):
        start = max(0, i - window + 1)
        avg = sum(sales[start:i+1]) / len(sales[start:i+1])
        rolling_avg.append(avg)

    fig, axes = plt.subplots(3, 1, figsize=(16, 18))
    fig.suptitle(
        f'{product_name} (SKU {sku}) - Seasonal Sales Analysis\n'
        f'Store #4031  |  {dates[0].strftime("%b %Y")} - {dates[-1].strftime("%b %Y")}  |  {len(dates)} data points',
        fontsize=14, fontweight='bold', y=0.98
    )

    ax1 = axes[0]
    ax1.bar(dates, sales, color='#4A90D9', alpha=0.7, width=1.0, label='Daily Sales')
    ax1.plot(dates, trend_line(x_numeric), 'r--', linewidth=2,
             label=f'Linear Trend ({z[0]:+.3f}/day)')
    ax1.plot(dates, rolling_avg, color='#FF6B35', linewidth=2.5, label='7-Day Rolling Avg')
    ax1.axhline(y=overall_avg, color='green', linestyle=':', alpha=0.7, linewidth=1.5,
                label=f'Overall Mean: {overall_avg:.1f}')
    ax1.set_ylabel('Pieces Sold', fontsize=12)
    ax1.set_title('Daily Sales with Trend Line & Rolling Average', fontsize=12)
    ax1.legend(loc='upper right', fontsize=10)
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax1.xaxis.set_major_locator(mdates.MonthLocator())
    ax1.set_ylim(0, max(sales) + 2)
    ax1.grid(axis='y', alpha=0.3)

    for d, s in zip(dates, sales):
        if s >= 12:
            ax1.annotate(f'{s}', xy=(d, s), xytext=(0, 8), textcoords='offset points',
                         ha='center', fontsize=8, fontweight='bold', color='red')

    month_labels = [f"{MONTH_NAMES[r[0]]}\n{r[1]}" for r in monthly]
    month_avgs = [float(r[2]) for r in monthly]
    month_totals = [int(r[3]) for r in monthly]
    month_counts = [int(r[4]) for r in monthly]

    ax2 = axes[1]
    colors = ['#E8453C' if a >= 7.0 else '#FF6B35' if a >= 5.5 else '#4A90D9' if a >= 4.5 else '#7BC8A4'
              for a in month_avgs]
    bars = ax2.bar(month_labels, month_avgs, color=colors, edgecolor='white', linewidth=1.5)
    for bar, avg, total, count in zip(bars, month_avgs, month_totals, month_counts):
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.15,
                 f'{avg}', ha='center', va='bottom', fontweight='bold', fontsize=11)
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height()/2,
                 f'{total} pcs\n({count}d)', ha='center', va='center', fontsize=9,
                 color='white', fontweight='bold')
    ax2.set_ylabel('Avg Pieces/Day', fontsize=12)
    ax2.set_title('Monthly Average Sales  (red=peak  orange=above avg  blue=normal  green=below avg)', fontsize=11)
    ax2.set_ylim(0, max(month_avgs) + 2)
    ax2.axhline(y=overall_avg, color='red', linestyle='--', alpha=0.5, linewidth=1.5,
                label=f'Overall Avg: {overall_avg:.1f}')
    ax2.legend(fontsize=10)
    ax2.grid(axis='y', alpha=0.3)

    dow_names = [r[0] for r in dow]
    dow_avgs = [float(r[1]) for r in dow]
    dow_counts = [int(r[2]) for r in dow]
    dow_mins = [int(r[3]) for r in dow]
    dow_maxs = [int(r[4]) for r in dow]

    ax3 = axes[2]
    dow_colors = ['#E8453C' if a == max(dow_avgs) else '#7BC8A4' if a == min(dow_avgs) else '#4A90D9'
                  for a in dow_avgs]
    bars3 = ax3.bar(dow_names, dow_avgs, color=dow_colors, edgecolor='white', linewidth=1.5)
    for bar, avg, count, mn, mx in zip(bars3, dow_avgs, dow_counts, dow_mins, dow_maxs):
        ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.15,
                 f'{avg}', ha='center', va='bottom', fontweight='bold', fontsize=13)
        ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height()/2,
                 f'n={count}\n{mn}-{mx}', ha='center', va='center', fontsize=9,
                 color='white', fontweight='bold')
    ax3.set_ylabel('Avg Pieces/Day', fontsize=12)
    ax3.set_title('Day-of-Week Sales Pattern  (red=peak day  green=lowest day)', fontsize=11)
    ax3.set_ylim(0, max(dow_avgs) + 2)
    ax3.axhline(y=overall_avg, color='red', linestyle='--', alpha=0.5, linewidth=1.5,
                label=f'Overall Avg: {overall_avg:.1f}')
    ax3.legend(fontsize=10)
    ax3.grid(axis='y', alpha=0.3)

    plt.tight_layout(rect=[0, 0, 1, 0.96])

    output_path = Path(output_dir) / f'seasonal_trend_{sku}.png'
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(str(output_path), dpi=150, bbox_inches='tight', facecolor='white')
    print(f"\n  Chart saved to: {output_path}")

    if show:
        plt.show()
    else:
        plt.close()

    return output_path


def print_stats(sku, data):
    daily = data['daily']
    monthly = data['monthly']
    dow = data['dow']
    product_name = data['product_name']

    dates = [r[0] for r in daily]
    sales = [r[1] for r in daily]
    y = np.array(sales, dtype=float)
    x_numeric = np.array([(d - dates[0]).days for d in dates], dtype=float)
    z = np.polyfit(x_numeric, y, 1)

    month_labels = [f"{MONTH_NAMES[r[0]]} {r[1]}" for r in monthly]
    month_avgs = [float(r[2]) for r in monthly]
    dow_names = [r[0] for r in dow]
    dow_avgs = [float(r[1]) for r in dow]

    print(f"\n{'=' * 55}")
    print(f"  {product_name} (SKU {sku})")
    print(f"{'=' * 55}")
    print(f"  Data points:      {len(dates)}")
    print(f"  Date range:       {dates[0]} to {dates[-1]}")
    print(f"  Overall avg:      {np.mean(y):.1f} pieces/day")
    print(f"  Trend:            {z[0]:+.4f}/day ({'declining' if z[0] < 0 else 'increasing'})")
    print(f"  Peak month:       {month_labels[month_avgs.index(max(month_avgs))]} ({max(month_avgs)} avg)")
    print(f"  Low month:        {month_labels[month_avgs.index(min(month_avgs))]} ({min(month_avgs)} avg)")
    print(f"  Peak day:         {dow_names[dow_avgs.index(max(dow_avgs))]} ({max(dow_avgs)} avg)")
    print(f"  Low day:          {dow_names[dow_avgs.index(min(dow_avgs))]} ({min(dow_avgs)} avg)")
    print(f"  Min daily sales:  {min(sales)}")
    print(f"  Max daily sales:  {max(sales)}")


def main():
    parser = argparse.ArgumentParser(description='Generate seasonal sales trend charts')
    parser.add_argument('--sku', required=True, help='Product SKU (e.g., 500101)')
    parser.add_argument('--output', default='./charts', help='Output directory for chart PNG (default: ./charts)')
    parser.add_argument('--show', action='store_true', help='Display chart in window (requires display)')
    args = parser.parse_args()

    if not args.show:
        matplotlib.use('Agg')

    print("=" * 55)
    print("  SEASONAL SALES CHART GENERATOR")
    print("=" * 55)

    data = fetch_data(args.sku)
    if not data:
        sys.exit(1)

    print_stats(args.sku, data)
    generate_chart(args.sku, data, args.output, show=args.show)
    print("\n  Done.")


if __name__ == "__main__":
    main()
