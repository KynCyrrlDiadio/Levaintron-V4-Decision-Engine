#!/usr/bin/env python3
"""READ-ONLY preview of what build_forecast_from_sales would write, given the
rows currently in daily_sales_log, diffed against the stored multiplier tables.
Nothing is written. Use it after entering sheets and before running the builder.

    python -m Application_env.ai_orchestrator.tools.preview_builder_impact [--sku 500101 ...] [--store 70012004] [--since 2026-11-11] [--all]

--since DATE   rows with created_at >= DATE count as "new": shows per-month new
               days, year-over-year avg/day vs the same month a year earlier, and
               forecast-vs-actual against daily_forecast for those dates.
--all          print every month, not just the ones that move.
"""
import argparse, contextlib, io, sys
from collections import defaultdict
from datetime import date

import psycopg2

from ._db import db_url
from .. import build_forecast_from_sales as bf

MONTHS = bf.MONTH_NAMES
DOW = bf.DAY_ABBR


def preview_sku(cur, sku, store, since, show_all):
    with contextlib.redirect_stdout(io.StringIO()):
        res = bf.compute_seasonal_pattern(cur, sku, store)
    if not res:
        print(f"\n{sku}: no sales rows"); return
    _, overall_avg, month_sales, dow_sales, month_mults, dow_mults = res
    cur.execute("SELECT sale_date, pieces_sold, month FROM daily_sales_log WHERE sku=%s AND store_id=%s ORDER BY sale_date", (sku, store))
    rows = cur.fetchall()
    wom, wom_src = bf.compute_wom_from_rows(rows)

    cur.execute("SELECT month, multiplier, source FROM product_monthly_multipliers WHERE sku=%s AND store_id=%s", (sku, store))
    old_m = {m: (float(x), s) for m, x, s in cur.fetchall()}
    cur.execute("SELECT day_of_week, multiplier FROM product_dow_multipliers WHERE sku=%s AND store_id=%s", (sku, store))
    old_d = {int(d): float(x) for d, x in cur.fetchall()}
    cur.execute("SELECT month, week, multiplier, source FROM product_wom_multipliers WHERE sku=%s AND store_id=%s", (sku, store))
    old_w = {(m, w): (float(x), s) for m, w, x, s in cur.fetchall()}

    new_days = defaultdict(int); new_by_month = defaultdict(list)
    if since:
        cur.execute("SELECT sale_date, pieces_sold FROM daily_sales_log WHERE sku=%s AND store_id=%s AND created_at >= %s", (sku, store, since))
        for d, p in cur.fetchall():
            new_days[(d.year, d.month)] += 1; new_by_month[(d.year, d.month)].append(p)

    print(f"\n=== {sku}  base avg {overall_avg:.2f}/day over {len(rows)} days" + (f", {sum(new_days.values())} new rows since {since}" if since else ""))
    print(f"  {'month':<5} {'days':>4} {'new':>4}  {'monthly old->new':<20} {'WOM W1..W4 old -> new':<48} src")
    moved = 0
    for m in range(1, 13):
        days = len(month_sales.get(m, []))
        nd = sum(v for (y, mm), v in new_days.items() if mm == m)
        om = old_m.get(m, (None, '-'))[0]; nm = month_mults[m]
        ow = [old_w.get((m, w), (None, '-'))[0] for w in range(1, 5)]; nw = [wom[m][w] for w in range(1, 5)]
        m_changed = om is None or abs(om - nm) >= 0.005
        w_changed = any(o is None or abs(o - n) >= 0.005 for o, n in zip(ow, nw))
        if not (show_all or m_changed or w_changed):
            continue
        moved += m_changed or w_changed
        fm = lambda v: '  -- ' if v is None else f"{v:5.2f}"
        flag = ' *' if m_changed else '  '
        wflag = ' *' if w_changed else '  '
        print(f"  {MONTHS[m]:<5} {days:>4} {nd:>4}  {fm(om)} -> {nm:5.2f}{flag}       "
              f"{' '.join(fm(v) for v in ow)} -> {' '.join(f'{v:5.2f}' for v in nw)}{wflag}  {old_w.get((m,1),(None,'-'))[1]}->{wom_src[m]}")
    d_changes = [(DOW[i], old_d.get(i), dow_mults[DOW[i]]) for i in range(7) if old_d.get(i) is None or abs(old_d[i] - dow_mults[DOW[i]]) >= 0.005]
    if d_changes:
        print("  DOW:  " + "  ".join(f"{n} {o if o is not None else '--'}->{v:.2f}" for n, o, v in d_changes))
    if not moved and not d_changes:
        print("  no multiplier changes")

    if since and new_by_month:
        print("  new data vs history / forecast:")
        for (y, m), vals in sorted(new_by_month.items()):
            avg = sum(vals) / len(vals)
            cur.execute("SELECT AVG(pieces_sold), COUNT(*) FROM daily_sales_log WHERE sku=%s AND store_id=%s AND year=%s AND month=%s", (sku, store, y - 1, m))
            pavg, pn = cur.fetchone()
            cur.execute("""SELECT SUM(f.expected_sales), SUM(s.pieces_sold) FROM daily_sales_log s
                           JOIN daily_forecast f ON f.sku=s.sku AND f.store_id=s.store_id AND f.forecast_date=s.sale_date
                           WHERE s.sku=%s AND s.store_id=%s AND s.created_at >= %s AND s.year=%s AND s.month=%s""", (sku, store, since, y, m))
            fsum, asum = cur.fetchone()
            yoy = f"{avg/float(pavg):.2f}x vs {MONTHS[m]} {y-1} ({float(pavg):.2f}/day, {pn}d)" if pavg else f"no {MONTHS[m]} {y-1} data"
            fva = f"actual {int(asum)} vs forecast {float(fsum):.1f} = {float(asum)/float(fsum):.2f}x" if fsum else "no forecast rows"
            print(f"    {MONTHS[m]} {y}: {len(vals)}d avg {avg:.2f}/day  | YoY {yoy}  | {fva}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sku", nargs="*")
    ap.add_argument("--store", default="70012004")
    ap.add_argument("--since", help="created_at cutoff for 'new' rows, e.g. 2026-11-11")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    conn = psycopg2.connect(db_url()); cur = conn.cursor()
    skus = a.sku
    if not skus:
        cur.execute("SELECT DISTINCT sku FROM daily_sales_log WHERE store_id=%s ORDER BY sku", (a.store,))
        skus = [r[0] for r in cur.fetchall()]
    print(f"READ-ONLY preview, store {a.store}, {len(skus)} SKUs. '*' = would change (>=0.005). Nothing is written.")
    for sku in skus:
        preview_sku(cur, sku, a.store, a.since, a.all)
    conn.rollback(); conn.close()


if __name__ == "__main__":
    sys.exit(main())
