#!/usr/bin/env python3
"""
Seasonal Sales Data Entry Tool
Enter daily bread sales from paperwork into PostgreSQL.
Usage: python -m ai_orchestrator.seasonal_data_entry
"""

import calendar
import os
import sys
from datetime import date, datetime

import psycopg2

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo")

# Months offered for entry: May 2025 (first paper report) through the current month.
MONTHS_TO_ENTER = []
start_year, start_month = 2025, 5
end_year, end_month = date.today().year, date.today().month
y, m = start_year, start_month
while (y, m) <= (end_year, end_month):
    MONTHS_TO_ENTER.append((y, m))
    m += 1
    if m > 12:
        m = 1
        y += 1

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def get_db_connection():
    try:
        conn = psycopg2.connect(DB_URL)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily_sales_log (
                id SERIAL PRIMARY KEY,
                store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
                sku VARCHAR(30) NOT NULL,
                product_name VARCHAR(200) NOT NULL,
                sale_date DATE NOT NULL,
                day_of_week VARCHAR(10) NOT NULL,
                pieces_sold INTEGER NOT NULL DEFAULT 0,
                month INTEGER NOT NULL,
                year INTEGER NOT NULL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT NOW(),
                UNIQUE(store_id, sku, sale_date)
            )
        """)
        conn.commit()
        cur.close()
        return conn
    except Exception as e:
        print(f"\n  ERROR: Could not connect to database: {e}")
        print(f"  DEMO_DATABASE_URL: {DB_URL[:30]}...")
        sys.exit(1)


def get_existing_entries(conn, store_id, sku, year, month):
    cur = conn.cursor()
    cur.execute(
        "SELECT sale_date, pieces_sold FROM daily_sales_log WHERE store_id = %s AND sku = %s AND year = %s AND month = %s ORDER BY sale_date",
        (store_id, sku, year, month)
    )
    rows = cur.fetchall()
    cur.close()
    return {row[0]: row[1] for row in rows}


def save_daily_sales(conn, store_id, sku, product_name, sale_date, pieces_sold):
    day_of_week = DAY_NAMES[sale_date.weekday()]
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO daily_sales_log (store_id, sku, product_name, sale_date, day_of_week, pieces_sold, month, year)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (store_id, sku, sale_date) 
        DO UPDATE SET pieces_sold = EXCLUDED.pieces_sold, product_name = EXCLUDED.product_name
    """, (store_id, sku, product_name, sale_date, day_of_week, pieces_sold, sale_date.month, sale_date.year))
    conn.commit()
    cur.close()


def print_month_header(year, month):
    month_name = calendar.month_name[month]
    print(f"\n{'=' * 60}")
    print(f"  {month_name} {year}")
    print(f"{'=' * 60}")
    print(f"  {'Mon':>5} {'Tue':>5} {'Wed':>5} {'Thu':>5} {'Fri':>5} {'Sat':>5} {'Sun':>5}")
    print(f"  {'-' * 39}")


def print_month_calendar(year, month, existing_data=None):
    cal = calendar.monthcalendar(year, month)
    today = date.today()
    for week in cal:
        row = "  "
        for day in week:
            if day == 0:
                row += "     "
            else:
                d = date(year, month, day)
                if existing_data and d in existing_data:
                    row += f"  [{existing_data[d]:>2}]"
                elif d > today:
                    row += "   --"
                else:
                    row += f"  {day:>3}"
        print(row)


