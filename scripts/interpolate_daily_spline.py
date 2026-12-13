#!/usr/bin/env python3
"""
Daily Cubic Spline Interpolation — All Products

Replaces the flat monthly + week-of-month multiplier system with a single
smooth seasonal curve per SKU. DOW multipliers are kept separate.

Steps:
  1. Load raw POS data from daily_sales_log for each SKU
  2. Load DOW multipliers from product_dow_multipliers to DOW-neutralize the data
  3. Group into ISO weeks, compute DOW-neutral weekly averages
  4. Fit cyclic cubic spline through weekly anchor points
  5. Evaluate spline at DOY 1-366 to get daily seasonal multiplier
  6. Write to product_daily_multipliers table
  7. Print 366-element arrays for embedding in data generators
  8. Generate diagnostic chart per SKU

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python scripts/interpolate_daily_spline.py              # dry run
    python scripts/interpolate_daily_spline.py --write      # write to DB
    python scripts/interpolate_daily_spline.py --sku 500101 # single SKU
    python scripts/interpolate_daily_spline.py --chart      # generate charts
"""

import argparse
import os
import sys
from datetime import date, timedelta
from collections import defaultdict

import numpy as np
from scipy.interpolate import CubicSpline

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

import psycopg2
import psycopg2.extras

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo")
STORE_ID = '70012004'

ALL_SKUS = ['500109', '500103', '500104', '500101', '500107', '500111', '500102']

MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
               'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def load_pos_data(cur, sku):
    """Load daily POS data from daily_sales_log."""
    cur.execute("""
        SELECT sale_date, day_of_week, pieces_sold
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        ORDER BY sale_date
    """, (sku, STORE_ID))
    rows = cur.fetchall()
    print(f"  Loaded {len(rows)} daily POS records")
    return rows


def load_dow_multipliers(cur, sku):
    """Load DOW multipliers from DB to neutralize weekly cycle from data."""
    cur.execute("""
        SELECT day_of_week, multiplier
        FROM product_dow_multipliers
        WHERE sku = %s AND store_id = %s
    """, (sku, STORE_ID))
    rows = cur.fetchall()
    dow_map = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}
    # The table stores day_of_week as integer 0-6
    mults = {}
    for r in rows:
        mults[r['day_of_week']] = float(r['multiplier'])

    if not mults:
        print("  WARNING: No DOW multipliers in DB, using 1.0 for all days")
        return {i: 1.0 for i in range(7)}

    return mults


