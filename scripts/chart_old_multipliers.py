"""
Reconstruct the old multiplier system (Monthly × DOW × WOM) as a daily curve
for SKU 500101 Mock up White, and chart it for visual comparison.

Shows what the MLP "sees" as expected sales for every day of the year
under the old 3-multiplier regime.
"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
from datetime import date, timedelta
import calendar

# --- SKU 500101 Mock up White 570G ---
BASE_SALES = 5.52

MONTHLY_MULTIPLIERS = {
    1: 0.74, 2: 0.93, 3: 0.82, 4: 0.98,
    5: 1.14, 6: 1.07, 7: 1.33, 8: 0.91,
    9: 0.91, 10: 1.34, 11: 0.70, 12: 0.72
}

DOW_MULTIPLIERS = {
    0: 0.99, 1: 1.07, 2: 0.89, 3: 0.94,
    4: 1.07, 5: 0.95, 6: 1.07
}

WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
    2:  {1: 1.11, 2: 0.89, 3: 1.17, 4: 0.78},
    3:  {1: 0.94, 2: 0.67, 3: 1.02, 4: 1.28},
    4:  {1: 1.02, 2: 0.78, 3: 1.10, 4: 1.03},
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
    6:  {1: 1.12, 2: 0.80, 3: 0.65, 4: 1.36},
    7:  {1: 0.74, 2: 0.77, 3: 0.54, 4: 1.55},
    8:  {1: 0.96, 2: 0.99, 3: 0.77, 4: 1.65},
    9:  {1: 1.14, 2: 1.00, 3: 1.10, 4: 0.80},
    10: {1: 1.28, 2: 0.84, 3: 1.00, 4: 0.71},
    11: {1: 1.50, 2: 0.70, 3: 0.78, 4: 1.00},
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},
}

def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4

# Build daily arrays for a full year (2026)
year = 2026
start = date(year, 1, 1)
days_in_year = 366 if calendar.isleap(year) else 365

dates = []
combined_mult = []       # monthly × dow × wom
monthly_only = []        # just monthly
dow_only = []            # just dow
wom_only = []            # just wom
expected_sales = []      # base × all three

for i in range(days_in_year):
    d = start + timedelta(days=i)
    dates.append(d)

    m_mult = MONTHLY_MULTIPLIERS[d.month]
    d_mult = DOW_MULTIPLIERS[d.weekday()]
    w_mult = WEEK_OF_MONTH_MULTIPLIERS[d.month][get_week_of_month(d.day)]

    monthly_only.append(m_mult)
    dow_only.append(d_mult)
    wom_only.append(w_mult)
    combined_mult.append(m_mult * d_mult * w_mult)
    expected_sales.append(BASE_SALES * m_mult * d_mult * w_mult)

dates = np.array(dates)
combined_mult = np.array(combined_mult)
monthly_only = np.array(monthly_only)
dow_only = np.array(dow_only)
wom_only = np.array(wom_only)
expected_sales = np.array(expected_sales)

# ============================================================
# CHART 1: Full-year overview (3 panels)
# ============================================================
fig, axes = plt.subplots(3, 1, figsize=(18, 14), sharex=True)
fig.suptitle('SKU 500101 — Mock up White 570G\nOld Multiplier System: Monthly × DOW × WOM',
             fontsize=16, fontweight='bold', y=0.98)

# Panel 1: Individual multipliers stacked
ax1 = axes[0]
ax1.plot(dates, monthly_only, color='#2196F3', linewidth=2, label='Monthly', alpha=0.9)
ax1.plot(dates, dow_only, color='#FF9800', linewidth=1, label='DOW', alpha=0.7)
ax1.plot(dates, wom_only, color='#4CAF50', linewidth=1, label='WOM', alpha=0.7)
ax1.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
ax1.set_ylabel('Multiplier Value')
ax1.set_title('Individual Multipliers (Monthly, DOW, WOM)')
ax1.legend(loc='upper right')
ax1.set_ylim(0.3, 1.8)
ax1.grid(True, alpha=0.3)

# Add month labels
for m in range(1, 13):
    month_start = date(year, m, 1)
    ax1.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)
    mid = date(year, m, 15)
    ax1.text(mid, 1.72, calendar.month_abbr[m], ha='center', fontsize=9, color='gray')

# Panel 2: Combined multiplier (monthly × DOW × WOM)
ax2 = axes[1]
ax2.fill_between(dates, combined_mult, alpha=0.3, color='#9C27B0')
ax2.plot(dates, combined_mult, color='#9C27B0', linewidth=0.8, alpha=0.8)
# Rolling 7-day average to show the trend without DOW noise
rolling_7d = np.convolve(combined_mult, np.ones(7)/7, mode='same')
ax2.plot(dates, rolling_7d, color='#E91E63', linewidth=2.5, label='7-day avg (trend)', zorder=5)
ax2.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)
ax2.set_ylabel('Combined Multiplier')
ax2.set_title('Combined Multiplier (Monthly × DOW × WOM) with 7-day Rolling Average')
ax2.legend(loc='upper right')
ax2.grid(True, alpha=0.3)

for m in range(1, 13):
    month_start = date(year, m, 1)
    ax2.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)

# Panel 3: Expected daily sales (base × all multipliers)
ax3 = axes[2]
ax3.bar(dates, expected_sales, width=1.0, color='#00BCD4', alpha=0.6, label='Daily expected sales')
# Rolling 7-day average
rolling_sales = np.convolve(expected_sales, np.ones(7)/7, mode='same')
ax3.plot(dates, rolling_sales, color='#D32F2F', linewidth=2.5, label='7-day avg', zorder=5)
ax3.axhline(y=BASE_SALES, color='orange', linestyle='--', alpha=0.7, label=f'Base rate ({BASE_SALES}/day)')
ax3.set_ylabel('Expected Sales (units/day)')
ax3.set_title(f'Expected Daily Sales (Base {BASE_SALES} × Monthly × DOW × WOM)')
ax3.legend(loc='upper right')
ax3.set_xlabel('Date (2026)')
ax3.grid(True, alpha=0.3)

for m in range(1, 13):
    month_start = date(year, m, 1)
    ax3.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)

ax3.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
ax3.xaxis.set_major_locator(mdates.MonthLocator())

plt.tight_layout(rect=[0, 0, 1, 0.96])
plt.savefig('charts/old_multipliers_500101_yearly.png', dpi=150, bbox_inches='tight')
plt.close()
print("Saved: charts/old_multipliers_500101_yearly.png")

# ============================================================
# CHART 2: Monthly subplots (12 panels)
# ============================================================
fig, axes = plt.subplots(3, 4, figsize=(20, 12))
fig.suptitle('SKU 500101 — Mock up White 570G\nOld System: Daily Expected Sales by Month',
             fontsize=16, fontweight='bold', y=0.98)

for m in range(1, 13):
    ax = axes[(m-1)//4][(m-1)%4]

    # Get days in this month
    days_in_month = calendar.monthrange(year, m)[1]
    month_days = list(range(1, days_in_month + 1))

    # Calculate expected sales for each day
    month_sales = []
    month_combined = []
    bar_colors = []
    for day in month_days:
        d = date(year, m, day)
        m_mult = MONTHLY_MULTIPLIERS[m]
        d_mult = DOW_MULTIPLIERS[d.weekday()]
        w = get_week_of_month(day)
        w_mult = WEEK_OF_MONTH_MULTIPLIERS[m][w]

        sales = BASE_SALES * m_mult * d_mult * w_mult
        month_sales.append(sales)
        month_combined.append(m_mult * d_mult * w_mult)

        # Color by DOW (weekend vs weekday)
        if d.weekday() >= 5:
            bar_colors.append('#FF9800')  # weekend
        else:
            bar_colors.append('#2196F3')  # weekday

    month_sales = np.array(month_sales)

    # Bar chart of daily sales
    ax.bar(month_days, month_sales, color=bar_colors, alpha=0.7, width=0.8)

    # WOM boundaries
    for wk_boundary in [7.5, 14.5, 21.5]:
        ax.axvline(x=wk_boundary, color='green', linestyle=':', alpha=0.4, linewidth=1)

    # Base sales line
    ax.axhline(y=BASE_SALES, color='red', linestyle='--', alpha=0.5, linewidth=1)

    # Monthly flat line (base × monthly only)
    flat_monthly = BASE_SALES * MONTHLY_MULTIPLIERS[m]
    ax.axhline(y=flat_monthly, color='purple', linestyle='-', alpha=0.4, linewidth=1.5)

    # WOM labels
    for wk in range(1, 5):
        wom_val = WEEK_OF_MONTH_MULTIPLIERS[m][wk]
        x_pos = (wk - 1) * 7 + 4
        if x_pos <= days_in_month:
            ax.text(x_pos, ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 10,
                    f'W{wk}:{wom_val:.2f}', ha='center', fontsize=7, color='green',
                    va='top')

    avg_sales = np.mean(month_sales)
    ax.set_title(f'{calendar.month_abbr[m]} (M:{MONTHLY_MULTIPLIERS[m]:.2f}, avg:{avg_sales:.1f}/day)',
                 fontsize=10, fontweight='bold')
    ax.set_xlim(0.5, 31.5)
    ax.set_ylim(0, max(month_sales) * 1.3 + 0.5)
    ax.tick_params(labelsize=8)

    # Re-add WOM labels now that ylim is set
    for wk in range(1, 5):
        wom_val = WEEK_OF_MONTH_MULTIPLIERS[m][wk]
        x_pos = (wk - 1) * 7 + 4
        if x_pos <= days_in_month:
            ax.text(x_pos, ax.get_ylim()[1] * 0.95,
                    f'W{wk}:{wom_val:.2f}', ha='center', fontsize=7, color='green')

    if (m-1)//4 == 2:
        ax.set_xlabel('Day of Month', fontsize=8)
    if (m-1)%4 == 0:
        ax.set_ylabel('Expected Sales', fontsize=8)

# Add legend
from matplotlib.patches import Patch
legend_elements = [
    Patch(facecolor='#2196F3', alpha=0.7, label='Weekday'),
    Patch(facecolor='#FF9800', alpha=0.7, label='Weekend'),
    plt.Line2D([0], [0], color='red', linestyle='--', label=f'Base ({BASE_SALES})'),
    plt.Line2D([0], [0], color='purple', linestyle='-', alpha=0.4, linewidth=1.5, label='Monthly flat'),
    plt.Line2D([0], [0], color='green', linestyle=':', label='WOM boundary'),
]
fig.legend(handles=legend_elements, loc='lower center', ncol=5, fontsize=10,
           bbox_to_anchor=(0.5, 0.01))

plt.tight_layout(rect=[0, 0.04, 1, 0.96])
plt.savefig('charts/old_multipliers_500101_monthly.png', dpi=150, bbox_inches='tight')
plt.close()
print("Saved: charts/old_multipliers_500101_monthly.png")

# ============================================================
# CHART 3: Staircase visualization showing the "blocky" nature
# ============================================================
fig, ax = plt.subplots(figsize=(18, 6))
fig.suptitle('SKU 500101 — Old System Decomposition: How Monthly × WOM Creates a Staircase',
             fontsize=14, fontweight='bold')

# Show monthly × WOM (no DOW) to isolate the staircase pattern
staircase = []
staircase_dates = []
for i in range(days_in_year):
    d = start + timedelta(days=i)
    staircase_dates.append(d)
    m_mult = MONTHLY_MULTIPLIERS[d.month]
    w_mult = WEEK_OF_MONTH_MULTIPLIERS[d.month][get_week_of_month(d.day)]
    staircase.append(m_mult * w_mult)

staircase = np.array(staircase)
staircase_dates = np.array(staircase_dates)

# Monthly only (flat steps)
monthly_flat = np.array([MONTHLY_MULTIPLIERS[d.month] for d in staircase_dates.tolist()])

ax.fill_between(staircase_dates, staircase, alpha=0.2, color='#9C27B0', label='Monthly × WOM (staircase)')
ax.step(staircase_dates, staircase, where='mid', color='#9C27B0', linewidth=1.5, alpha=0.8)
ax.step(staircase_dates, monthly_flat, where='mid', color='#2196F3', linewidth=2.5,
        alpha=0.8, label='Monthly only (flat steps)')
ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)

for m in range(1, 13):
    month_start = date(year, m, 1)
    ax.axvline(x=month_start, color='gray', linestyle=':', alpha=0.3)
    mid = date(year, m, 15)
    ax.text(mid, ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 2.0,
            calendar.month_abbr[m], ha='center', fontsize=9, color='gray')

# Fix text position after ylim is set
ax.set_ylim(0.2, 2.1)
for m in range(1, 13):
    mid = date(year, m, 15)
    ax.text(mid, 2.0, calendar.month_abbr[m], ha='center', fontsize=9, color='gray')

ax.set_ylabel('Multiplier Value')
ax.set_xlabel('Date (2026)')
ax.legend(loc='upper left', fontsize=11)
ax.grid(True, alpha=0.3)
ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
ax.xaxis.set_major_locator(mdates.MonthLocator())

plt.tight_layout()
plt.savefig('charts/old_multipliers_500101_staircase.png', dpi=150, bbox_inches='tight')
plt.close()
print("Saved: charts/old_multipliers_500101_staircase.png")

print("\nStats:")
print(f"  Combined mult range: {combined_mult.min():.3f} - {combined_mult.max():.3f}")
print(f"  Expected sales range: {expected_sales.min():.1f} - {expected_sales.max():.1f} units/day")
print(f"  Annual mean expected: {expected_sales.mean():.2f} units/day")
print(f"  Highest month: {calendar.month_abbr[max(MONTHLY_MULTIPLIERS, key=MONTHLY_MULTIPLIERS.get)]} ({max(MONTHLY_MULTIPLIERS.values()):.2f})")
print(f"  Lowest month: {calendar.month_abbr[min(MONTHLY_MULTIPLIERS, key=MONTHLY_MULTIPLIERS.get)]} ({min(MONTHLY_MULTIPLIERS.values()):.2f})")
