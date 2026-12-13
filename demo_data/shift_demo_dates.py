#!/usr/bin/env python3
"""Slide the demo database's history forward so it ends "now".

The checked-in dump is a snapshot: deliveries, sales, returns and order logs
stop on the day it was taken. Run this after loading the dump on a later date
and every dated row moves forward by a whole number of weeks (so weekdays and
delivery days stay aligned), which keeps the FIFO inventory, the token shelf
life and the ordering pipeline meaningful.

    python demo_data/shift_demo_dates.py            # shift to the current week
    python demo_data/shift_demo_dates.py --days 14  # explicit shift (multiple of 7)

Seasonal tables (monthly / week-of-month / day-of-week multipliers, the
seasonal pattern and the calendar forecast) are calendar-based and are left
alone. Demo database only.
"""
import argparse
import os
import re
import sys
from datetime import date, datetime, timedelta

import psycopg2
from psycopg2.extras import execute_values

DB = os.environ.get('DEMO_DATABASE_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo')
SKIP_TABLES = {'daily_forecast', 'seasonal_pattern', 'product_monthly_multipliers',
               'product_dow_multipliers', 'product_wom_multipliers', 'hormuz_config', 'demo_meta'}
TEXT_DATE_COLS = {('mlp_order_log', 'delivery_date')}
DATE_IN_TEXT = re.compile(r'(?<!\d)(20\d\d-[01]\d-[0-3]\d)(?!\d)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=None, help='shift by this many days (multiple of 7)')
    ap.add_argument('--db', default=DB)
    args = ap.parse_args()
    name = args.db.rsplit('/', 1)[-1].split('?')[0]
    if name not in ('levaintron_demo', 'levaintron_build'):
        sys.exit(f'refusing: {name} is not a demo database')
    conn = psycopg2.connect(args.db)
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS demo_meta (key text PRIMARY KEY, value text)")
    cur.execute("SELECT value FROM demo_meta WHERE key='history_end'")
    row = cur.fetchone()
    if row:
        end = date.fromisoformat(row[0])
    else:
        cur.execute("SELECT max(created_at)::date FROM mlp_order_log")
        end = cur.fetchone()[0]
    shift = args.days if args.days is not None else ((date.today() - end).days // 7) * 7
    if shift % 7:
        sys.exit('--days must be a multiple of 7 so weekdays stay aligned')
    if shift == 0:
        cur.execute("INSERT INTO demo_meta VALUES ('history_end', %s) ON CONFLICT (key) DO NOTHING", (end.isoformat(),))
        conn.commit()
        print(f'history already ends this week ({end}) — nothing to shift')
        return 0

    cur.execute("""SELECT table_name, column_name, data_type FROM information_schema.columns
                   WHERE table_schema='public' ORDER BY table_name, ordinal_position""")
    cols = [c for c in cur.fetchall() if c[0] not in SKIP_TABLES]
    cur.execute("SET session_replication_role = replica")
    total = 0
    for t, c, dtype in cols:
        if dtype == 'date' or dtype.startswith('timestamp'):
            # Two hops (far future, then back) so a row never lands on a date another
            # not-yet-moved row still holds — unique (store, sku, date) keys stay happy.
            far = timedelta(days=36500)
            cur.execute(f'UPDATE "{t}" SET "{c}" = "{c}" + %s WHERE "{c}" IS NOT NULL', (far + timedelta(days=shift),))
            cur.execute(f'UPDATE "{t}" SET "{c}" = "{c}" - %s WHERE "{c}" IS NOT NULL', (far,))
            total += cur.rowcount
        elif dtype in ('text', 'character varying') and ((t, c) in TEXT_DATE_COLS or c == 'batch_id'):
            # ISO dates carried inside text: delivery dates and batch ids like HUB-DELIVERED-<date>-<sku>
            cur.execute(f'SELECT DISTINCT "{c}" FROM "{t}" WHERE "{c}" ~ %s', (r'20\d\d-[01]\d-[0-3]\d',))
            pairs = []
            for (v,) in cur.fetchall():
                nv = DATE_IN_TEXT.sub(lambda m: (date.fromisoformat(m.group(1)) + timedelta(days=shift)).isoformat(), v)
                if nv != v:
                    pairs.append((v, nv))
            if pairs:
                cur.execute('CREATE TEMP TABLE _m (old text, new text) ON COMMIT DROP')
                execute_values(cur, 'INSERT INTO _m VALUES %s', pairs, page_size=5000)
                cur.execute(f'UPDATE "{t}" SET "{c}" = _m.new FROM _m WHERE "{t}"."{c}" = _m.old')
                total += cur.rowcount
                cur.execute('DROP TABLE _m')
    new_end = end + timedelta(days=shift)
    cur.execute("""INSERT INTO demo_meta VALUES ('history_end', %s)
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (new_end.isoformat(),))
    conn.commit()
    print(f'shifted {total} dated values forward by {shift} days; history now ends {new_end}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