def compute_weekly_anchors(rows, dow_mults):
    """
    Group POS data into ISO weeks, compute DOW-neutralized weekly averages.

    DOW-neutralizing: divide each day's sales by its DOW multiplier before
    averaging, so the weekly average reflects pure seasonal demand without
    the Tuesday-is-busier-than-Wednesday effect.

    Returns list of (doy_midpoint, multiplier) tuples.
    """
    # DOW name to index mapping
    dow_name_to_idx = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}

    # Group by ISO week
    weeks = defaultdict(list)
    week_dates = defaultdict(list)
    for r in rows:
        d = r['sale_date']
        iso_year, iso_week, _ = d.isocalendar()
        dow_name = r['day_of_week']
        dow_idx = dow_name_to_idx.get(dow_name, d.weekday())
        dow_mult = dow_mults.get(dow_idx, 1.0)
        # DOW-neutralize: remove weekly cycle from raw sales
        neutralized = r['pieces_sold'] / dow_mult if dow_mult > 0 else r['pieces_sold']
        weeks[(iso_year, iso_week)].append(neutralized)
        week_dates[(iso_year, iso_week)].append(d)

    # Compute overall DOW-neutralized average
    all_neutralized = []
    for vals in weeks.values():
        all_neutralized.extend(vals)
    overall_avg = np.mean(all_neutralized) if all_neutralized else 1.0
    print(f"  DOW-neutralized overall avg: {overall_avg:.2f}/day")

    # Build anchor points: (doy_of_week_midpoint, multiplier)
    # Data spans two calendar years (May 2025 → Mar 2026), so we use DOY
    # but average duplicates (e.g., if we have data for DOY 50 in both years)
    doy_mults = defaultdict(list)
    anchors_raw = []
    for (iso_year, iso_week), vals in sorted(weeks.items()):
        if len(vals) < 2:
            continue  # skip weeks with too few data points
        week_avg = np.mean(vals)
        mult = week_avg / overall_avg

        # Use the median date of the week as the anchor point
        dates = sorted(week_dates[(iso_year, iso_week)])
        mid_date = dates[len(dates) // 2]
        doy = mid_date.timetuple().tm_yday

        doy_mults[doy].append(mult)
        anchors_raw.append((doy, mult, mid_date, len(vals)))

    # Average any duplicate DOY entries (from multi-year data)
    anchors = []
    for doy in sorted(doy_mults.keys()):
        avg_mult = np.mean(doy_mults[doy])
        # Use first raw anchor's metadata for this DOY
        for ar in anchors_raw:
            if ar[0] == doy:
                anchors.append((doy, avg_mult, ar[2], ar[3]))
                break

    print(f"  Built {len(anchors)} weekly anchor points (from {len(anchors_raw)} raw)")
    return anchors, overall_avg


def fit_cyclic_spline(anchors):
    """
    Fit a cyclic cubic spline through weekly anchor points.

    Uses ghost points at DOY-365 and DOY+365 so the spline wraps
    smoothly from Dec→Jan without requiring identical endpoint values.
    """
    doys = [a[0] for a in anchors]
    mults = [a[1] for a in anchors]

    # Cyclic extension: wrap data before and after the year
    extended_doys = []
    extended_mults = []

    # Ghost points: previous year
    for d, m in zip(doys, mults):
        extended_doys.append(d - 365)
        extended_mults.append(m)

    # Actual data
    for d, m in zip(doys, mults):
        extended_doys.append(d)
        extended_mults.append(m)

    # Ghost points: next year
    for d, m in zip(doys, mults):
        extended_doys.append(d + 365)
        extended_mults.append(m)

    cs = CubicSpline(extended_doys, extended_mults, bc_type='not-a-knot')

    # Evaluate at DOY 1-366
    daily_doys = np.arange(1, 367)
    daily_mults = cs(daily_doys)

    # Clamp to reasonable range
    daily_mults = np.clip(daily_mults, 0.15, 3.5)

    return daily_mults, cs


def determine_confidence(anchors):
    """
    Mark each DOY as 'data' or 'extrapolated' based on proximity to anchor points.

    A DOY is 'data' if it's within 10 days of an anchor point.
    """
    anchor_doys = set()
    for a in anchors:
        # Mark a range around each anchor
        for offset in range(-10, 11):
            d = a[0] + offset
            if d < 1:
                d += 365
            elif d > 366:
                d -= 365
            anchor_doys.add(d)

    confidences = []
    for doy in range(1, 367):
        if doy in anchor_doys:
            confidences.append('data')
        else:
            confidences.append('extrapolated')

    return confidences


def write_to_db(cur, conn, sku, daily_mults, confidences, dry_run=True):
    """Write 366 daily multipliers to product_daily_multipliers table."""
    if dry_run:
        data_count = sum(1 for c in confidences if c == 'data')
        extrap_count = sum(1 for c in confidences if c == 'extrapolated')
        print(f"  DRY RUN: would write 366 rows ({data_count} data, {extrap_count} extrapolated)")
        return

    # Create table if needed
    cur.execute("""
        CREATE TABLE IF NOT EXISTS product_daily_multipliers (
            id SERIAL PRIMARY KEY,
            sku VARCHAR(30) NOT NULL,
            store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
            day_of_year INTEGER NOT NULL CHECK (day_of_year BETWEEN 1 AND 366),
            multiplier REAL NOT NULL DEFAULT 1.0,
            confidence VARCHAR(20) DEFAULT 'interpolated',
            updated_at TIMESTAMP DEFAULT NOW(),
            UNIQUE(sku, store_id, day_of_year)
        )
    """)
    conn.commit()

    # Upsert all 366 days
    for doy in range(1, 367):
        mult = float(daily_mults[doy - 1])
        conf = confidences[doy - 1]
        cur.execute("""
            INSERT INTO product_daily_multipliers (sku, store_id, day_of_year, multiplier, confidence)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (sku, store_id, day_of_year)
            DO UPDATE SET multiplier = EXCLUDED.multiplier,
                          confidence = EXCLUDED.confidence,
                          updated_at = NOW()
        """, (sku, STORE_ID, doy, mult, conf))
    conn.commit()
    print(f"  Wrote 366 rows to product_daily_multipliers")


def print_daily_array(sku, daily_mults):
    """Print the 366-element array for embedding in data generators."""
    print(f"\n  # Paste into data_generator_{sku}.py:")
    print(f"  DAILY_MULTIPLIERS = [")
    for i in range(0, 366, 12):
        chunk = daily_mults[i:min(i+12, 366)]
        vals = ", ".join(f"{v:.3f}" for v in chunk)
        # Add month label at month boundaries
        # DOY 1=Jan1, 32=Feb1, 60=Mar1, 91=Apr1, 121=May1, 152=Jun1
        # 182=Jul1, 213=Aug1, 244=Sep1, 274=Oct1, 305=Nov1, 335=Dec1
        month_starts = {1: 'Jan', 32: 'Feb', 60: 'Mar', 91: 'Apr', 121: 'May',
                        152: 'Jun', 182: 'Jul', 213: 'Aug', 244: 'Sep',
                        274: 'Oct', 305: 'Nov', 335: 'Dec'}
        label = ""
        for doy in range(i+1, min(i+13, 367)):
            if doy in month_starts:
                label = f"  # {month_starts[doy]} starts"
                break
        end = "," if i + 12 < 366 else ""
        print(f"      {vals}{end}{label}")
    print(f"  ]")


def print_monthly_comparison(daily_mults):
    """Show average spline value per month vs the old flat multiplier."""
    month_days = {
        1: (1, 31), 2: (32, 59), 3: (60, 90), 4: (91, 120),
        5: (121, 151), 6: (152, 181), 7: (182, 212), 8: (213, 243),
        9: (244, 273), 10: (274, 304), 11: (305, 334), 12: (335, 365)
    }
    print(f"\n  Monthly averages from spline:")
    for m in range(1, 13):
        start, end = month_days[m]
        month_avg = np.mean(daily_mults[start-1:end])
        min_val = np.min(daily_mults[start-1:end])
        max_val = np.max(daily_mults[start-1:end])
        print(f"    {MONTH_NAMES[m-1]:>3}: avg={month_avg:.3f}  range=[{min_val:.3f}, {max_val:.3f}]")


def generate_chart(sku, product_name, daily_mults, anchors, chart_dir='charts'):
    """Generate diagnostic chart: spline curve + raw weekly anchors."""
    if not HAS_MATPLOTLIB:
        print("  Skipping chart (matplotlib not available)")
        return

    os.makedirs(chart_dir, exist_ok=True)

    fig, ax = plt.subplots(1, 1, figsize=(14, 5))

    # Spline curve
    doys = np.arange(1, 367)
    ax.plot(doys, daily_mults, 'b-', linewidth=1.5, label='Daily spline', alpha=0.8)

    # Weekly anchor points
    anchor_doys = [a[0] for a in anchors]
    anchor_mults = [a[1] for a in anchors]
    ax.scatter(anchor_doys, anchor_mults, c='red', s=30, zorder=5,
               label=f'Weekly anchors ({len(anchors)})', alpha=0.7)

    # Reference line at 1.0
    ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5)

    # Month boundaries
    month_starts = [1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335]
    for ms in month_starts:
        ax.axvline(x=ms, color='gray', linestyle=':', alpha=0.3)

    # Month labels
    month_mids = [(month_starts[i] + (month_starts[i+1] if i+1 < 12 else 366)) // 2
                  for i in range(12)]
    for mid, name in zip(month_mids, MONTH_NAMES):
        ax.text(mid, ax.get_ylim()[0] + 0.02, name, ha='center', fontsize=8, alpha=0.6)

    ax.set_xlabel('Day of Year')
    ax.set_ylabel('Seasonal Multiplier')
    ax.set_title(f'SKU {sku} — {product_name}\nDaily Cubic Spline Seasonal Multiplier')
    ax.legend(loc='upper right')
    ax.set_xlim(1, 366)
    ax.grid(True, alpha=0.3)

    path = os.path.join(chart_dir, f'spline_{sku}_daily.png')
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"  Chart saved: {path}")


