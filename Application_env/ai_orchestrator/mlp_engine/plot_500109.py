#!/usr/bin/env python3
"""
Mock up Bagels Everything 6PK (500109) — Seasonal Trend Visualization
Plots actual monthly avg/day sales, interpolates April, and draws smooth trend line.
"""

import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import CubicSpline

# Actual data from seasonal_data_entry (May 2025 - Mar 2026)
# Arranged as calendar year Jan-Dec
MONTHLY_AVG = {
    1: 3.6,   # Jan 2026
    2: 4.5,   # Feb 2026
    3: 4.9,   # Mar 2026
    # 4: ???  # Apr — no data
    5: 5.7,   # May 2025
    6: 4.7,   # Jun 2025
    7: 4.6,   # Jul 2025
    8: 4.1,   # Aug 2025
    9: 5.1,   # Sep 2025
    10: 4.3,  # Oct 2025
    11: 3.8,  # Nov 2025
    12: 5.4,  # Dec 2025
}

BASE_SALES = 4.5  # overall average

# Known months (1-indexed)
known_months = sorted(MONTHLY_AVG.keys())
known_values = [MONTHLY_AVG[m] for m in known_months]
known_multipliers = [v / BASE_SALES for v in known_values]

# For cubic spline, wrap around year boundary for smooth interpolation
# Use not-a-knot boundary since periodic requires exact match
ext_months = [0] + known_months + [13]
ext_values = [MONTHLY_AVG[12]] + known_values + [MONTHLY_AVG[1]]
ext_multipliers = [v / BASE_SALES for v in ext_values]

# Fit cubic spline (not-a-knot for natural wrapping)
cs_sales = CubicSpline(ext_months, ext_values)
cs_mult = CubicSpline(ext_months, ext_multipliers)

# Interpolate April
april_sales = float(cs_sales(4))
april_mult = round(april_sales / BASE_SALES, 2)
print(f"Interpolated April: {april_sales:.1f}/day, multiplier={april_mult}")

# Generate smooth curve
x_smooth = np.linspace(1, 12, 300)
y_sales_smooth = cs_sales(x_smooth)
y_mult_smooth = cs_mult(x_smooth)

# All 12 months including interpolated April
all_months = list(range(1, 13))
all_sales = [MONTHLY_AVG.get(m, april_sales) for m in all_months]
all_multipliers = [round(v / BASE_SALES, 2) for v in all_sales]

month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
               'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

# ── Plot ─────────────────────────────────────────────────────────
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10), sharex=True)
fig.suptitle('Mock up Bagels Everything 6PK (500109) — Seasonal Profile',
             fontsize=16, fontweight='bold', y=0.98)

# --- Top: Avg Sales/Day ---
ax1.plot(x_smooth, y_sales_smooth, color='#2196F3', linewidth=2.5, alpha=0.7,
         label='Cubic spline trend')
ax1.scatter(known_months, known_values, color='#1565C0', s=100, zorder=5,
            edgecolors='white', linewidth=1.5, label='Actual data (11 months)')
ax1.scatter([4], [april_sales], color='#FF5722', s=120, zorder=5, marker='D',
            edgecolors='white', linewidth=1.5,
            label=f'Interpolated April ({april_sales:.1f}/day)')
ax1.axhline(y=BASE_SALES, color='gray', linestyle='--', alpha=0.5,
            label=f'Overall avg ({BASE_SALES}/day)')

# Annotate each point
for m in all_months:
    val = MONTHLY_AVG.get(m, april_sales)
    color = '#FF5722' if m == 4 else '#1565C0'
    ax1.annotate(f'{val:.1f}', (m, val), textcoords="offset points",
                 xytext=(0, 12), ha='center', fontsize=9, color=color,
                 fontweight='bold')

ax1.set_ylabel('Avg Sales / Day', fontsize=12)
ax1.set_ylim(2.5, 7.0)
ax1.legend(loc='upper right', fontsize=9)
ax1.grid(True, alpha=0.3)
ax1.set_title('Daily Sales Rate by Month', fontsize=12)

# --- Bottom: Multiplier ---
ax2.bar(all_months, all_multipliers, color=['#FF5722' if m == 4 else '#2196F3' for m in all_months],
        alpha=0.7, edgecolor='white', linewidth=1)
ax2.plot(x_smooth, y_mult_smooth, color='#1565C0', linewidth=2, alpha=0.6)
ax2.axhline(y=1.0, color='red', linestyle='--', alpha=0.5, label='1.0x baseline')

# Annotate multipliers
for m, mult in zip(all_months, all_multipliers):
    color = '#FF5722' if m == 4 else '#1565C0'
    ax2.annotate(f'{mult:.2f}x', (m, mult), textcoords="offset points",
                 xytext=(0, 8), ha='center', fontsize=9, color=color,
                 fontweight='bold')

ax2.set_ylabel('Monthly Multiplier', fontsize=12)
ax2.set_xlabel('Month', fontsize=12)
ax2.set_xticks(all_months)
ax2.set_xticklabels(month_names, fontsize=10)
ax2.set_ylim(0.5, 1.5)
ax2.legend(loc='upper right', fontsize=9)
ax2.grid(True, alpha=0.3)
ax2.set_title('Seasonal Multiplier (avg/day ÷ 4.5)', fontsize=12)

plt.tight_layout(rect=[0, 0, 1, 0.96])

# Print summary table
print(f"\n{'='*60}")
print(f"  500109 BAGELS EVERYTHING — SEASONAL MULTIPLIERS")
print(f"{'='*60}")
print(f"  {'Month':<6} {'Avg/Day':>8} {'Multiplier':>11} {'Source':>12}")
print(f"  {'-'*42}")
for m in all_months:
    val = MONTHLY_AVG.get(m, april_sales)
    mult = round(val / BASE_SALES, 2)
    source = 'INTERPOLATED' if m == 4 else 'actual'
    print(f"  {month_names[m-1]:<6} {val:>8.1f} {mult:>11.2f} {source:>12}")
print(f"  {'-'*42}")
print(f"  {'AVG':<6} {BASE_SALES:>8.1f} {'1.00':>11}")
print(f"\n  Seasonal range: {min(all_multipliers):.2f}x — {max(all_multipliers):.2f}x "
      f"({max(all_multipliers)/min(all_multipliers):.1f}x swing)")

save_path = '/home/demo/Levaintron-V4-Decision-Engine/Application_env/ai_orchestrator/mlp_engine/bagels_everything_seasonal.png'
plt.savefig(save_path, dpi=150, bbox_inches='tight')
print(f"\n  Saved to: {save_path}")
plt.show()
