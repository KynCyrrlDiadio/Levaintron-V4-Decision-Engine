#!/usr/bin/env python3
"""Roll a store's rows back to a snapshot taken by snapshot_multiplier_tables.

For each table: DELETE this store's rows, COPY the CSV back in (ids included),
reset the id sequence, verify the row count matches the file. All tables in one
transaction: any mismatch rolls everything back. Other stores' rows are untouched.

    python -m Application_env.ai_orchestrator.tools.restore_snapshot data/seasonal_backfill/20261111 [--tag before] [--store 70012004]
        [--only daily_sales_log]            # just undo entered sheets (before the builder ran)
        [--commit]                          # without it: dry run, rolled back at the end

Default (no --only) restores all six: daily_sales_log + the 5 multiplier/forecast tables,
which is the full undo after the builder has run.
"""
import argparse, csv, hashlib, io, sys
from pathlib import Path

import psycopg2

from ._db import db_url

TABLES = ["daily_sales_log", "product_monthly_multipliers", "product_dow_multipliers",
          "product_wom_multipliers", "seasonal_pattern", "daily_forecast"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot_dir")
    ap.add_argument("--tag", default="before")
    ap.add_argument("--store", default="70012004")
    ap.add_argument("--only", nargs="*", choices=TABLES)
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args()
    d = Path(a.snapshot_dir)
    tables = a.only or TABLES

    sums = {}
    sumfile = d / f"{a.tag}_checksums.sha256"
    if sumfile.exists():
        for line in sumfile.read_text().splitlines():
            h, _, name = line.partition("  "); sums[name.strip()] = h

    conn = psycopg2.connect(db_url()); cur = conn.cursor()
    try:
        for t in tables:
            f = d / (f"{a.tag}_{t}_{a.store}.csv" if t == "daily_sales_log" else f"{a.tag}_{t}.csv")
            if not f.exists():
                sys.exit(f"missing {f}")
            if f.name in sums and hashlib.sha256(f.read_bytes()).hexdigest() != sums[f.name]:
                sys.exit(f"{f.name} fails its sha256 — snapshot file altered, refusing")
            with open(f, newline="") as fh:
                header = next(csv.reader(fh)); n_file = sum(1 for _ in fh)
            cur.execute(f"SELECT count(*) FROM {t} WHERE store_id = %s", (a.store,))
            n_before = cur.fetchone()[0]
            cur.execute(f"DELETE FROM {t} WHERE store_id = %s", (a.store,))
            # the dump may include other stores' rows (e.g. WOM has Co-op); load only this store's
            sidx = header.index("store_id")
            with open(f, newline="") as fh:
                rows = list(csv.reader(fh))[1:]
            buf = [r for r in rows if r and r[sidx] == a.store]
            out = io.StringIO(); w = csv.writer(out); w.writerows(buf); out.seek(0)
            cols = ",".join(header)
            cur.copy_expert(f"COPY {t} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')", out)
            cur.execute(f"SELECT count(*) FROM {t} WHERE store_id = %s", (a.store,))
            n_after = cur.fetchone()[0]
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{t}','id'), COALESCE((SELECT MAX(id) FROM {t}), 1))")
            ok = n_after == len(buf)
            print(f"{t:<28} store {a.store}: {n_before:>6} rows -> {n_after:>6} restored (file {len(buf)} for this store, {n_file} total)  {'OK' if ok else 'MISMATCH'}")
            if not ok:
                raise RuntimeError(f"{t}: restored {n_after} != {len(buf)} in file")
        if a.commit:
            conn.commit(); print("\nCOMMITTED.")
        else:
            conn.rollback(); print("\nDry run — rolled back. Add --commit to apply.")
    except Exception as e:
        conn.rollback(); sys.exit(f"\nABORTED, nothing changed: {e}")
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
