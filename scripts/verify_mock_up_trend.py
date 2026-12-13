#!/usr/bin/env python3
"""
Verify: Does the simulator's demand curve match the actual Mock up sales trend?

Overlays:
  1. Your raw data points (blue dots from the trend chart)
  2. The daily_forecast values (what the simulator sees as expected_sales)
  3. Simulated demand samples (what _simulate_sales() actually generates with noise)
  4. Your 30-day macro trend for comparison
"""
import os
import sys
import random
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import psycopg2
from datetime import datetime, timedelta
from scipy.ndimage import uniform_filter1d

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")

# Your raw data (same as plot_mock_up_trend.py)
raw_entries = [
    ('2025-05-22',6),('2025-05-23',7),('2025-05-24',7),('2025-05-25',7),
    ('2025-05-26',7),('2025-05-27',9),('2025-05-28',6),
    ('2025-06-08',2),('2025-06-09',2),('2025-06-10',3),('2025-06-11',2),
    ('2025-06-12',1),('2025-06-13',3),('2025-06-14',2),('2025-06-15',4),
    ('2025-06-16',3),('2025-06-17',4),('2025-06-18',2),('2025-06-19',6),
    ('2025-06-24',5),('2025-06-25',3),('2025-06-26',3),('2025-06-27',2),
    ('2025-06-28',3),('2025-06-29',3),('2025-06-30',3),
    ('2025-07-01',4),('2025-07-02',3),('2025-07-03',4),('2025-07-04',4),
    ('2025-07-05',4),('2025-07-06',4),('2025-07-07',5),('2025-07-08',6),
    ('2025-07-09',5),('2025-07-10',5),('2025-07-11',7),('2025-07-12',6),
    ('2025-07-13',6),('2025-07-17',6),('2025-07-18',7),('2025-07-19',6),
    ('2025-07-20',7),('2025-07-21',6),('2025-07-22',6),('2025-07-23',3),
    ('2025-07-24',3),('2025-07-25',2),('2025-07-26',1),('2025-07-27',2),
    ('2025-07-28',2),('2025-07-29',3),('2025-07-30',1),('2025-07-31',6),
    ('2025-08-01',10),('2025-08-02',9),('2025-08-03',10),('2025-08-04',9),
    ('2025-08-05',10),('2025-08-06',7),('2025-08-07',3),('2025-08-08',2),
    ('2025-08-09',3),('2025-08-10',2),('2025-08-11',3),('2025-08-12',4),
    ('2025-08-13',3),('2025-08-14',3),('2025-08-15',3),('2025-08-16',3),
    ('2025-08-17',4),('2025-08-18',3),('2025-08-19',4),('2025-08-20',3),
    ('2025-08-21',3),('2025-08-22',3),('2025-08-23',3),('2025-08-24',4),
    ('2025-09-01',7),('2025-09-02',9),('2025-09-03',7),('2025-09-04',5),
    ('2025-09-05',5),('2025-09-06',5),('2025-09-07',6),
    ('2025-09-16',3),('2025-09-17',3),('2025-09-18',6),('2025-09-19',6),
    ('2025-09-20',6),('2025-09-21',7),('2025-09-22',6),('2025-09-30',3),
    ('2025-10-01',2),('2025-10-02',3),('2025-10-03',2),('2025-10-04',3),
    ('2025-10-05',3),('2025-10-06',3),('2025-10-07',2),('2025-10-08',2),
    ('2025-10-09',2),('2025-10-10',2),('2025-10-11',2),('2025-10-12',3),
    ('2025-10-28',3),('2025-10-29',3),('2025-10-30',3),('2025-10-31',4),
    ('2025-11-01',3),('2025-11-02',3),('2025-11-03',3),
    ('2025-11-06',3),('2025-11-07',2),('2025-11-08',3),('2025-11-09',3),
    ('2025-11-10',3),('2025-11-11',3),('2025-11-12',2),
    ('2025-12-03',7),('2025-12-04',2),('2025-12-05',3),('2025-12-06',2),
    ('2025-12-07',2),('2025-12-08',2),('2025-12-09',3),
    ('2026-01-23',5),('2026-01-24',4),('2026-01-25',5),('2026-01-26',5),
    ('2026-01-27',5),('2026-01-28',4),('2026-01-29',2),('2026-01-30',2),
    ('2026-01-31',3),
    ('2026-02-01',3),('2026-02-02',2),('2026-02-03',3),('2026-02-04',2),
    ('2026-02-05',5),('2026-02-06',5),('2026-02-07',5),('2026-02-08',6),
    ('2026-02-09',6),('2026-02-10',6),('2026-02-11',4),('2026-02-12',2),
    ('2026-02-13',2),('2026-02-14',2),('2026-02-15',2),('2026-02-16',2),
    ('2026-02-17',2),('2026-02-18',2),
    ('2026-02-26',2),('2026-02-27',3),('2026-02-28',2),
    ('2026-03-01',3),('2026-03-02',2),('2026-03-03',3),('2026-03-04',2),
    ('2026-03-12',6),('2026-03-13',6),('2026-03-14',5),('2026-03-15',7),
    ('2026-03-16',6),('2026-03-17',7),('2026-03-18',5),
]