def enter_month_data(conn, store_id, sku, product_name, year, month):
    today = date.today()
    num_days = calendar.monthrange(year, month)[1]
    month_name = calendar.month_name[month]

    existing = get_existing_entries(conn, store_id, sku, year, month)

    print_month_header(year, month)
    print_month_calendar(year, month, existing)

    if existing:
        print(f"\n  [{len(existing)} days already entered shown in brackets]")

    print(f"\n  Enter sales for each day of {month_name} {year}.")
    print(f"  Type the number of pieces sold, or:")
    print(f"    ENTER = skip (keep existing / leave blank)")
    print(f"    0     = zero sales that day")
    print(f"    b     = go back to previous day")
    print(f"    q     = finish this month early")
    print(f"    r     = re-enter from a specific day")
    print()

    day = 1
    while day <= num_days:
        d = date(year, month, day)

        if d > today:
            print(f"  Day {day} ({DAY_NAMES[d.weekday()]}) is in the future, skipping rest of month.")
            break

        existing_val = existing.get(d)
        existing_str = f" [current: {existing_val}]" if existing_val is not None else ""
        prompt = f"  {month_name[:3]} {day:>2} ({DAY_NAMES[d.weekday()]}){existing_str}: "

        try:
            raw = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n  Interrupted. Data entered so far has been saved.")
            return False

        if raw.lower() == 'q':
            print(f"  Finished {month_name} early.")
            print_month_total(conn, store_id, sku, year, month)
            return True

        if raw.lower() == 'b':
            if day > 1:
                day -= 1
                print(f"  Going back to day {day}...")
            else:
                print(f"  Already at day 1.")
            continue

        if raw.lower() == 'r':
            try:
                re_day = int(input(f"  Re-enter from which day? (1-{num_days}): ").strip())
                if 1 <= re_day <= num_days:
                    day = re_day
                    print(f"  Restarting from day {day}...")
                    continue
            except ValueError:
                pass
            print("  Invalid day number.")
            continue

        if raw == '':
            day += 1
            continue

        try:
            pieces = int(raw)
            if pieces < 0:
                print("  Sales can't be negative. Try again.")
                continue
            if pieces > 100:
                confirm = input(f"  {pieces} pieces seems high. Confirm? (y/n): ").strip().lower()
                if confirm != 'y':
                    continue

            save_daily_sales(conn, store_id, sku, product_name, d, pieces)
            day += 1

        except ValueError:
            print("  Please enter a number, or q/b/r.")
            continue

    print_month_total(conn, store_id, sku, year, month)
    return True


def print_month_total(conn, store_id, sku, year, month):
    """Days entered + total for the month, to eyeball against the paper sheet."""
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(pieces_sold), 0) FROM daily_sales_log WHERE store_id = %s AND sku = %s AND year = %s AND month = %s",
        (store_id, sku, year, month),
    )
    n, total = cur.fetchone()
    cur.close()
    print(f"\n  {calendar.month_abbr[month]} {year}: {n} days in DB, total {total} pieces  <- compare with the sheet")


def show_summary(conn, store_id, sku, product_name):
    cur = conn.cursor()
    cur.execute("""
        SELECT year, month, COUNT(*) as days_entered, SUM(pieces_sold) as total_sold,
               ROUND(AVG(pieces_sold)::numeric, 1) as daily_avg,
               MAX(pieces_sold) as peak_day_sales
        FROM daily_sales_log 
        WHERE store_id = %s AND sku = %s 
        GROUP BY year, month 
        ORDER BY year, month
    """, (store_id, sku))
    rows = cur.fetchall()

    if not rows:
        print("\n  No data entered yet.")
        return

    print(f"\n{'=' * 60}")
    print(f"  SUMMARY: {product_name} ({sku})")
    print(f"{'=' * 60}")
    print(f"  {'Month':<15} {'Days':>5} {'Total':>6} {'Avg/Day':>8} {'Peak':>5}")
    print(f"  {'-' * 42}")

    total_days = 0
    total_sold = 0
    for row in rows:
        year, month, days, sold, avg, peak = row
        month_name = calendar.month_abbr[month]
        print(f"  {month_name} {year:<10} {days:>5} {sold:>6} {avg:>8} {peak:>5}")
        total_days += days
        total_sold += sold

    overall_avg = round(total_sold / total_days, 1) if total_days > 0 else 0
    print(f"  {'-' * 42}")
    print(f"  {'TOTAL':<15} {total_days:>5} {total_sold:>6} {overall_avg:>8}")

    cur.execute("""
        SELECT day_of_week, ROUND(AVG(pieces_sold)::numeric, 1) as avg_sales, SUM(pieces_sold) as total
        FROM daily_sales_log WHERE store_id = %s AND sku = %s
        GROUP BY day_of_week
        ORDER BY CASE day_of_week 
            WHEN 'Mon' THEN 1 WHEN 'Tue' THEN 2 WHEN 'Wed' THEN 3 
            WHEN 'Thu' THEN 4 WHEN 'Fri' THEN 5 WHEN 'Sat' THEN 6 WHEN 'Sun' THEN 7 
        END
    """, (store_id, sku))
    dow_rows = cur.fetchall()

    if dow_rows:
        print(f"\n  Day-of-Week Pattern:")
        print(f"  {'Day':<5} {'Avg':>6} {'Total':>6}  Bar")
        print(f"  {'-' * 35}")
        max_avg = max(float(r[1]) for r in dow_rows)
        for row in dow_rows:
            day_name, avg, total = row
            bar_len = int((float(avg) / max_avg) * 20) if max_avg > 0 else 0
            bar = '#' * bar_len
            print(f"  {day_name:<5} {avg:>6} {total:>6}  {bar}")

    cur.close()


