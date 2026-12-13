"""
Generate side-by-side comparison charts for SKU 500107 (Mock up Rye 500G):
  1. Old multiplier system (Monthly × DOW × WOM)
  2. New daily cubic spline

Both shown as full-year and monthly breakdown.
"""
import os
import sys
import calendar
from datetime import date, timedelta
from collections import defaultdict

import numpy as np
from scipy.interpolate import CubicSpline

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import Patch

import psycopg2
import psycopg2.extras

# --- SKU 500107 Rye constants from data generator ---
BASE_SALES = 12.51
SKU = '500107'
SKU_NAME = 'Mock up Rye 500G'

MONTHLY_MULTIPLIERS = {
    1: 1.50, 2: 1.15, 3: 0.72, 4: 0.91,
    5: 1.10, 6: 0.79, 7: 0.99, 8: 1.03,
    9: 1.12, 10: 0.94, 11: 1.04, 12: 0.91
}

DOW_MULTIPLIERS = {
    0: 0.98, 1: 1.14, 2: 0.89, 3: 0.92,
    4: 1.06, 5: 0.96, 6: 1.05
}

WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
    2:  {1: 1.30, 2: 1.10, 3: 0.64, 4: 0.55},
    3:  {1: 1.00, 2: 0.74, 3: 0.97, 4: 1.25},
    4:  {1: 1.15, 2: 0.92, 3: 0.80, 4: 0.90},
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
    6:  {1: 0.99, 2: 0.87, 3: 0.97, 4: 1.16},
    7:  {1: 0.94, 2: 1.34, 3: 0.87, 4: 0.91},
    8:  {1: 1.31, 2: 0.73, 3: 0.96, 4: 0.99},
    9:  {1: 0.87, 2: 1.00, 3: 1.13, 4: 1.01},
    10: {1: 0.96, 2: 0.97, 3: 1.00, 4: 1.12},
    11: {1: 0.97, 2: 0.93, 3: 1.31, 4: 1.00},
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
}

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo")
STORE_ID = '70012004'

def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


def build_old_system(year=2026):
    """Reconstruct old multiplier system for every day of the year."""
    start = date(year, 1, 1)
    days_in_year = 366 if calendar.isleap(year) else 365

    dates_arr = []
    combined = []
    monthly_only = []
    dow_only = []
    wom_only = []
    expected_sales = []

    for i in range(days_in_year):
        d = start + timedelta(days=i)
        dates_arr.append(d)
        m = MONTHLY_MULTIPLIERS[d.month]
        dw = DOW_MULTIPLIERS[d.weekday()]
        w = WEEK_OF_MONTH_MULTIPLIERS[d.month][get_week_of_month(d.day)]
        monthly_only.append(m)
        dow_only.append(dw)
        wom_only.append(w)
        combined.append(m * dw * w)
        expected_sales.append(BASE_SALES * m * dw * w)

    return (np.array(dates_arr), np.array(combined), np.array(monthly_only),
            np.array(dow_only), np.array(wom_only), np.array(expected_sales))


