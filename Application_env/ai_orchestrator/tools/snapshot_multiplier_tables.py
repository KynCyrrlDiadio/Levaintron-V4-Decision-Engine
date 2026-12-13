#!/usr/bin/env python3
"""Step 1 of every seasonal backfill: dump the multiplier/forecast tables + the
store's daily_sales_log to CSV before touching anything, with sha256 sums.

    python -m Application_env.ai_orchestrator.tools.snapshot_multiplier_tables [--store 70012004] [--out DIR] [--tag before]

Default out dir: data/seasonal_backfill/<YYYYMMDD>/ (repo-relative). Run it
again with --tag after once the builder has run, then diff before_* vs after_*.
"""
import argparse, hashlib, subprocess, sys
from datetime import date
from pathlib import Path

from ._db import db_url

TABLES = ["product_monthly_multipliers", "product_dow_multipliers",
          "product_wom_multipliers", "seasonal_pattern", "daily_forecast"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default="70012004")
    ap.add_argument("--out", default=None)
    ap.add_argument("--tag", default="before", help="filename prefix: before|after")
    a = ap.parse_args()
    repo = Path(__file__).resolve().parents[3]
    out = Path(a.out) if a.out else repo / "data" / "seasonal_backfill" / date.today().strftime("%Y%m%d")
    out.mkdir(parents=True, exist_ok=True)
    url = db_url()
    written = []
    for t in TABLES:
        f = out / f"{a.tag}_{t}.csv"
        subprocess.run(["psql", url, "-c", f"\\copy (select * from {t} order by 1,2,3) to '{f}' csv header"], check=True)
        written.append(f)
    f = out / f"{a.tag}_daily_sales_log_{a.store}.csv"
    subprocess.run(["psql", url, "-c",
                    f"\\copy (select * from daily_sales_log where store_id='{a.store}' order by sku, sale_date) to '{f}' csv header"],
                   check=True)
    written.append(f)
    with open(out / f"{a.tag}_checksums.sha256", "w") as sums:
        for f in written:
            h = hashlib.sha256(f.read_bytes()).hexdigest()
            n = sum(1 for _ in open(f)) - 1
            sums.write(f"{h}  {f.name}\n")
            print(f"{n:>7} rows  {f.name}")
    print(f"\nsnapshot -> {out}")


if __name__ == "__main__":
    sys.exit(main())
