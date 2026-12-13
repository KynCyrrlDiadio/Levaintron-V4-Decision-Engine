#!/usr/bin/env python3
"""
Mock up 500102 — Yearly Sales Trend with Interpolation
Plots raw data, interpolated gaps, and smoothed trend line.
"""

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
from scipy.interpolate import interp1d
from scipy.ndimage import uniform_filter1d

# Raw data extracted from seasonal_data_entry.py session
# Format: (date_string, sales)
raw_entries = [
    # May 2025
    ('2025-05-22', 6), ('2025-05-23', 7), ('2025-05-24', 7), ('2025-05-25', 7),
    ('2025-05-26', 7), ('2025-05-27', 9), ('2025-05-28', 6),
    # June 2025
    ('2025-06-08', 2), ('2025-06-09', 2), ('2025-06-10', 3), ('2025-06-11', 2),
    ('2025-06-12', 1), ('2025-06-13', 3), ('2025-06-14', 2), ('2025-06-15', 4),
    ('2025-06-16', 3), ('2025-06-17', 4), ('2025-06-18', 2), ('2025-06-19', 6),
    ('2025-06-24', 5), ('2025-06-25', 3), ('2025-06-26', 3), ('2025-06-27', 2),
    ('2025-06-28', 3), ('2025-06-29', 3), ('2025-06-30', 3),
    # July 2025
    ('2025-07-01', 4), ('2025-07-02', 3), ('2025-07-03', 4), ('2025-07-04', 4),
    ('2025-07-05', 4), ('2025-07-06', 4), ('2025-07-07', 5), ('2025-07-08', 6),
    ('2025-07-09', 5), ('2025-07-10', 5), ('2025-07-11', 7), ('2025-07-12', 6),
    ('2025-07-13', 6),
    ('2025-07-17', 6), ('2025-07-18', 7), ('2025-07-19', 6), ('2025-07-20', 7),
    ('2025-07-21', 6), ('2025-07-22', 6), ('2025-07-23', 3), ('2025-07-24', 3),
    ('2025-07-25', 2), ('2025-07-26', 1), ('2025-07-27', 2), ('2025-07-28', 2),
    ('2025-07-29', 3), ('2025-07-30', 1), ('2025-07-31', 6),
    # August 2025
    ('2025-08-01', 10), ('2025-08-02', 9), ('2025-08-03', 10), ('2025-08-04', 9),
    ('2025-08-05', 10), ('2025-08-06', 7), ('2025-08-07', 3), ('2025-08-08', 2),
    ('2025-08-09', 3), ('2025-08-10', 2), ('2025-08-11', 3), ('2025-08-12', 4),
    ('2025-08-13', 3), ('2025-08-14', 3), ('2025-08-15', 3), ('2025-08-16', 3),
    ('2025-08-17', 4), ('2025-08-18', 3), ('2025-08-19', 4), ('2025-08-20', 3),
    ('2025-08-21', 3), ('2025-08-22', 3), ('2025-08-23', 3), ('2025-08-24', 4),
    # September 2025
    ('2025-09-01', 7), ('2025-09-02', 9), ('2025-09-03', 7), ('2025-09-04', 5),
    ('2025-09-05', 5), ('2025-09-06', 5), ('2025-09-07', 6),
    ('2025-09-16', 3), ('2025-09-17', 3), ('2025-09-18', 6), ('2025-09-19', 6),
    ('2025-09-20', 6), ('2025-09-21', 7), ('2025-09-22', 6),
    ('2025-09-30', 3),
    # October 2025
    ('2025-10-01', 2), ('2025-10-02', 3), ('2025-10-03', 2), ('2025-10-04', 3),
    ('2025-10-05', 3), ('2025-10-06', 3), ('2025-10-07', 2), ('2025-10-08', 2),
    ('2025-10-09', 2), ('2025-10-10', 2), ('2025-10-11', 2), ('2025-10-12', 3),
    ('2025-10-28', 3), ('2025-10-29', 3), ('2025-10-30', 3), ('2025-10-31', 4),
    # November 2025
    ('2025-11-01', 3), ('2025-11-02', 3), ('2025-11-03', 3),
    ('2025-11-06', 3), ('2025-11-07', 2), ('2025-11-08', 3), ('2025-11-09', 3),
    ('2025-11-10', 3), ('2025-11-11', 3), ('2025-11-12', 2),
    # December 2025
    ('2025-12-03', 7), ('2025-12-04', 2), ('2025-12-05', 3), ('2025-12-06', 2),
    ('2025-12-07', 2), ('2025-12-08', 2), ('2025-12-09', 3),
    # January 2026
    ('2026-01-23', 5), ('2026-01-24', 4), ('2026-01-25', 5), ('2026-01-26', 5),
    ('2026-01-27', 5), ('2026-01-28', 4), ('2026-01-29', 2), ('2026-01-30', 2),
    ('2026-01-31', 3),
    # February 2026
    ('2026-02-01', 3), ('2026-02-02', 2), ('2026-02-03', 3), ('2026-02-04', 2),
    ('2026-02-05', 5), ('2026-02-06', 5), ('2026-02-07', 5), ('2026-02-08', 6),
    ('2026-02-09', 6), ('2026-02-10', 6), ('2026-02-11', 4), ('2026-02-12', 2),
    ('2026-02-13', 2), ('2026-02-14', 2), ('2026-02-15', 2), ('2026-02-16', 2),
    ('2026-02-17', 2), ('2026-02-18', 2),
    ('2026-02-26', 2), ('2026-02-27', 3), ('2026-02-28', 2),
    # March 2026
    ('2026-03-01', 3), ('2026-03-02', 2), ('2026-03-03', 3), ('2026-03-04', 2),
    ('2026-03-12', 6), ('2026-03-13', 6), ('2026-03-14', 5), ('2026-03-15', 7),
    ('2026-03-16', 6), ('2026-03-17', 7), ('2026-03-18', 5),
]

