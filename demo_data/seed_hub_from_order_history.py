#!/usr/bin/env python3
"""World-building for the demo: fill the mock ordering hub's grid for store
70012004 from the demo database's own order history, so the hub and the
token inventory tell the same story on day one.

  * past / today  -> what was delivered (tokens by arrival date)
  * future        -> the pipeline's most recent logged order for that date

A cell that is already inside its product's lead time goes in as COMMITTED
(locked); anything further out goes in as UNCOMMITTED (still adjustable).

This is a one-off setup step, like loading levaintron_demo.sql. The pipeline
itself never reads the hub's database — it only ever sees the rendered grid.

    python demo_data/seed_hub_from_order_history.py          # wipe + reseed
"""
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg2

DEMO_DB = os.environ.get('DEMO_DATABASE_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo')
HUB_DB = os.environ.get('MOCK_HUB_DB_URL', 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/mock_hub_v1')
STORE = '70012004'
WEEKS = 3


def hub_products():
    """id -> leadDays, read from the hub's own data.js (single source of truth)."""
    text = (Path(__file__).resolve().parent.parent / 'demo/mock-ordering-hub/data.js').read_text()
    return {m.group(1): int(m.group(2))
            for m in re.finditer(r"\{ id: '(\d+)'.*?leadDays: (\d+)", text)}


def main():
    if not HUB_DB.rsplit('/', 1)[-1].startswith('mock_hub'):
        sys.exit('refusing: MOCK_HUB_DB_URL must point at a mock_hub database')
    products = hub_products()
    today = date.today()
    week_start = today - timedelta(days=(today.weekday() + 1) % 7)      # Sunday
    window = [week_start + timedelta(days=i) for i in range(7 * WEEKS)]

    demo = psycopg2.connect(DEMO_DB)
    cur = demo.cursor()
    cur.execute("""SELECT product_id, arrival_date, count(*) FROM product_tokens
                   WHERE store_id=%s AND status <> 'cancelled' AND arrival_date BETWEEN %s AND %s
                   GROUP BY 1, 2""", (STORE, window[0], today))
    delivered = {(p, d): n for p, d, n in cur.fetchall()}
    cur.execute("""SELECT DISTINCT ON (product_id, delivery_date) product_id, delivery_date, adj_value
                   FROM mlp_order_log
                   WHERE store_id=%s AND delivery_date > %s AND delivery_date <= %s
                   ORDER BY product_id, delivery_date, created_at DESC""",
                (STORE, today.isoformat(), window[-1].isoformat()))
    planned = {(p, date.fromisoformat(d)): int(q or 0) for p, d, q in cur.fetchall()}
    demo.close()

    hub = psycopg2.connect(HUB_DB)
    h = hub.cursor()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'demo/mock-ordering-hub'))
    import serve
    h.execute(serve.SCHEMA)
    for t in ('committed_cells', 'uncommitted_cells', 'draft_cells', 'cell_events'):
        h.execute(f'DELETE FROM {t}')
    committed = uncommitted = 0
    for pid, lead in products.items():
        for d in window:
            qty = delivered.get((pid, d)) if d <= today else planned.get((pid, d))
            if not qty:
                continue
            # same rule as the hub: editable only when MORE than lead days out,
            # one day further once today's noon capture has passed
            if (d - today).days > lead + (1 if datetime.now().hour >= 12 else 0):
                h.execute("""INSERT INTO uncommitted_cells (store_id, product_id, cell_date, so, adj, fo, lock_after)
                             VALUES (%s,%s,%s,0,%s,%s,%s)""", (STORE, pid, d, qty, qty, d - timedelta(days=lead + 1)))
                uncommitted += 1
            else:
                h.execute("""INSERT INTO committed_cells (store_id, product_id, cell_date, so, adj, fo, source)
                             VALUES (%s,%s,%s,0,%s,%s,'seed')""", (STORE, pid, d, qty, qty))
                committed += 1
    hub.commit()
    print(f'hub seeded for store {STORE}: {committed} committed (locked/delivered) cells, '
          f'{uncommitted} adjustable cells, window {window[0]}..{window[-1]}')


if __name__ == '__main__':
    main()