def lookup_product(conn, search_term):
    cur = conn.cursor()
    tables_to_try = ['daily_sales_log', 'products', 'seasonal_sales_data']
    rows = []

    for table in tables_to_try:
        try:
            if table == 'products':
                cur.execute("""
                    SELECT DISTINCT product_id::text, product_name FROM products
                    WHERE product_id::text LIKE %s OR LOWER(product_name) LIKE %s
                    ORDER BY product_name LIMIT 10
                """, (f"%{search_term}%", f"%{search_term.lower()}%"))
            elif table == 'daily_sales_log':
                cur.execute("""
                    SELECT DISTINCT sku, product_name FROM daily_sales_log
                    WHERE sku LIKE %s OR LOWER(product_name) LIKE %s
                    ORDER BY product_name LIMIT 10
                """, (f"%{search_term}%", f"%{search_term.lower()}%"))
            else:
                cur.execute("""
                    SELECT DISTINCT sku, product_name FROM seasonal_sales_data
                    WHERE sku LIKE %s OR LOWER(product_name) LIKE %s
                    ORDER BY product_name LIMIT 10
                """, (f"%{search_term}%", f"%{search_term.lower()}%"))
            found = cur.fetchall()
            if found:
                rows.extend(found)
                break
        except Exception:
            conn.rollback()
            continue

    cur.close()
    seen = set()
    unique = []
    for r in rows:
        if r[0] not in seen:
            seen.add(r[0])
            unique.append(r)
    return unique[:10]


def main():
    print("=" * 60)
    print("  SEASONAL DATA ENTRY TOOL")
    print(f"  Period: May 2025 - {calendar.month_abbr[end_month]} {end_year} ({len(MONTHS_TO_ENTER)} months)")
    print("=" * 60)

    conn = get_db_connection()
    print("  Database connected.\n")

    store_id = "70012004"   # internal Market Demo id; 70012004 is the HUB number (scrapers only)

    print("  Enter product SKU or name to search:")
    search = input("  > ").strip()

    if not search:
        print("  No input. Exiting.")
        conn.close()
        return

    matches = lookup_product(conn, search)

    if matches:
        print(f"\n  Found {len(matches)} matching product(s):")
        for i, (sku, name) in enumerate(matches, 1):
            print(f"    {i}. {sku} - {name}")

        choice = input(f"\n  Select (1-{len(matches)}), or type new SKU: ").strip()
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(matches):
                sku, product_name = matches[idx]
            else:
                raise ValueError
        except ValueError:
            sku = choice
            product_name = input("  Product name: ").strip()
    else:
        print(f"  No matches found in daily_sales_log / products.")
        sku = search
        product_name = input("  Enter product name: ").strip()

    if not product_name:
        print("  No product name. Exiting.")
        conn.close()
        return

    print(f"\n  Product: {product_name}")
    print(f"  SKU:     {sku}")
    print(f"  Store:   {store_id}")

    for year, month in MONTHS_TO_ENTER:
        month_name = calendar.month_name[month]
        print(f"\n  --- Ready for {month_name} {year} ---")
        action = input(f"  Enter data for {month_name} {year}? (y/n/q): ").strip().lower()

        if action == 'q':
            print("  Stopping data entry.")
            break
        elif action != 'y':
            print(f"  Skipping {month_name} {year}.")
            continue

        if not enter_month_data(conn, store_id, sku, product_name, year, month):
            break

    show_summary(conn, store_id, sku, product_name)

    conn.close()
    print("\n  Done. All data saved to PostgreSQL.")


if __name__ == "__main__":
    main()
