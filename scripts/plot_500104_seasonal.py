#!/usr/bin/env python3
"""
500104 HD Original — Seasonal Trend Visualization
Plots actual sales data, interpolates missing gaps (April),
and projects a full yearly trend line.
"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
from datetime import datetime, timedelta
from scipy.interpolate import CubicSpline

# ── Actual monthly averages from daily_sales_log ──────────────────────
# Month: (avg_day, days_sampled)
actual_data = {
    1:  (1.7,  9),
    2:  (1.8, 21),
    3:  (1.4, 15),
    # 4: MISSING — will interpolate
    5:  (5.0,  7),
    6:  (9.1, 25),
    7:  (7.3, 28),
    8:  (5.2, 24),
    9:  (5.0, 15),
    10: (3.6, 16),
    11: (2.4, 10),
    12: (1.9,  7),
}

# ── Daily raw data for scatter plot ───────────────────────────────────
raw_daily = [
    # (date_str, pieces_sold)
    ("2025-05-22",4),("2025-05-23",5),("2025-05-24",5),("2025-05-25",5),
    ("2025-05-26",5),("2025-05-27",7),("2025-05-28",4),
    ("2025-06-03",8),("2025-06-04",5),("2025-06-05",8),("2025-06-06",8),
    ("2025-06-07",9),("2025-06-08",13),("2025-06-09",12),("2025-06-10",16),
    ("2025-06-11",10),("2025-06-12",10),("2025-06-13",16),("2025-06-14",8),
    ("2025-06-15",8),("2025-06-16",4),("2025-06-17",4),("2025-06-18",8),
    ("2025-06-19",16),("2025-06-20",16),("2025-06-24",4),("2025-06-25",3),
    ("2025-06-26",8),("2025-06-27",8),("2025-06-28",8),("2025-06-29",9),
    ("2025-06-30",8),
    ("2025-07-01",17),("2025-07-02",12),("2025-07-03",3),("2025-07-04",4),
    ("2025-07-05",3),("2025-07-06",4),("2025-07-07",6),("2025-07-08",8),
    ("2025-07-09",6),("2025-07-10",6),("2025-07-11",7),("2025-07-12",7),
    ("2025-07-13",6),("2025-07-17",3),("2025-07-18",4),("2025-07-19",3),
    ("2025-07-20",3),("2025-07-21",4),("2025-07-22",4),("2025-07-23",3),
    ("2025-07-24",8),("2025-07-25",14),("2025-07-26",12),("2025-07-27",13),
    ("2025-07-28",13),("2025-07-29",17),("2025-07-30",13),("2025-07-31",2),
    ("2025-08-01",2),("2025-08-02",3),("2025-08-03",2),("2025-08-04",2),
    ("2025-08-05",6),("2025-08-06",4),("2025-08-07",4),("2025-08-08",6),
    ("2025-08-09",4),("2025-08-10",5),("2025-08-11",8),("2025-08-12",8),
    ("2025-08-13",7),("2025-08-14",4),("2025-08-15",5),("2025-08-16",4),
    ("2025-08-17",4),("2025-08-18",5),("2025-08-19",6),("2025-08-20",5),
    ("2025-08-21",7),("2025-08-22",9),("2025-08-23",7),("2025-08-24",7),
    ("2025-09-01",5),("2025-09-02",6),("2025-09-03",5),("2025-09-04",5),
    ("2025-09-05",5),("2025-09-06",6),("2025-09-07",6),("2025-09-16",7),
    ("2025-09-17",7),("2025-09-18",3),("2025-09-19",4),("2025-09-20",4),
    ("2025-09-21",4),("2025-09-22",3),("2025-09-30",5),
    ("2025-10-01",5),("2025-10-02",5),("2025-10-03",6),("2025-10-04",5),
    ("2025-10-05",4),("2025-10-06",3),("2025-10-07",3),("2025-10-08",2),
    ("2025-10-09",3),("2025-10-10",4),("2025-10-11",3),("2025-10-12",3),
    ("2025-10-28",3),("2025-10-29",2),("2025-10-30",3),("2025-10-31",3),
    ("2025-11-01",3),("2025-11-02",2),("2025-11-03",3),("2025-11-06",2),
    ("2025-11-07",3),("2025-11-08",2),("2025-11-09",2),("2025-11-10",3),
    ("2025-11-11",2),("2025-11-12",2),
    ("2025-12-03",2),("2025-12-04",1),("2025-12-05",2),("2025-12-06",2),
    ("2025-12-07",2),("2025-12-08",2),("2025-12-09",2),
    ("2026-01-23",2),("2026-01-24",1),("2026-01-25",3),("2026-01-26",1),
    ("2026-01-27",2),("2026-01-28",2),("2026-01-29",1),("2026-01-30",1),
    ("2026-01-31",2),
    ("2026-02-01",2),("2026-02-02",2),("2026-02-03",1),("2026-02-04",2),
    ("2026-02-05",1),("2026-02-06",2),("2026-02-07",2),("2026-02-08",2),
    ("2026-02-09",2),("2026-02-10",2),("2026-02-11",2),("2026-02-12",2),
    ("2026-02-13",2),("2026-02-14",2),("2026-02-15",2),("2026-02-16",2),
    ("2026-02-17",3),("2026-02-18",1),("2026-02-26",1),("2026-02-27",1),
    ("2026-02-28",1),
    ("2026-03-01",2),("2026-03-02",1),("2026-03-03",1),("2026-03-04",1),
    ("2026-03-12",1),("2026-03-13",2),("2026-03-14",1),("2026-03-15",1),
    ("2026-03-16",2),("2026-03-17",1),("2026-03-18",2),("2026-03-19",1),
    ("2026-03-20",2),("2026-03-21",1),("2026-03-22",2),
]

# ── Build interpolated yearly curve ───────────────────────────────────
# Known monthly averages (mid-month as x-axis anchor)
known_months = sorted(actual_data.keys())
known_avgs = [actual_data[m][0] for m in known_months]
known_samples = [actual_data[m][1] for m in known_months]

# April manually set to 0.75x (3.5/day) — steeper ramp than spline suggested
april_est = 3.5  # 0.75 * 4.7 = 3.525 ≈ 3.5
print(f"April estimate (manual 0.75x): {april_est:.1f}/day")

# Build full profile with April included, then fit spline through ALL 12 months
full_monthly = {}
for m in range(1, 13):
    if m in actual_data:
        full_monthly[m] = actual_data[m][0]
    elif m == 4:
        full_monthly[m] = april_est
    else:
        full_monthly[m] = 4.7  # fallback (shouldn't hit)

# Refit spline through all 12 months (including manual April)
all_months = sorted(full_monthly.keys())
all_avgs = [full_monthly[m] for m in all_months]
x_all = np.array(all_months, dtype=float)
y_all = np.array(all_avgs, dtype=float)

# Wrap for periodic continuity
x_ext = np.concatenate([[m - 12 for m in all_months[-2:]], x_all, [m + 12 for m in all_months[:2]]])
y_ext = np.concatenate([y_all[-2:], y_all, y_all[:2]])
cs = CubicSpline(x_ext, y_ext)

print("\nFull monthly profile (500104 HD Original):")
for m in range(1, 13):
    source = "ACTUAL" if m in actual_data else "INTERPOLATED"
    print(f"  Month {m:2d}: {full_monthly[m]:4.1f}/day  [{source}]")

overall_avg = sum(full_monthly.values()) / 12
print(f"\n  Yearly avg: {overall_avg:.1f}/day")

# ── High-res smooth curve for full year ───────────────────────────────
x_smooth = np.linspace(1, 12, 365)
y_smooth = cs(x_smooth)

# ── Multipliers (derived from full profile) ───────────────────────────
print("\nDerived monthly multipliers (base = 4.7):")
for m in range(1, 13):
    mult = full_monthly[m] / 4.7
    print(f"  Month {m:2d}: {mult:.2f}")

# ══════════════════════════════════════════════════════════════════════
# PLOT
# ══════════════════════════════════════════════════════════════════════
fig, axes = plt.subplots(2, 1, figsize=(16, 12), gridspec_kw={'height_ratios': [2, 1]})
fig.suptitle('Mock up HD Original 12PK (500104) — Seasonal Sales Analysis\n'
             'Store 70012004 | 177 days sampled | Overall avg: 4.7/day',
             fontsize=14, fontweight='bold', y=0.98)

# ── Top panel: Daily scatter + trend line ─────────────────────────────
ax1 = axes[0]

# Normalize all dates to a single year (2025) for overlay
raw_dates = []
raw_sales = []
for ds, sold in raw_daily:
    dt = datetime.strptime(ds, "%Y-%m-%d")
    # Normalize to 2025 calendar year
    normalized = dt.replace(year=2025)
    if dt.month <= 3 and dt.year == 2026:
        # Winter data from 2026 → show at end of year cycle
        # Actually, for a Jan-Dec view, keep Jan/Feb/Mar at start
        normalized = dt.replace(year=2025)
    raw_dates.append(normalized)
    raw_sales.append(sold)

# Sort by normalized date
pairs = sorted(zip(raw_dates, raw_sales))
raw_dates = [p[0] for p in pairs]
raw_sales = [p[1] for p in pairs]

# Scatter: actual daily data points
ax1.scatter(raw_dates, raw_sales, s=18, alpha=0.5, color='#2196F3', label='Daily sales (actual)', zorder=3)

# Smooth trend line across the year
trend_dates = [datetime(2025, 1, 1) + timedelta(days=i) for i in range(365)]
trend_months = [(d.month - 1) + (d.day - 1) / 30.44 + 1 for d in trend_dates]
trend_values = cs(trend_months)
ax1.plot(trend_dates, trend_values, color='#E53935', linewidth=2.5, label='Interpolated trend (cubic spline)', zorder=4)

# Monthly average bars (actual data)
for m in known_months:
    mid_date = datetime(2025, m, 15)
    avg = actual_data[m][0]
    n = actual_data[m][1]
    bar = ax1.bar(mid_date, avg, width=20, alpha=0.25, color='#4CAF50', zorder=2)

# April interpolated bar (hatched)
apr_mid = datetime(2025, 4, 15)
ax1.bar(apr_mid, april_est, width=20, alpha=0.35, color='#FF9800',
        hatch='///', edgecolor='#E65100', label=f'April (interpolated): {april_est:.1f}/day', zorder=2)

# Overall average line
ax1.axhline(y=4.7, color='gray', linestyle='--', linewidth=1, alpha=0.7, label='Overall avg: 4.7/day')

# Annotations
ax1.annotate(f'Jun peak\n9.1/day', xy=(datetime(2025, 6, 15), 9.1),
             xytext=(datetime(2025, 6, 15), 13), fontsize=9, fontweight='bold',
             ha='center', color='#B71C1C',
             arrowprops=dict(arrowstyle='->', color='#B71C1C', lw=1.5))

ax1.annotate(f'Mar trough\n1.4/day', xy=(datetime(2025, 3, 15), 1.4),
             xytext=(datetime(2025, 3, 1), 4.5), fontsize=9, fontweight='bold',
             ha='center', color='#1565C0',
             arrowprops=dict(arrowstyle='->', color='#1565C0', lw=1.5))

ax1.annotate(f'Apr est.\n{april_est:.1f}/day', xy=(datetime(2025, 4, 15), april_est),
             xytext=(datetime(2025, 4, 20), 6.5), fontsize=9, fontweight='bold',
             ha='center', color='#E65100',
             arrowprops=dict(arrowstyle='->', color='#E65100', lw=1.5))

# Season shading
ax1.axvspan(datetime(2025, 6, 1), datetime(2025, 8, 31), alpha=0.06, color='red', label='Peak season (Jun-Aug)')
ax1.axvspan(datetime(2025, 11, 1), datetime(2025, 12, 31), alpha=0.06, color='blue')
ax1.axvspan(datetime(2025, 1, 1), datetime(2025, 3, 31), alpha=0.06, color='blue', label='Slow season (Nov-Mar)')

ax1.set_xlim(datetime(2025, 1, 1), datetime(2025, 12, 31))
ax1.set_ylim(0, 18)
ax1.set_ylabel('Pieces Sold / Day', fontsize=11)
ax1.set_title('Daily Sales + Projected Yearly Trend', fontsize=12)
ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
ax1.xaxis.set_major_locator(mdates.MonthLocator())
ax1.legend(loc='upper left', fontsize=8, ncol=2)
ax1.grid(True, alpha=0.3)

# ── Bottom panel: Monthly multiplier profile ──────────────────────────
ax2 = axes[1]

months = list(range(1, 13))
month_names = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
avgs = [full_monthly[m] for m in months]
multipliers = [full_monthly[m] / 4.7 for m in months]

# Color bars by season intensity
colors = []
for m in months:
    mult = full_monthly[m] / 4.7
    if mult > 1.5:
        colors.append('#E53935')  # hot
    elif mult > 1.0:
        colors.append('#FF9800')  # warm
    elif mult > 0.55:
        colors.append('#FFC107')  # shoulder
    else:
        colors.append('#2196F3')  # cold

bars = ax2.bar(month_names, avgs, color=colors, alpha=0.8, edgecolor='white', linewidth=0.5)

# Add multiplier labels on bars
for i, (bar, mult, avg) in enumerate(zip(bars, multipliers, avgs)):
    source = "est" if months[i] == 4 else ""
    label = f'{avg:.1f}\n({mult:.2f}x)'
    if source:
        label = f'{avg:.1f}\n({mult:.2f}x)\n[est]'
    ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.15,
             label, ha='center', va='bottom', fontsize=8, fontweight='bold')

# Sample size annotations at bottom
for i, m in enumerate(months):
    if m in actual_data:
        n = actual_data[m][1]
        ax2.text(i, 0.2, f'n={n}', ha='center', va='bottom', fontsize=7, color='white', fontweight='bold')
    else:
        ax2.text(i, 0.2, 'n=0', ha='center', va='bottom', fontsize=7, color='white', fontstyle='italic')

ax2.axhline(y=4.7, color='gray', linestyle='--', linewidth=1, alpha=0.7)
ax2.text(11.5, 4.85, 'avg 4.7', fontsize=8, color='gray', ha='right')
ax2.set_ylim(0, 11.5)
ax2.set_ylabel('Avg Pieces / Day', fontsize=11)
ax2.set_title('Monthly Profile — Avg Sales/Day with Multipliers (base=4.7)', fontsize=12)
ax2.grid(True, axis='y', alpha=0.3)

# ── 6.5x swing annotation ────────────────────────────────────────────
ax2.annotate('', xy=(2, 1.4), xytext=(5, 9.1),
             arrowprops=dict(arrowstyle='<->', color='#B71C1C', lw=2))
ax2.text(3.5, 5.5, '6.5x\nswing', ha='center', fontsize=10, fontweight='bold', color='#B71C1C')

plt.tight_layout(rect=[0, 0, 1, 0.95])

save_path = '/home/demo/Levaintron-V4-Decision-Engine/charts/500104_seasonal_trend.png'
plt.savefig(save_path, dpi=150, bbox_inches='tight')
print(f"\nSaved to: {save_path}")
plt.close()