# Load daily_forecast
conn = psycopg2.connect(DB_URL)
cur = conn.cursor()
cur.execute("""
    SELECT forecast_date, expected_sales, monthly_multiplier
    FROM daily_forecast
    WHERE sku = '500102' AND store_id = '70012004'
    AND forecast_date BETWEEN '2025-05-01' AND '2026-03-18'
    ORDER BY forecast_date
""")
forecast_rows = cur.fetchall()
cur.close()
conn.close()

forecast_dates = [datetime.combine(r[0], datetime.min.time()) for r in forecast_rows]
forecast_values = [float(r[1]) for r in forecast_rows]

# Simulate demand 5 times to show noise range
random.seed(42)
sim_runs = []
for run in range(5):
    demands = []
    for fc in forecast_values:
        noise = random.gauss(0, 0.8)
        demand = max(1, round(fc + noise))
        demands.append(demand)
    sim_runs.append(demands)

sim_array = np.array(sim_runs)
sim_mean = sim_array.mean(axis=0)
sim_min = sim_array.min(axis=0)
sim_max = sim_array.max(axis=0)

# Raw data
raw_dates = [datetime.strptime(d, '%Y-%m-%d') for d, _ in raw_entries]
raw_values = [v for _, v in raw_entries]

# Smooth trends
forecast_smooth_14 = uniform_filter1d(np.array(forecast_values), size=14, mode='nearest')
forecast_smooth_30 = uniform_filter1d(np.array(forecast_values), size=30, mode='nearest')

# Interpolate raw data for comparison smoothing
from scipy.interpolate import interp1d
date_start = datetime(2025, 5, 1)
date_end = datetime(2026, 3, 18)
all_dates = []
d = date_start
while d <= date_end:
    all_dates.append(d)
    d += timedelta(days=1)

known = {datetime.strptime(d, '%Y-%m-%d'): v for d, v in raw_entries}
known_ords = np.array(sorted([d.toordinal() for d in known.keys()]))
known_vals = np.array([known[datetime.fromordinal(o)] for o in known_ords])
interp_func = interp1d(known_ords, known_vals, kind='linear', fill_value='extrapolate')
all_ords = np.array([d.toordinal() for d in all_dates])
interpolated = np.clip(interp_func(all_ords), 0, None)
raw_smooth_30 = uniform_filter1d(interpolated, size=30, mode='nearest')

# Plot
fig, axes = plt.subplots(3, 1, figsize=(18, 16), sharex=True)
fig.suptitle(
    'Mock up 500102 — Seasonal Trend Verification\n'
    'Does the simulator demand curve match your actual sales data?',
    fontsize=14, fontweight='bold', y=0.98
)

# Panel 1: Raw data vs Forecast expected_sales
ax = axes[0]
ax.scatter(raw_dates, raw_values, color='#2196F3', s=20, zorder=3,
           label=f'Your actual sales ({len(raw_entries)} points)', alpha=0.7)
