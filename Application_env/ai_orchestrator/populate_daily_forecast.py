#!/usr/bin/env python3
"""
Populate Daily Forecast Table
Reads seasonal_pattern and generates a daily_forecast row for every day of the year.
MLP can then query: SELECT expected_sales FROM daily_forecast WHERE sku='500101' AND forecast_date = CURRENT_DATE;

Usage:
    python -m ai_orchestrator.populate_daily_forecast
    python -m ai_orchestrator.populate_daily_forecast --years 2025 2026 2027
    python -m ai_orchestrator.populate_daily_forecast --sku 500101 --store 70012004
"""

import argparse
import os
import sys
from datetime import date, timedelta

import psycopg2

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo")


def load_seasonal_pattern(cur, sku, store_id):
    cur.execute("""
        SELECT month, day_of_week, expected_daily, monthly_multiplier, dow_multiplier, confidence
        FROM seasonal_pattern
        WHERE sku = %s AND store_id = %s
    """, (sku, store_id))
    
    rows = cur.fetchall()
    if not rows:
        print(f"  No seasonal_pattern data found for SKU {sku}, store {store_id}")
        return None
    
    pattern = {}
    for r in rows:
        pattern[(r[0], r[1])] = {
            'expected': float(r[2]),
            'month_mult': float(r[3]),
            'dow_mult': float(r[4]),
            'confidence': r[5]
        }
    
    print(f"  Loaded {len(rows)} seasonal pattern entries ({len(rows)//7} months x 7 days)")
    return pattern


def generate_forecast(cur, sku, store_id, pattern, years):
    total_inserted = 0
    
    for year in years:
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        current = start
        rows = []
        
        while current <= end:
            month = current.month
            dow = current.strftime('%a')
            key = (month, dow)
            
            if key in pattern:
                p = pattern[key]
                rows.append((
                    sku, store_id, current, dow, month,
                    p['expected'], p['month_mult'], p['dow_mult'], p['confidence']
                ))
            current += timedelta(days=1)
        
        cur.executemany("""
            INSERT INTO daily_forecast 
            (sku, store_id, forecast_date, day_of_week, month, expected_sales, 
             monthly_multiplier, dow_multiplier, confidence)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (sku, store_id, forecast_date) DO UPDATE SET
                expected_sales = EXCLUDED.expected_sales,
                monthly_multiplier = EXCLUDED.monthly_multiplier,
                dow_multiplier = EXCLUDED.dow_multiplier,
                confidence = EXCLUDED.confidence
        """, rows)
        
        print(f"  {year}: {len(rows)} days generated")
        total_inserted += len(rows)
    
    return total_inserted


def show_sample(cur, sku):
    print("\n  --- This Week ---")
    cur.execute("""
        SELECT forecast_date, day_of_week, expected_sales, confidence
        FROM daily_forecast 
        WHERE sku = %s AND forecast_date BETWEEN CURRENT_DATE AND CURRENT_DATE + 6
        ORDER BY forecast_date
    """, (sku,))
    for r in cur.fetchall():
        print(f"    {r[0]} ({r[1]:>3}): {r[2]} pieces  [{r[3]}]")
    
    print("\n  --- Monthly Summary (avg expected_sales) ---")
    cur.execute("""
        SELECT TO_CHAR(TO_DATE(month::text, 'MM'), 'Mon') AS mon, 
               ROUND(AVG(expected_sales)::numeric, 1) AS avg_expected,
               confidence
        FROM daily_forecast 
        WHERE sku = %s AND EXTRACT(YEAR FROM forecast_date) = EXTRACT(YEAR FROM CURRENT_DATE)
        GROUP BY month, confidence
        ORDER BY month
    """, (sku,))
    for r in cur.fetchall():
        marker = " <<< PEAK" if float(r[1]) >= 7.0 else " <<< LOW" if float(r[1]) <= 4.5 else ""
        print(f"    {r[0]}: {r[1]} avg/day  [{r[2]}]{marker}")


def main():
    parser = argparse.ArgumentParser(description='Populate daily_forecast from seasonal_pattern')
    parser.add_argument('--sku', default='500101', help='Product SKU (default: 500101)')
    parser.add_argument('--store', default='70012004', help='Store ID (default: 4031)')
    parser.add_argument('--years', nargs='+', type=int, default=[2025, 2026],
                        help='Years to generate forecast for (default: 2025 2026)')
    args = parser.parse_args()

    print("=" * 55)
    print("  DAILY FORECAST GENERATOR")
    print("=" * 55)
    print(f"  SKU: {args.sku}  |  Store: {args.store}  |  Years: {args.years}")

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    pattern = load_seasonal_pattern(cur, args.sku, args.store)
    if not pattern:
        cur.close()
        conn.close()
        sys.exit(1)

    total = generate_forecast(cur, args.sku, args.store, pattern, args.years)
    conn.commit()

    print(f"\n  Total: {total} daily forecast rows generated")

    show_sample(cur, args.sku)

    cur.close()
    conn.close()
    print("\n  Done.")


if __name__ == "__main__":
    main()
