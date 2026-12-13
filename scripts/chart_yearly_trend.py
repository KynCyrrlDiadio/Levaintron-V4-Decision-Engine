"""
Full-year cycle trend charts for 500112 and 500113.
3-panel layout per product:
  Panel 1: Individual multipliers (Monthly, DOW, WOM)
  Panel 2: Combined multiplier with 7-day rolling average
  Panel 3: Expected daily sales bars with 7-day rolling average + base line
"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
from datetime import date, timedelta
import calendar

YEAR = 2026

PRODUCTS = {
    '500112': {
        'name': 'Mock up Tortilla Original 10IN 10PK',
        'base': 7.55,
        'monthly': {
            1: 1.15, 2: 1.02, 3: 0.99, 4: 1.00,
            5: 0.95, 6: 0.76, 7: 1.17, 8: 1.00,
            9: 0.92, 10: 1.03, 11: 1.06, 12: 1.10
        },
        'dow': {
            0: 0.98, 1: 1.13, 2: 0.85, 3: 0.96,
            4: 1.04, 5: 0.98, 6: 1.05
        },
        'wom': {
            1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
            2:  {1: 1.02, 2: 0.96, 3: 0.97, 4: 1.08},
            3:  {1: 1.24, 2: 0.85, 3: 0.94, 4: 0.97},
            4:  {1: 1.12, 2: 0.93, 3: 0.97, 4: 0.98},
            5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
            6:  {1: 0.65, 2: 1.10, 3: 1.01, 4: 1.25},
            7:  {1: 0.77, 2: 0.98, 3: 1.33, 4: 1.00},
            8:  {1: 1.21, 2: 0.93, 3: 0.78, 4: 1.19},
            9:  {1: 0.80, 2: 1.00, 3: 1.03, 4: 1.15},
            10: {1: 1.15, 2: 1.00, 3: 1.00, 4: 0.74},
            11: {1: 0.90, 2: 1.11, 3: 0.88, 4: 1.00},
            12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
        },
    },
    '500113': {
        'name': 'Mock up English Muffin Extra Crisp 6PK',
        'base': 5.25,
        'monthly': {
            1: 0.70, 2: 0.62, 3: 0.78, 4: 1.00,
            5: 1.28, 6: 0.97, 7: 1.29, 8: 1.35,
            9: 1.17, 10: 0.87, 11: 0.86, 12: 0.60
        },
        'dow': {
            0: 0.96, 1: 1.15, 2: 0.89, 3: 0.97,
            4: 1.00, 5: 0.97, 6: 1.05
        },
        'wom': {
            1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
            2:  {1: 1.10, 2: 0.93, 3: 0.93, 4: 1.03},
            3:  {1: 0.85, 2: 0.65, 3: 1.01, 4: 1.40},
            4:  {1: 0.93, 2: 0.82, 3: 1.00, 4: 1.20},
            5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
            6:  {1: 1.00, 2: 1.18, 3: 0.94, 4: 0.87},
            7:  {1: 0.93, 2: 1.11, 3: 0.97, 4: 1.00},
            8:  {1: 0.93, 2: 0.95, 3: 1.07, 4: 1.13},
            9:  {1: 1.19, 2: 1.00, 3: 1.00, 4: 0.83},
            10: {1: 0.94, 2: 0.96, 3: 1.00, 4: 1.15},
            11: {1: 1.29, 2: 0.83, 3: 0.89, 4: 1.00},
            12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
        },
    },
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


def generate_yearly_chart(sku, product):
    name = product['name']
    base = product['base']
    monthly = product['monthly']
    dow = product['dow']
    wom = product['wom']

    start = date(YEAR, 1, 1)
    days_in_year = 366 if calendar.isleap(YEAR) else 365

    dates = []
    monthly_only = []
    dow_only = []
    wom_only = []
    combined_mult = []
    expected_sales = []
    bar_colors = []

    for i in range(days_in_year):
        d = start + timedelta(days=i)
        dates.append(d)

        m_mult = monthly[d.month]
        d_mult = dow[d.weekday()]
        w_mult = wom[d.month][get_week_of_month(d.day)]

        monthly_only.append(m_mult)
        dow_only.append(d_mult)
        wom_only.append(w_mult)
        combined_mult.append(m_mult * d_mult * w_mult)
        expected_sales.append(base * m_mult * d_mult * w_mult)

        if d.weekday() >= 5:
            bar_colors.append('#FF9800')
        else:
            bar_colors.append('#2196F3')

    dates = np.array(dates)
    monthly_only = np.array(monthly_only)
    dow_only = np.array(dow_only)
    wom_only = np.array(wom_only)
    combined_mult = np.array(combined_mult)
    expected_sales = np.array(expected_sales)

    fig, axes = plt.subplots(3, 1, figsize=(20, 14), sharex=True)
    fig.suptitle(f'SKU {sku} — {name}\nFull Year Seasonal Trend: Monthly × DOW × WOM',
                 fontsize=16, fontweight='bold', y=0.98)

    # ── Panel 1: Individual multipliers ──
    ax1 = axes[0]
    ax1.plot(dates, monthly_only, color='#2196F3', linewidth=2.5, label='Monthly', alpha=0.9)
    ax1.plot(dates, dow_only, color='#FF9800', linewidth=1, label='DOW', alpha=0.6)
    ax1.plot(dates, wom_only, color='#4CAF50', linewidth=1.2, label='WOM', alpha=0.7)
    ax1.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax1.set_ylabel('Multiplier Value')
    ax1.set_title('Individual Multipliers (Monthly, DOW, WOM)')
    ax1.legend(loc='upper right')
    ax1.set_ylim(0.3, 1.8)
    ax1.grid(True, alpha=0.3)

    for m in range(1, 13):
        month_start = date(YEAR, m, 1)
        ax1.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)
        mid = date(YEAR, m, 15)
        ax1.text(mid, 1.72, calendar.month_abbr[m], ha='center', fontsize=9, color='gray')

    # ── Panel 2: Combined multiplier ──
    ax2 = axes[1]
    ax2.fill_between(dates, combined_mult, alpha=0.3, color='#9C27B0')
    ax2.plot(dates, combined_mult, color='#9C27B0', linewidth=0.8, alpha=0.8)
    rolling_7d = np.convolve(combined_mult, np.ones(7)/7, mode='same')
    ax2.plot(dates, rolling_7d, color='#E91E63', linewidth=2.5, label='7-day avg (trend)', zorder=5)
    ax2.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
    ax2.set_ylabel('Combined Multiplier')
    ax2.set_title('Combined Multiplier (Monthly × DOW × WOM) with 7-day Rolling Average')
    ax2.legend(loc='upper right')
    ax2.grid(True, alpha=0.3)

    for m in range(1, 13):
        month_start = date(YEAR, m, 1)
        ax2.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)

    # ── Panel 3: Expected daily sales ──
    ax3 = axes[2]
    ax3.bar(dates, expected_sales, width=1.0, color=bar_colors, alpha=0.6)
    rolling_sales = np.convolve(expected_sales, np.ones(7)/7, mode='same')
    ax3.plot(dates, rolling_sales, color='#D32F2F', linewidth=2.5, label='7-day avg', zorder=5)
    ax3.axhline(y=base, color='orange', linestyle='--', alpha=0.7,
                label=f'Base rate ({base}/day)')
    ax3.set_ylabel('Expected Sales (units/day)')
    ax3.set_title(f'Expected Daily Sales (Base {base} × Monthly × DOW × WOM)')
    ax3.legend(loc='upper right')
    ax3.set_xlabel('Date (2026)')
    ax3.grid(True, alpha=0.3)

    for m in range(1, 13):
        month_start = date(YEAR, m, 1)
        ax3.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)

    ax3.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
    ax3.xaxis.set_major_locator(mdates.MonthLocator())

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out_path = f'charts/yearly_trend_{sku}.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close()

    print(f"Saved: {out_path}")
    print(f"  Combined mult range: {combined_mult.min():.3f} - {combined_mult.max():.3f}")
    print(f"  Expected sales range: {expected_sales.min():.1f} - {expected_sales.max():.1f} units/day")
    print(f"  Annual mean: {expected_sales.mean():.2f} units/day")
    print(f"  Highest: {calendar.month_abbr[max(monthly, key=monthly.get)]} ({max(monthly.values()):.2f})")
    print(f"  Lowest:  {calendar.month_abbr[min(monthly, key=monthly.get)]} ({min(monthly.values()):.2f})")


for sku, product in PRODUCTS.items():
    generate_yearly_chart(sku, product)
    print()
