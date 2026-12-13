#!/usr/bin/env python3
"""Upsert a filled-in paper-report CSV into daily_sales_log.

CSV layout (from make_sales_templates):  sku,product_name,<date>,<date>,...,report_total
- Leave a date cell BLANK to skip it (projection column / not on the sheet).
- report_total = the period total printed on the sheet; a SKU whose entered
  cells do not sum to it blocks the whole load (blank cells excluded).
- Rows whose sku starts with '#' are comments (the weekday hint row).

    python -m Application_env.ai_orchestrator.tools.load_sales_csv data/seasonal_backfill/20261111/template_2026-08-20_2026-08-26.csv [--store 70012004] [--commit]

Without --commit it only validates and prints what it would write.
"""
import argparse, csv, sys
from datetime import date

import psycopg2

from ._db import db_url

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--store", default="70012004")
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args()

    rows = [r for r in csv.DictReader(open(a.csv_path, newline="")) if not r["sku"].startswith("#")]
    date_cols = [c for c in rows[0].keys() if c not in ("sku", "product_name", "report_total")]

    plan, ok = [], True
    for r in rows:
        vals = {c: r[c].strip() for c in date_cols if r[c].strip() != ""}
        if not vals:
            print(f"{r['sku']:<8} (no cells filled, skipped)"); continue
        total = sum(int(v) for v in vals.values())
        exp = r["report_total"].strip()
        status = "OK" if (exp == "" or int(exp) == total) else f"MISMATCH sheet={exp}"
        if status != "OK": ok = False
        print(f"{r['sku']:<8} {len(vals):>2} days  sum={total:<4} {status}")
        for c, v in vals.items():
            plan.append((r["sku"], r["product_name"], date.fromisoformat(c), int(v)))

    if not ok:
        sys.exit("\nTotals mismatch - nothing written. Fix the CSV and rerun.")
    print(f"\n{len(plan)} cells valid.")
    if not plan:
        sys.exit(1)
    if not a.commit:
        sys.exit("Dry run only. Add --commit to write.")

    conn = psycopg2.connect(db_url()); cur = conn.cursor()
    for sku, name, d, pieces in plan:
        cur.execute("""
            INSERT INTO daily_sales_log (store_id, sku, product_name, sale_date, day_of_week, pieces_sold, month, year)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (store_id, sku, sale_date)
            DO UPDATE SET pieces_sold = EXCLUDED.pieces_sold, product_name = EXCLUDED.product_name
        """, (a.store, sku, name, d, DAY_NAMES[d.weekday()], pieces, d.month, d.year))
    conn.commit()
    lo, hi = min(p[2] for p in plan), max(p[2] for p in plan)
    cur.execute("""SELECT sku, COUNT(*), SUM(pieces_sold) FROM daily_sales_log
                   WHERE store_id=%s AND sale_date BETWEEN %s AND %s GROUP BY sku ORDER BY sku""", (a.store, lo, hi))
    print(f"\nDB now holds for {lo}..{hi}:")
    for sku, n, s in cur.fetchall():
        print(f"  {sku:<8} {n:>2} days  sum={s}")
    print(f"\n{len(plan)} rows upserted.")


if __name__ == "__main__":
    sys.exit(main())