ax.plot(forecast_dates, forecast_values, color='#FF5722', linewidth=1.5, alpha=0.6,
        label='daily_forecast expected_sales (what simulator sees)')
ax.set_ylabel('Pieces/Day')
ax.set_title('Panel 1: Raw Sales Data vs Simulator Forecast Input')
ax.legend(loc='upper right', fontsize=9)
ax.grid(axis='y', alpha=0.3)

# Panel 2: 30-day smoothed trends overlaid
ax = axes[1]
ax.plot(all_dates, raw_smooth_30, color='#E91E63', linewidth=2.5,
        label='Your data — 30-day smooth (from trend chart)', zorder=4)
ax.plot(forecast_dates, forecast_smooth_30, color='#FF9800', linewidth=2.5,
        linestyle='--', label='Forecast — 30-day smooth (simulator input)', zorder=3)
ax.fill_between(all_dates, raw_smooth_30 - 0.5, raw_smooth_30 + 0.5,
                alpha=0.15, color='#E91E63', label='Actual ±0.5 band')
ax.axhline(y=4.0, color='green', linestyle=':', alpha=0.4, label='Overall avg (4.0)')
ax.set_ylabel('Pieces/Day (smoothed)')
ax.set_title('Panel 2: Trend Shape Comparison — Do They Match?')
ax.legend(loc='upper right', fontsize=9)
ax.grid(axis='y', alpha=0.3)

# Panel 3: Simulated demand range with noise
ax = axes[2]
ax.fill_between(forecast_dates, sim_min, sim_max, alpha=0.2, color='#4CAF50',
                label='Simulated demand range (5 runs)')
ax.plot(forecast_dates, sim_mean, color='#4CAF50', linewidth=1.5, alpha=0.8,
        label='Simulated demand mean')
ax.plot(forecast_dates, forecast_values, color='#FF5722', linewidth=1, alpha=0.4,
        label='Forecast (pre-noise)')
ax.scatter(raw_dates, raw_values, color='#2196F3', s=15, zorder=3, alpha=0.5,
           label='Your actual sales')
ax.set_ylabel('Pieces/Day')
ax.set_title('Panel 3: Simulated Demand (with noise) vs Actual — Will the MLP see realistic demand?')
ax.legend(loc='upper right', fontsize=9)
ax.grid(axis='y', alpha=0.3)

for a in axes:
    a.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    a.xaxis.set_major_locator(mdates.MonthLocator())
    a.set_xlim(date_start - timedelta(days=2), date_end + timedelta(days=2))

plt.tight_layout(rect=[0, 0, 1, 0.95])
output = '/home/demo/Playground/mock_up_500102_trend_verification.png'
plt.savefig(output, dpi=150, bbox_inches='tight')
plt.close()
print(f"Chart saved to: {output}")

# Print numerical comparison
print("\n  TREND SHAPE COMPARISON (30-day smoothed)")
print(f"  {'Month':>5}  {'Actual':>8}  {'Forecast':>8}  {'Delta':>6}  {'Match':>6}")
print(f"  {'-'*42}")
import calendar
for m in [5,6,7,8,9,10,11,12,1,2,3]:
    # Get indices for this month
    act_vals = [raw_smooth_30[i] for i, d in enumerate(all_dates)
                if d.month == m and i < len(raw_smooth_30)]
    fc_vals = [forecast_smooth_30[i] for i, d in enumerate(forecast_dates)
               if d.month == m and i < len(forecast_smooth_30)]
    if act_vals and fc_vals:
        a = np.mean(act_vals)
        f = np.mean(fc_vals)
        delta = f - a
        match = 'YES' if abs(delta) < 0.5 else 'CLOSE' if abs(delta) < 1.0 else 'OFF'
        mname = calendar.month_abbr[m]
        print(f"  {mname:>5}  {a:>8.1f}  {f:>8.1f}  {delta:>+5.1f}  {match:>6}")
