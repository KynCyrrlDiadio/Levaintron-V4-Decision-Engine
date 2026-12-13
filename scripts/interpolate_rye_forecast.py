#!/usr/bin/env python3
"""
Rye Bread Seasonal Forecast Interpolation & Projection

Takes sparse daily_sales_log data for SKU 500107, interpolates missing days
and months, builds a smooth yearly demand curve, and writes the result to
the daily_forecast table for use by the MLP simulator and live pipeline.

Steps:
  1. Load raw sales data from daily_sales_log
  2. Compute monthly averages (with data) and DOW averages
  3. Interpolate missing months using cubic spline on monthly averages
  4. Generate daily expected sales for every day of the year
  5. Write to daily_forecast table
  6. Plot the full interpolated trend vs raw data

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python scripts/interpolate_rye_forecast.py
    python scripts/interpolate_rye_forecast.py --write   # actually write to DB
"""

import argparse
import calendar
import os
import sys
from datetime import date, timedelta
from collections import defaultdict

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
from scipy.interpolate import CubicSpline
import psycopg2

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")

SKU = '500107'
PRODUCT_NAME = 'MOCK UP BREAD CANADA RYE 500G'
STORE_ID = '70012004'

MONTHS_FULL = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
               'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
DOW_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def load_sales_data():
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
        SELECT ROUND(AVG(pieces_sold)::numeric, 2)
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
    """, (SKU, STORE_ID))
    overall_avg = float(cur.fetchone()[0])

    cur.close()
    conn.close()

    print(f"  Loaded {len(rows)} daily records, overall avg: {overall_avg}/day")
    return rows, overall_avg


def compute_monthly_averages(rows, overall_avg):
    monthly = defaultdict(list)
    for r in rows:
        monthly[r[3]].append(r[2])

    monthly_avgs = {}
    for m in range(1, 13):
        if m in monthly and len(monthly[m]) >= 3:
            monthly_avgs[m] = np.mean(monthly[m])
        else:
            monthly_avgs[m] = None

    print("\n  Raw monthly averages:")
    for m in range(1, 13):
        if monthly_avgs[m] is not None:
            n = len(monthly[m])
            print(f"    {MONTHS_FULL[m-1]:>3}: {monthly_avgs[m]:>5.1f}/day ({n} days)")
        else:
            print(f"    {MONTHS_FULL[m-1]:>3}: NO DATA")

    return monthly_avgs


def compute_dow_averages(rows, overall_avg):
    dow_data = defaultdict(list)
    dow_map = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}

    for r in rows:
        dow_idx = dow_map.get(r[1], 0)
        dow_data[dow_idx].append(r[2])

    dow_avgs = {}
    for d in range(7):
        if d in dow_data and len(dow_data[d]) > 0:
            dow_avgs[d] = np.mean(dow_data[d])
        else:
            dow_avgs[d] = overall_avg

    print("\n  Day-of-week averages:")
    for d in range(7):
        n = len(dow_data.get(d, []))
        print(f"    {DOW_NAMES[d]:>3}: {dow_avgs[d]:>5.1f}/day ({n} days)")

    return dow_avgs


def interpolate_monthly(monthly_avgs, overall_avg):
    """Use cubic spline to fill missing months from surrounding data.
    
    Wraps data cyclically (Dec→Jan) so the spline sees a smooth yearly loop.
    Uses 'not-a-knot' boundary with wrap-around ghost points instead of
    'periodic' (which requires identical first/last y values).
    """

    known_months = []
    known_values = []
    for m in range(1, 13):
        if monthly_avgs[m] is not None:
            known_months.append(m)
            known_values.append(monthly_avgs[m])

    if len(known_months) < 3:
        print("  WARNING: Not enough months with data for spline interpolation")
        return {m: overall_avg for m in range(1, 13)}

    extended_months = []
    extended_values = []
    for m, v in zip(known_months, known_values):
        extended_months.append(m - 12)
        extended_values.append(v)
    for m, v in zip(known_months, known_values):
        extended_months.append(m)
        extended_values.append(v)
    for m, v in zip(known_months, known_values):
        extended_months.append(m + 12)
        extended_values.append(v)

    cs = CubicSpline(extended_months, extended_values, bc_type='not-a-knot')

    interpolated = {}
    for m in range(1, 13):
        if monthly_avgs[m] is not None:
            interpolated[m] = monthly_avgs[m]
        else:
            interpolated[m] = max(1.0, float(cs(m)))

    print("\n  Interpolated monthly averages:")
    for m in range(1, 13):
        source = "DATA" if monthly_avgs[m] is not None else "INTERPOLATED"
        mult = interpolated[m] / overall_avg
        print(f"    {MONTHS_FULL[m-1]:>3}: {interpolated[m]:>5.1f}/day | mult={mult:.3f} | {source}")

    return interpolated


def generate_daily_forecast(interpolated_monthly, dow_avgs, overall_avg):
    """Generate expected sales for every day from Jan 1 2025 to Dec 31 2027."""

    dow_mults = {}
    dow_overall = np.mean(list(dow_avgs.values()))
    for d in range(7):
        dow_mults[d] = dow_avgs[d] / dow_overall if dow_overall > 0 else 1.0

    monthly_mults = {}
    for m in range(1, 13):
        monthly_mults[m] = interpolated_monthly[m] / overall_avg if overall_avg > 0 else 1.0

    forecast = []
    start = date(2025, 1, 1)
    end = date(2027, 12, 31)

    d = start
    while d <= end:
        month = d.month
        dow = d.weekday()
        dow_name = DOW_NAMES[dow]

        m_mult = monthly_mults[month]
        d_mult = dow_mults[dow]

        expected = overall_avg * m_mult * d_mult
        expected = round(max(1.0, expected), 1)

        forecast.append({
            'date': d,
            'dow': dow_name,
            'month': month,
            'expected_sales': expected,
            'monthly_mult': round(m_mult, 4),
            'dow_mult': round(d_mult, 4),
        })
        d += timedelta(days=1)

    print(f"\n  Generated {len(forecast)} daily forecast entries ({start} to {end})")
    return forecast, monthly_mults, dow_mults


def write_to_database(forecast, dry_run=True):
    if dry_run:
        print("\n  DRY RUN — not writing to database. Use --write to commit.")
        print(f"  Would write {len(forecast)} rows to daily_forecast for SKU {SKU}")
        return

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_forecast (
            id SERIAL PRIMARY KEY,
            store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
            sku VARCHAR(30) NOT NULL,
            forecast_date DATE NOT NULL,
            day_of_week VARCHAR(10) NOT NULL,
            month INTEGER NOT NULL,
            expected_sales NUMERIC(6,2) NOT NULL,
            monthly_multiplier NUMERIC(6,4),
            dow_multiplier NUMERIC(6,4),
            confidence VARCHAR(20) DEFAULT 'interpolated',
            created_at TIMESTAMP DEFAULT NOW(),
            UNIQUE(store_id, sku, forecast_date)
        )
    """)
    conn.commit()

    deleted = 0
    cur.execute("DELETE FROM daily_forecast WHERE sku = %s AND store_id = %s", (SKU, STORE_ID))
    deleted = cur.rowcount
    conn.commit()
    print(f"\n  Cleared {deleted} existing forecast rows for SKU {SKU}")

    count = 0
    for f in forecast:
        cur.execute("""
            INSERT INTO daily_forecast (store_id, sku, forecast_date, day_of_week, month,
                                        expected_sales, monthly_multiplier, dow_multiplier, confidence)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (store_id, sku, forecast_date)
            DO UPDATE SET expected_sales = EXCLUDED.expected_sales,
                          monthly_multiplier = EXCLUDED.monthly_multiplier,
                          dow_multiplier = EXCLUDED.dow_multiplier,
                          confidence = EXCLUDED.confidence
        """, (STORE_ID, SKU, f['date'], f['dow'], int(f['month']),
              float(f['expected_sales']), float(f['monthly_mult']), float(f['dow_mult']), 'interpolated'))
        count += 1

    conn.commit()
    cur.close()
    conn.close()
    print(f"  Wrote {count} forecast entries to daily_forecast table")