def process_sku(cur, conn, sku, write=False, chart=False):
    """Process a single SKU: load data, fit spline, output results."""
    # Get product name
    cur.execute("SELECT product_name FROM products WHERE product_id = %s LIMIT 1", (sku,))
    row = cur.fetchone()
    product_name = row['product_name'] if row else f'SKU {sku}'

    print(f"\n{'='*60}")
    print(f"  SKU {sku} — {product_name}")
    print(f"{'='*60}")

    # Load data
    rows = load_pos_data(cur, sku)
    if len(rows) < 14:
        print(f"  SKIP: Not enough data ({len(rows)} days, need at least 14)")
        return None

    # Load DOW multipliers for neutralization
    dow_mults = load_dow_multipliers(cur, sku)
    print(f"  DOW multipliers: {', '.join(f'{k}:{v:.2f}' for k, v in sorted(dow_mults.items()))}")

    # Build weekly anchors
    anchors, overall_avg = compute_weekly_anchors(rows, dow_mults)

    # Fit spline
    daily_mults, cs = fit_cyclic_spline(anchors)

    # Confidence markers
    confidences = determine_confidence(anchors)

    # Output
    print_monthly_comparison(daily_mults)
    print_daily_array(sku, daily_mults)

    # Write to DB
    write_to_db(cur, conn, sku, daily_mults, confidences, dry_run=not write)

    # Chart
    if chart:
        generate_chart(sku, product_name, daily_mults, anchors)

    return daily_mults


def main():
    parser = argparse.ArgumentParser(description='Daily Cubic Spline Interpolation')
    parser.add_argument('--write', action='store_true', help='Write to DB (default: dry run)')
    parser.add_argument('--sku', type=str, default=None, help='Process single SKU')
    parser.add_argument('--chart', action='store_true', help='Generate diagnostic charts')
    args = parser.parse_args()

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    skus = [args.sku] if args.sku else ALL_SKUS

    print("=" * 60)
    print("  DAILY CUBIC SPLINE INTERPOLATION")
    print(f"  Mode: {'WRITE' if args.write else 'DRY RUN'}")
    print(f"  SKUs: {', '.join(skus)}")
    print("=" * 60)

    for sku in skus:
        process_sku(cur, conn, sku, write=args.write, chart=args.chart)

    cur.close()
    conn.close()

    print(f"\n{'='*60}")
    print(f"  DONE — processed {len(skus)} SKUs")
    if not args.write:
        print(f"  (dry run — use --write to save to DB)")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