# Parse into dates and values
raw_dates = [datetime.strptime(d, '%Y-%m-%d') for d, _ in raw_entries]
raw_values = [v for _, v in raw_entries]

# Full date range
date_start = datetime(2025, 5, 1)
date_end = datetime(2026, 3, 18)
all_dates = []
d = date_start
while d <= date_end:
    all_dates.append(d)
    d += timedelta(days=1)

# Build lookup of known data
known = {datetime.strptime(d, '%Y-%m-%d'): v for d, v in raw_entries}

# Interpolate missing days using linear interpolation between known points
known_ordinals = np.array([d.toordinal() for d in sorted(known.keys())])
known_vals = np.array([known[d] for d in sorted(known.keys())])

interp_func = interp1d(known_ordinals, known_vals, kind='linear',
                       fill_value='extrapolate', bounds_error=False)

all_ordinals = np.array([d.toordinal() for d in all_dates])
interpolated_values = interp_func(all_ordinals)
interpolated_values = np.clip(interpolated_values, 0, None)

# Separate known vs interpolated for plotting
known_mask = np.array([d in known for d in all_dates])
interp_mask = ~known_mask

# Smoothed trend line — 14-day rolling average
trend_14d = uniform_filter1d(interpolated_values, size=14, mode='nearest')

# Even smoother — 30-day rolling for the macro trend
trend_30d = uniform_filter1d(interpolated_values, size=30, mode='nearest')

# Plot
fig, ax = plt.subplots(figsize=(18, 7))

# Interpolated points (gaps filled)
ax.scatter(np.array(all_dates)[interp_mask],
           interpolated_values[interp_mask],
           color='#CCCCCC', s=12, zorder=2, label='Interpolated (estimated)', alpha=0.6)

# Raw data points
ax.scatter(np.array(all_dates)[known_mask],
           interpolated_values[known_mask],
           color='#2196F3', s=20, zorder=3, label=f'Actual sales ({len(raw_entries)} days)')

# 14-day smoothed trend
ax.plot(all_dates, trend_14d, color='#FF9800', linewidth=2, zorder=4,
        label='14-day smoothed trend', alpha=0.85)