def plot_full_trend(rows, forecast, interpolated_monthly, monthly_mults, dow_mults, overall_avg):
    """Plot the raw data + interpolated full-year trend."""

    fig, axes = plt.subplots(3, 1, figsize=(18, 16))
    fig.suptitle(f'NB 500 Rye (SKU {SKU}) — Interpolated Seasonal Forecast\n'
                 f'Store {STORE_ID} | {len(rows)} raw data points → {len(forecast)} forecast days',
                 fontsize=14, fontweight='bold')

    raw_dates = [r[0] for r in rows]
    raw_sales = [r[2] for r in rows]

    fc_dates = [f['date'] for f in forecast]
    fc_sales = [f['expected_sales'] for f in forecast]

    ax = axes[0]
    ax.plot(fc_dates, fc_sales, color='#2196F3', linewidth=1, alpha=0.4, label='Daily forecast (with DOW variation)')

    window = 14
    fc_smooth = []
    for i in range(len(fc_sales)):
        start = max(0, i - window + 1)
        fc_smooth.append(np.mean(fc_sales[start:i+1]))
    ax.plot(fc_dates, fc_smooth, color='blue', linewidth=2, alpha=0.8, label=f'{window}-day smoothed forecast')

    ax.scatter(raw_dates, raw_sales, s=12, color='red', alpha=0.7, zorder=4, label=f'Actual sales ({len(rows)} points)')

    if len(raw_dates) > 14:
        raw_smooth = []
        for i in range(len(raw_sales)):
            start = max(0, i - 6)
            raw_smooth.append(np.mean(raw_sales[start:i+1]))
        ax.plot(raw_dates, raw_smooth, color='red', linewidth=2, alpha=0.6, label='7-day actual moving avg')

    ax.axhline(y=overall_avg, color='green', linestyle='--', alpha=0.4, label=f'Overall avg ({overall_avg})')
    ax.set_ylabel('Pieces/Day')
    ax.set_title('Full Year Demand Projection: Forecast (blue) vs Actual Data (red)')
    ax.legend(loc='upper right', fontsize=9)
    ax.grid(axis='y', alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')

    ax = axes[1]
    x = np.arange(12)

    interp_vals = [interpolated_monthly[m] for m in range(1, 13)]
    raw_monthly = defaultdict(list)
    for r in rows:
        raw_monthly[r[3]].append(r[2])

    raw_vals = []
    raw_colors = []
    for m in range(1, 13):
        if m in raw_monthly and len(raw_monthly[m]) >= 3:
            raw_vals.append(np.mean(raw_monthly[m]))
            raw_colors.append('#4CAF50')
        else:
            raw_vals.append(0)
            raw_colors.append('#CCCCCC')

    width = 0.35
    bars1 = ax.bar(x - width/2, raw_vals, width, color=raw_colors, alpha=0.7,
                   edgecolor='black', linewidth=0.5, label='Actual monthly avg')
    bars2 = ax.bar(x + width/2, interp_vals, width, color='#2196F3', alpha=0.7,
                   edgecolor='black', linewidth=0.5, label='Interpolated/projected')

    for i, (rv, iv) in enumerate(zip(raw_vals, interp_vals)):
        if rv > 0:
            ax.text(i - width/2, rv + 0.3, f'{rv:.1f}', ha='center', fontsize=7, fontweight='bold')
        else:
            ax.text(i - width/2, 0.5, 'N/A', ha='center', fontsize=7, color='red')
        ax.text(i + width/2, iv + 0.3, f'{iv:.1f}', ha='center', fontsize=7, color='blue', fontweight='bold')

    ax.axhline(y=overall_avg, color='green', linestyle='--', alpha=0.4, label=f'Overall avg ({overall_avg})')
    ax.set_xticks(x)
    ax.set_xticklabels(MONTHS_FULL)
    ax.set_ylabel('Avg Pieces/Day')
    ax.set_title('Monthly Averages: Actual Data vs Interpolated (cubic spline)')
    ax.legend(loc='upper right')
    ax.grid(axis='y', alpha=0.3)

    ax = axes[2]
    mults_interp = [interpolated_monthly[m] / overall_avg for m in range(1, 13)]

    fine_months = np.linspace(1, 12, 100)
    known_months = [m for m in range(1, 13) if m in raw_monthly and len(raw_monthly[m]) >= 3]
    known_vals = [interpolated_monthly[m] / overall_avg for m in known_months]

    ax.plot(x + 1, mults_interp, 'b-o', linewidth=2.5, markersize=8, label='Interpolated multiplier', zorder=3)

    raw_mult_x = []
    raw_mult_y = []
    for m in range(1, 13):
        if m in raw_monthly and len(raw_monthly[m]) >= 3:
            raw_mult_x.append(m)
            raw_mult_y.append(np.mean(raw_monthly[m]) / overall_avg)

    ax.scatter(raw_mult_x, raw_mult_y, color='red', s=100, zorder=4, marker='D', label='Actual data multiplier')

    for mx, my in zip(raw_mult_x, raw_mult_y):
        ax.annotate(f'{my:.2f}', (mx, my), textcoords="offset points",
                   xytext=(8, 8), fontsize=8, color='red', fontweight='bold')

    for m, mv in zip(range(1, 13), mults_interp):
        is_estimated = m not in [mx for mx in raw_mult_x]
        color = 'blue' if not is_estimated else '#FF9800'
        weight = 'bold' if not is_estimated else 'normal'
        fstyle = 'normal' if not is_estimated else 'italic'
        ax.annotate(f'{mv:.2f}', (m, mv), textcoords="offset points",
                   xytext=(-8, -18), fontsize=8, color=color, fontstyle=fstyle, fontweight=weight)
        if is_estimated:
            ax.axvspan(m - 0.4, m + 0.4, alpha=0.1, color='orange')

    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5, label='Baseline (1.0)')
    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(MONTHS_FULL)
    ax.set_ylabel('Multiplier')
    ax.set_title('Seasonal Multiplier Curve (orange shading = interpolated months)')
    ax.legend(loc='upper right')
    ax.grid(axis='y', alpha=0.3)

    plt.tight_layout(rect=[0, 0, 1, 0.96])

    save_path = 'charts/rye_interpolated_forecast.png'
    os.makedirs('charts', exist_ok=True)
    plt.savefig(save_path, dpi=150, bbox_inches='tight', facecolor='white')
    print(f"\n  Chart saved to: {save_path}")
    plt.close()


