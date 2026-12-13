#!/usr/bin/env python3
"""Generate a blank paper-report entry CSV for a date range: one row per SKU,
one column per date, a weekday hint row, and a report_total column.

    python -m Application_env.ai_orchestrator.tools.make_sales_templates 2026-08-20 2026-08-26 [--store 70012004] [--out DIR]
    python -m Application_env.ai_orchestrator.tools.make_sales_templates 2025-11-01 2026-11-05 --sku 500501 --name "MOCK UP BAGELS MAPLE FRENCH TOAST 6PK"

Without --sku the SKU list comes from daily_sales_log (the known products).
Default out dir: data/seasonal_backfill/<YYYYMMDD>/.
"""
import argparse, csv, sys
from datetime import date, timedelta
from pathlib import Path

import psycopg2

from ._db import db_url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start"); ap.add_argument("end")
    ap.add_argument("--store", default="70012004")
    ap.add_argument("--sku", help="single new SKU instead of the DB list")
    ap.add_argument("--name", help="product_name for --sku")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    lo, hi = date.fromisoformat(a.start), date.fromisoformat(a.end)
    days = [lo + timedelta(d) for d in range((hi - lo).days + 1)]
    if a.sku:
        if not a.name:
            sys.exit("--name is required with --sku")
        skus = [(a.sku, a.name)]
    else:
        conn = psycopg2.connect(db_url()); cur = conn.cursor()
        cur.execute("SELECT sku, MAX(product_name) FROM daily_sales_log WHERE store_id=%s GROUP BY sku ORDER BY sku", (a.store,))
        skus = cur.fetchall(); conn.close()
    repo = Path(__file__).resolve().parents[3]
    out = Path(a.out) if a.out else repo / "data" / "seasonal_backfill" / date.today().strftime("%Y%m%d")
    out.mkdir(parents=True, exist_ok=True)
    suffix = f"_{a.sku}" if a.sku else ""
    fn = out / f"template_{lo}_{hi}{suffix}.csv"
    with open(fn, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "product_name"] + [d.isoformat() for d in days] + ["report_total"])
        w.writerow(["# weekday", ""] + [d.strftime("%a") for d in days] + [""])
        for sku, name in skus:
            w.writerow([sku, name] + [""] * len(days) + [""])
    print(f"{fn}  ({len(days)} days {days[0]:%a}->{days[-1]:%a}, {len(skus)} SKUs)")


if __name__ == "__main__":
    sys.exit(main())