# 30-day macro trend
ax.plot(all_dates, trend_30d, color='#E91E63', linewidth=2.5, zorder=5,
        label='30-day macro trend', linestyle='-')

# Overall average line
overall_avg = np.mean(raw_values)
ax.axhline(y=overall_avg, color='#4CAF50', linewidth=1, linestyle='--',
           alpha=0.6, label=f'Overall avg ({overall_avg:.1f}/day)')

# Month boundaries
for month in range(5, 13):
    boundary = datetime(2025, month, 1)
    ax.axvline(x=boundary, color='#E0E0E0', linewidth=0.5, linestyle='-', alpha=0.5)
for month in range(1, 4):
    boundary = datetime(2026, month, 1)
    ax.axvline(x=boundary, color='#E0E0E0', linewidth=0.5, linestyle='-', alpha=0.5)

# Shade the gaps where data was interpolated
gap_starts = []
in_gap = False
for i, d in enumerate(all_dates):
    if interp_mask[i] and not in_gap:
        gap_start = d
        in_gap = True
    elif not interp_mask[i] and in_gap:
        # Only shade gaps longer than 3 days
        if (d - gap_start).days > 3:
            ax.axvspan(gap_start, d, color='#FFF9C4', alpha=0.3, zorder=1)
        in_gap = False
if in_gap and (all_dates[-1] - gap_start).days > 3:
    ax.axvspan(gap_start, all_dates[-1], color='#FFF9C4', alpha=0.3, zorder=1)

# Annotations for peak and trough
peak_idx = np.argmax(trend_14d)
trough_idx = np.argmin(trend_14d[30:]) + 30  # skip first month edge effects
ax.annotate(f'Peak: {trend_14d[peak_idx]:.1f}/day',
            xy=(all_dates[peak_idx], trend_14d[peak_idx]),
            xytext=(0, 20), textcoords='offset points',
            fontsize=9, color='#FF9800', fontweight='bold',
            arrowprops=dict(arrowstyle='->', color='#FF9800', lw=1.2))
ax.annotate(f'Trough: {trend_14d[trough_idx]:.1f}/day',
            xy=(all_dates[trough_idx], trend_14d[trough_idx]),
            xytext=(0, -25), textcoords='offset points',
            fontsize=9, color='#FF9800', fontweight='bold',
            arrowprops=dict(arrowstyle='->', color='#FF9800', lw=1.2))

ax.set_title('Mock up Bread White 510G (500102) — Yearly Sales Trend\n'
             f'May 2025 – Mar 2026 | {len(raw_entries)} data points, '
             f'{sum(interp_mask)} interpolated | Avg: {overall_avg:.1f}/day',
             fontsize=14, fontweight='bold', pad=15)
ax.set_xlabel('Date', fontsize=11)
ax.set_ylabel('Daily Sales (pieces)', fontsize=11)
ax.xaxis.set_major_locator(mdates.MonthLocator())
ax.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
ax.xaxis.set_minor_locator(mdates.WeekdayLocator(byweekday=0))
ax.set_xlim(date_start - timedelta(days=2), date_end + timedelta(days=2))
ax.set_ylim(0, max(raw_values) + 2)
ax.legend(loc='upper right', fontsize=9, framealpha=0.9)
ax.grid(axis='y', alpha=0.3)
ax.tick_params(axis='both', labelsize=9)

plt.tight_layout()
output_path = '/home/demo/Playground/mock_up_500102_yearly_trend.png'
plt.savefig(output_path, dpi=150, bbox_inches='tight')
plt.close()

print(f"Chart saved to: {output_path}")
print(f"\nData summary:")
print(f"  Raw data points:    {len(raw_entries)}")
print(f"  Interpolated days:  {sum(interp_mask)}")
print(f"  Total days covered: {len(all_dates)}")
print(f"  Overall average:    {overall_avg:.1f}/day")
print(f"  14d trend range:    {trend_14d.min():.1f} – {trend_14d.max():.1f}")
print(f"  30d trend range:    {trend_30d.min():.1f} – {trend_30d.max():.1f}")