def main():
    parser = argparse.ArgumentParser(description='Interpolate rye bread seasonal forecast')
    parser.add_argument('--write', action='store_true', default=False,
                        help='Actually write forecast to database (default: dry run)')
    args = parser.parse_args()

    print("=" * 60)
    print("  RYE BREAD SEASONAL FORECAST INTERPOLATION")
    print(f"  SKU: {SKU} — {PRODUCT_NAME}")
    print("=" * 60)

    rows, overall_avg = load_sales_data()
    monthly_avgs = compute_monthly_averages(rows, overall_avg)
    dow_avgs = compute_dow_averages(rows, overall_avg)

    interpolated_monthly = interpolate_monthly(monthly_avgs, overall_avg)
    forecast, monthly_mults, dow_mults = generate_daily_forecast(interpolated_monthly, dow_avgs, overall_avg)

    write_to_database(forecast, dry_run=not args.write)

    plot_full_trend(rows, forecast, interpolated_monthly, monthly_mults, dow_mults, overall_avg)

    print("\n  FINAL MULTIPLIERS FOR data_generator_rye.py:")
    print("  MONTHLY_MULTIPLIERS_RYE = {")
    for m in range(1, 13):
        mult = interpolated_monthly[m] / overall_avg
        comma = "," if m < 12 else ""
        source = "data" if monthly_avgs[m] is not None else "interpolated"
        print(f"      {m}: {mult:.2f}{comma}  # {MONTHS_FULL[m-1]} ({source})")
    print("  }")

    print("\n  DOW_MULTIPLIERS_RYE = {")
    for d in range(7):
        comma = "," if d < 6 else ""
        print(f"      {d}: {dow_mults[d]:.2f}{comma}  # {DOW_NAMES[d]}")
    print("  }")

    print("\n  Done.")


if __name__ == "__main__":
    main()