def build_spline():
    """Load POS data and fit daily cubic spline for 500107."""
    conn = psycopg2.connect(DB_URL)
    conn.cursor_factory = psycopg2.extras.DictCursor
    cur = conn.cursor()

    # Load POS data
    cur.execute("""
        SELECT sale_date, day_of_week, pieces_sold
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        ORDER BY sale_date
    """, (SKU, STORE_ID))
    rows = cur.fetchall()
    print(f"Loaded {len(rows)} POS records for {SKU}")

    # Load DOW multipliers
    cur.execute("""
        SELECT day_of_week, multiplier
        FROM product_dow_multipliers
        WHERE sku = %s AND store_id = %s
    """, (SKU, STORE_ID))
    dow_rows = cur.fetchall()
    dow_mults = {r['day_of_week']: float(r['multiplier']) for r in dow_rows}
    if not dow_mults:
        dow_mults = {i: 1.0 for i in range(7)}

    conn.close()

    # DOW name to index
    dow_name_to_idx = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}

    # Group by ISO week, DOW-neutralize
    weeks = defaultdict(list)
    week_dates = defaultdict(list)
    raw_sales_by_doy = defaultdict(list)

    for r in rows:
        d = r['sale_date']
        iso_year, iso_week, _ = d.isocalendar()
        dow_name = r['day_of_week']
        dow_idx = dow_name_to_idx.get(dow_name, d.weekday())
        dow_mult = dow_mults.get(dow_idx, 1.0)
        neutralized = r['pieces_sold'] / dow_mult if dow_mult > 0 else r['pieces_sold']
        weeks[(iso_year, iso_week)].append(neutralized)
        week_dates[(iso_year, iso_week)].append(d)
        doy = d.timetuple().tm_yday
        raw_sales_by_doy[doy].append(r['pieces_sold'])

    # Overall average
    all_neutralized = []
    for vals in weeks.values():
        all_neutralized.extend(vals)
    overall_avg = np.mean(all_neutralized) if all_neutralized else 1.0
    print(f"DOW-neutralized overall avg: {overall_avg:.2f}/day")

    # Build anchor points
    doy_mults_map = defaultdict(list)
    for (iso_year, iso_week), vals in sorted(weeks.items()):
        if len(vals) < 2:
            continue
        week_avg = np.mean(vals)
        mult = week_avg / overall_avg
        dates_sorted = sorted(week_dates[(iso_year, iso_week)])
        mid_date = dates_sorted[len(dates_sorted) // 2]
        doy = mid_date.timetuple().tm_yday
        doy_mults_map[doy].append(mult)

    anchors = []
    for doy in sorted(doy_mults_map.keys()):
        avg_mult = np.mean(doy_mults_map[doy])
        anchors.append((doy, avg_mult))
    print(f"Built {len(anchors)} anchor points")

    # Fit cyclic spline
    doys = [a[0] for a in anchors]
    mults = [a[1] for a in anchors]

    extended_doys = [d - 365 for d in doys] + doys + [d + 365 for d in doys]
    extended_mults = mults + mults + mults

    cs = CubicSpline(extended_doys, extended_mults, bc_type='not-a-knot')
    daily_doys = np.arange(1, 367)
    daily_mults = cs(daily_doys)
    daily_mults = np.clip(daily_mults, 0.15, 3.5)

    # Confidence
    anchor_doy_set = set()
    for a in anchors:
        for offset in range(-10, 11):
            d = a[0] + offset
            if d < 1: d += 365
            elif d > 366: d -= 365
            anchor_doy_set.add(d)

    confidences = ['data' if doy in anchor_doy_set else 'extrapolated' for doy in range(1, 367)]

    return daily_mults, anchors, confidences, raw_sales_by_doy, overall_avg


def main():
    year = 2026
    start = date(year, 1, 1)
    days_in_year = 366 if calendar.isleap(year) else 365

    # Build both systems
    dates_arr, old_combined, old_monthly, old_dow, old_wom, old_sales = build_old_system(year)
    spline_mults, anchors, confidences, raw_sales_by_doy, overall_avg = build_spline()

    # Spline expected sales (spline × DOW × base)
    spline_sales = []
    for i in range(days_in_year):
        d = start + timedelta(days=i)
        doy = d.timetuple().tm_yday
        s_mult = spline_mults[doy - 1]
        d_mult = DOW_MULTIPLIERS[d.weekday()]
        spline_sales.append(BASE_SALES * s_mult * d_mult)
    spline_sales = np.array(spline_sales)

    # ============================================================
    # CHART 1: Full-year comparison (4 panels)
    # ============================================================
    fig, axes = plt.subplots(4, 1, figsize=(20, 18), sharex=True)
    fig.suptitle(f'SKU {SKU} — {SKU_NAME}\nOld System (Monthly×DOW×WOM) vs New Daily Cubic Spline',
                 fontsize=16, fontweight='bold', y=0.98)

    # Panel 1: Old system individual multipliers
    ax = axes[0]
    ax.plot(dates_arr, old_monthly, color='#2196F3', linewidth=2, label='Monthly', alpha=0.9)
    ax.plot(dates_arr, old_dow, color='#FF9800', linewidth=1, label='DOW', alpha=0.7)
    ax.plot(dates_arr, old_wom, color='#4CAF50', linewidth=1, label='WOM', alpha=0.7)
    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax.set_ylabel('Multiplier')
    ax.set_title('OLD: Individual Multipliers (Monthly, DOW, WOM)')
    ax.legend(loc='upper right')
    ax.set_ylim(0.3, 1.8)
    ax.grid(True, alpha=0.3)
    for m in range(1, 13):
        ax.axvline(x=date(year, m, 1), color='gray', linestyle=':', alpha=0.3)
        ax.text(date(year, m, 15), 1.72, calendar.month_abbr[m], ha='center', fontsize=9, color='gray')

    # Panel 2: Old staircase (monthly × WOM, no DOW)
    ax = axes[1]
    staircase = old_monthly * old_wom
    ax.fill_between(dates_arr, staircase, alpha=0.2, color='#9C27B0')
    ax.step(dates_arr, staircase, where='mid', color='#9C27B0', linewidth=1.5, alpha=0.8, label='Monthly × WOM (staircase)')
    ax.step(dates_arr, old_monthly, where='mid', color='#2196F3', linewidth=2.5, alpha=0.7, label='Monthly only')
    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax.set_ylabel('Multiplier')
    ax.set_title('OLD: Monthly × WOM Staircase (DOW removed)')
    ax.legend(loc='upper right')
    ax.grid(True, alpha=0.3)
    for m in range(1, 13):
        ax.axvline(x=date(year, m, 1), color='gray', linestyle=':', alpha=0.3)

    # Panel 3: NEW spline vs OLD monthly
    ax = axes[2]
    spline_dates_mults = spline_mults[:days_in_year]
    ax.plot(dates_arr, spline_dates_mults, color='#E91E63', linewidth=2, label='Daily Spline', zorder=5)
    ax.step(dates_arr, old_monthly, where='mid', color='#2196F3', linewidth=2, alpha=0.6, label='Old Monthly (flat)')
    ax.step(dates_arr, staircase, where='mid', color='#9C27B0', linewidth=1, alpha=0.4, label='Old Monthly × WOM')

    # Anchor points
    for doy, mult in anchors:
        try:
            anchor_date = date(year, 1, 1) + timedelta(days=doy - 1)
            ax.scatter([anchor_date], [mult], color='red', s=40, zorder=10, marker='o')
        except:
            pass

    # Shade extrapolated regions
    for i in range(days_in_year):
        if confidences[i] == 'extrapolated':
            ax.axvspan(dates_arr[i], dates_arr[i] + timedelta(days=1),
                       color='yellow', alpha=0.05)

    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax.set_ylabel('Multiplier')
    ax.set_title('NEW Spline vs OLD Monthly — Seasonal Shape Comparison')
    ax.legend(loc='upper right')
    ax.grid(True, alpha=0.3)
    for m in range(1, 13):
        ax.axvline(x=date(year, m, 1), color='gray', linestyle=':', alpha=0.3)

    # Panel 4: Expected daily sales comparison
    ax = axes[3]
    old_rolling = np.convolve(old_sales, np.ones(7)/7, mode='same')
    spline_rolling = np.convolve(spline_sales, np.ones(7)/7, mode='same')
    ax.plot(dates_arr, old_rolling, color='#2196F3', linewidth=2, alpha=0.7, label='Old system (7-day avg)')
    ax.plot(dates_arr, spline_rolling, color='#E91E63', linewidth=2, label='Spline system (7-day avg)')
    ax.axhline(y=BASE_SALES, color='orange', linestyle='--', alpha=0.7, label=f'Base rate ({BASE_SALES}/day)')

    # Scatter actual POS data where we have it
    for doy, sales_list in raw_sales_by_doy.items():
        try:
            d = date(year, 1, 1) + timedelta(days=doy - 1)
            for s in sales_list:
                ax.scatter([d], [s], color='gray', s=8, alpha=0.3, zorder=1)
        except:
            pass

    ax.set_ylabel('Sales (units/day)')
    ax.set_title(f'Expected Daily Sales: Old vs Spline (Base {BASE_SALES})')
    ax.legend(loc='upper right')
    ax.set_xlabel('Date (2026)')
    ax.grid(True, alpha=0.3)
    for m in range(1, 13):
        ax.axvline(x=date(year, m, 1), color='gray', linestyle=':', alpha=0.3)

    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
    ax.xaxis.set_major_locator(mdates.MonthLocator())

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.savefig(f'charts/comparison_{SKU}_yearly.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"Saved: charts/comparison_{SKU}_yearly.png")

    # ============================================================
    # CHART 2: Monthly subplots — OLD vs SPLINE side by side
    # ============================================================
    fig, axes = plt.subplots(3, 4, figsize=(22, 14))
    fig.suptitle(f'SKU {SKU} — {SKU_NAME}\nMonthly Breakdown: Old System vs Daily Spline',
                 fontsize=16, fontweight='bold', y=0.98)

    for m in range(1, 13):
        ax = axes[(m-1)//4][(m-1)%4]
        days_in_month = calendar.monthrange(year, m)[1]
        month_days = list(range(1, days_in_month + 1))

        old_month_sales = []
        spline_month_sales = []
        bar_colors_old = []

        for day in month_days:
            d = date(year, m, day)
            doy = d.timetuple().tm_yday

            # Old system
            m_mult = MONTHLY_MULTIPLIERS[m]
            d_mult = DOW_MULTIPLIERS[d.weekday()]
            w_mult = WEEK_OF_MONTH_MULTIPLIERS[m][get_week_of_month(day)]
            old_month_sales.append(BASE_SALES * m_mult * d_mult * w_mult)

            # Spline system
            s_mult = spline_mults[doy - 1]
            spline_month_sales.append(BASE_SALES * s_mult * d_mult)

            bar_colors_old.append('#FF9800' if d.weekday() >= 5 else '#2196F3')

        old_month_sales = np.array(old_month_sales)
        spline_month_sales = np.array(spline_month_sales)

        # Offset bars side by side
        x = np.array(month_days)
        width = 0.38
        ax.bar(x - width/2, old_month_sales, width, color='#2196F3', alpha=0.6, label='Old' if m == 1 else '')
        ax.bar(x + width/2, spline_month_sales, width, color='#E91E63', alpha=0.6, label='Spline' if m == 1 else '')

        # WOM boundaries
        for wk_boundary in [7.5, 14.5, 21.5]:
            ax.axvline(x=wk_boundary, color='green', linestyle=':', alpha=0.3, linewidth=1)

        # Base line
        ax.axhline(y=BASE_SALES, color='orange', linestyle='--', alpha=0.4, linewidth=1)

        # Monthly flat (old)
        flat = BASE_SALES * MONTHLY_MULTIPLIERS[m]
        ax.axhline(y=flat, color='#2196F3', linestyle='-', alpha=0.3, linewidth=1)

        # Has data?
        doy_start = date(year, m, 1).timetuple().tm_yday
        doy_end = date(year, m, days_in_month).timetuple().tm_yday
        has_data = any(doy_start <= doy <= doy_end for doy in raw_sales_by_doy.keys())
        tag = '[DATA]' if has_data else '[EXTRAP]'

        old_avg = np.mean(old_month_sales)
        sp_avg = np.mean(spline_month_sales)
        diff_pct = ((sp_avg - old_avg) / old_avg) * 100 if old_avg > 0 else 0

        ax.set_title(f'{calendar.month_abbr[m]} {tag}\nOld:{old_avg:.1f} Spl:{sp_avg:.1f} ({diff_pct:+.0f}%)',
                     fontsize=9, fontweight='bold')
        ax.set_xlim(0.5, 31.5)
        max_val = max(max(old_month_sales), max(spline_month_sales))
        ax.set_ylim(0, max_val * 1.25 + 0.5)
        ax.tick_params(labelsize=7)

        if (m-1)//4 == 2:
            ax.set_xlabel('Day', fontsize=8)
        if (m-1)%4 == 0:
            ax.set_ylabel('Sales/day', fontsize=8)

    legend_elements = [
        Patch(facecolor='#2196F3', alpha=0.6, label='Old (Monthly×DOW×WOM)'),
        Patch(facecolor='#E91E63', alpha=0.6, label='New (Spline×DOW)'),
        plt.Line2D([0], [0], color='orange', linestyle='--', label=f'Base ({BASE_SALES})'),
        plt.Line2D([0], [0], color='green', linestyle=':', label='WOM boundary'),
    ]
    fig.legend(handles=legend_elements, loc='lower center', ncol=4, fontsize=10,
               bbox_to_anchor=(0.5, 0.01))

    plt.tight_layout(rect=[0, 0.04, 1, 0.96])
    plt.savefig(f'charts/comparison_{SKU}_monthly.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"Saved: charts/comparison_{SKU}_monthly.png")

    # Print stats
    print(f"\n=== SKU {SKU} Stats ===")
    print(f"Old system combined mult range: {old_combined.min():.3f} - {old_combined.max():.3f}")
    print(f"Spline mult range: {spline_mults.min():.3f} - {spline_mults.max():.3f}")
    print(f"Old expected sales range: {old_sales.min():.1f} - {old_sales.max():.1f}")
    print(f"Spline expected sales range: {spline_sales.min():.1f} - {spline_sales.max():.1f}")
    print(f"Old annual avg: {old_sales.mean():.2f}/day")
    print(f"Spline annual avg: {spline_sales.mean():.2f}/day")
    print(f"Anchor points: {len(anchors)}")
    data_months = sum(1 for m in range(1,13) if any(
        date(year, m, 1).timetuple().tm_yday <= doy <= date(year, m, calendar.monthrange(year,m)[1]).timetuple().tm_yday
        for doy in raw_sales_by_doy.keys()))
    print(f"Months with POS data: {data_months}/12")


if __name__ == '__main__':
    main()
