#!/usr/bin/env python3
"""
Token Log Analyzer — comparative analytics for MLP-deployed products.

Runs the full analytical battery (snapshot, sales rhythm, DOW distribution,
days-on-shelf, returns by invoice, batch lifecycle, weekly/monthly burn,
Layer 2 DOW re-attribution) for every MLP product and writes:

  - One PNG per product (4-panel analysis)
  - One cross-product comparison PNG
  - A summary CSV
  - Console summary table

Read-only against postgres. Safe to run anytime.

Usage:
    python -m Application_env.ai_orchestrator.token_log_analyzer
    python -m Application_env.ai_orchestrator.token_log_analyzer --products 500101,500107
    python -m Application_env.ai_orchestrator.token_log_analyzer --output-dir /tmp/tla
    python -m Application_env.ai_orchestrator.token_log_analyzer --no-plots
    python -m Application_env.ai_orchestrator.token_log_analyzer \\
        --scp-back demo@dev-box:~/Pictures/token_analysis/

The --scp-back flag pushes all generated PNGs + CSV from this headless Beelink
server to a remote dev machine where they can be viewed. Requires Beelink to
have ssh keys authorised on the destination (one-time setup):

    # Run once on Beelink to enable passwordless scp to dev machine:
    ssh-keygen -t ed25519                       # if no key exists yet
    ssh-copy-id demo@<dev-host-or-ip>
"""

import argparse
import csv
import os
import subprocess
import sys
from datetime import datetime
from collections import defaultdict

# ---- Config ----

# The 15 MLP-deployed products on Market Demo 4031 (kept in sync with
# tests/run_pipeline_autonomous.py:DEFAULT_PRODUCTS / PIPELINE_PRODUCTS env)
MLP_PRODUCTS_DEFAULT = [
    '500101', '500107', '500102', '500103', '500104', '500105', '500116',
    '500106', '500108', '500109', '500111', '500112', '500113', '500114', '500115',
]

STORE_ID = '70012004'
DEFAULT_OUTPUT_DIR = '/tmp/token_analysis'


# ---- DB helpers ----

def get_db():
    """Return a psycopg2 connection + RealDictCursor cursor."""
    try:
        from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
    except ImportError:
        # Allow running as a top-level script from project root
        sys.path.insert(0, '.')
        from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
    return get_database()


def fetch_all(cursor, sql, params=None):
    cursor.execute(sql, params or ())
    return [dict(r) for r in cursor.fetchall()]


# ---- Queries ----

def load_product_data(db, product_ids):
    """Run all queries for the given product_ids. Returns dict keyed by product_id."""
    cur = db.cursor
    placeholders = tuple(product_ids)

    # Q1: snapshot
    snapshot = fetch_all(cur, '''
        SELECT p.product_id, p.product_name, p.shelf_life_days,
               COUNT(t.token_id) AS total_tokens,
               SUM((t.status='in_stock')::int) AS in_stock,
               SUM((t.status='sold')::int) AS sold,
               SUM((t.status='returned')::int) AS returned,
               SUM((t.status='expired')::int) AS expired,
               MIN(t.arrival_date) AS oldest_arrival,
               MAX(t.arrival_date) AS newest_arrival
        FROM products p
        LEFT JOIN product_tokens t ON t.product_id = p.product_id
        WHERE p.product_id = ANY(%s)
        GROUP BY p.product_id, p.product_name, p.shelf_life_days
    ''', (list(placeholders),))

    # Q2: log totals
    log_totals = fetch_all(cur, '''
        SELECT product_id, 'sales' AS log, COUNT(*) AS rows,
               SUM(units_sold) AS units,
               MIN(sale_date) AS earliest, MAX(sale_date) AS latest
        FROM token_sales_log WHERE product_id = ANY(%s)
        GROUP BY product_id
        UNION ALL
        SELECT product_id, 'returns', COUNT(*), SUM(units_returned),
               MIN(return_date), MAX(return_date)
        FROM token_returns_log WHERE product_id = ANY(%s)
        GROUP BY product_id
    ''', (list(placeholders), list(placeholders)))

    # Q3: daily sales last 60 days (we widen from 30 for nicer plots)
    daily = fetch_all(cur, '''
        SELECT product_id, sale_date, TO_CHAR(sale_date, 'Dy') AS dow,
               SUM(units_sold) AS units
        FROM token_sales_log
        WHERE product_id = ANY(%s)
          AND sale_date >= CURRENT_DATE - INTERVAL '60 days'
        GROUP BY product_id, sale_date
        ORDER BY product_id, sale_date
    ''', (list(placeholders),))

    # Q4: DOW aggregate
    dow_agg = fetch_all(cur, '''
        SELECT product_id, TO_CHAR(sale_date, 'Dy') AS dow,
               EXTRACT(DOW FROM sale_date)::int AS dow_num,
               SUM(units_sold) AS total_units,
               COUNT(DISTINCT sale_date) AS days_seen,
               ROUND(SUM(units_sold)::numeric / COUNT(DISTINCT sale_date), 1) AS avg_per_day
        FROM token_sales_log
        WHERE product_id = ANY(%s)
        GROUP BY product_id, TO_CHAR(sale_date, 'Dy'), EXTRACT(DOW FROM sale_date)
        ORDER BY product_id, dow_num
    ''', (list(placeholders),))

    # Q5: days_on_shelf distribution
    dos = fetch_all(cur, '''
        SELECT product_id, days_on_shelf, COUNT(*) AS rows, SUM(units_sold) AS units
        FROM token_sales_log
        WHERE product_id = ANY(%s) AND days_on_shelf IS NOT NULL
        GROUP BY product_id, days_on_shelf
        ORDER BY product_id, days_on_shelf
    ''', (list(placeholders),))

    # Q6: returns by invoice
    returns = fetch_all(cur, '''
        SELECT product_id, invoice_id, return_date,
               TO_CHAR(return_date, 'Dy') AS dow,
               SUM(units_returned) AS units,
               ROUND(AVG(days_on_shelf), 1) AS avg_dos
        FROM token_returns_log
        WHERE product_id = ANY(%s)
        GROUP BY product_id, invoice_id, return_date
        ORDER BY product_id, return_date
    ''', (list(placeholders),))

    # Q7: per-batch lifecycle
    batches = fetch_all(cur, '''
        SELECT product_id, arrival_date,
               COUNT(*) AS total_tokens,
               SUM((status='sold')::int) AS sold,
               SUM((status='returned')::int) AS returned,
               SUM((status='in_stock')::int) AS in_stock,
               SUM((status='expired')::int) AS expired
        FROM product_tokens
        WHERE product_id = ANY(%s) AND arrival_date >= CURRENT_DATE - INTERVAL '60 days'
        GROUP BY product_id, arrival_date
        ORDER BY product_id, arrival_date
    ''', (list(placeholders),))

    # Q8 + Q9: weekly + monthly
    weekly = fetch_all(cur, '''
        SELECT product_id, DATE_TRUNC('week', sale_date)::date AS week,
               SUM(units_sold) AS units
        FROM token_sales_log
        WHERE product_id = ANY(%s)
        GROUP BY product_id, DATE_TRUNC('week', sale_date)::date
        ORDER BY product_id, week
    ''', (list(placeholders),))

    monthly = fetch_all(cur, '''
        SELECT product_id, DATE_TRUNC('month', sale_date)::date AS month,
               SUM(units_sold) AS units
        FROM token_sales_log
        WHERE product_id = ANY(%s)
        GROUP BY product_id, DATE_TRUNC('month', sale_date)::date
        ORDER BY product_id, month
    ''', (list(placeholders),))

    # Q10: Layer 2 DOW re-attribution
    dow_reattr = fetch_all(cur, '''
        WITH expanded AS (
            SELECT s.product_id, s.units_sold,
                   s.units_sold::numeric / NULLIF((s.sale_date - s.arrival_date), 0) AS units_per_day,
                   generate_series(s.arrival_date, s.sale_date - 1, '1 day'::interval)::date AS d
            FROM token_sales_log s
            WHERE s.product_id = ANY(%s)
              AND s.arrival_date IS NOT NULL AND s.sale_date > s.arrival_date
        )
        SELECT product_id, TO_CHAR(d, 'Dy') AS dow,
               EXTRACT(DOW FROM d)::int AS dow_num,
               ROUND(SUM(units_per_day), 1) AS attributed_units,
               COUNT(*) AS attributed_days,
               ROUND(SUM(units_per_day)::numeric / COUNT(*), 3) AS avg_per_dow_day
        FROM expanded
        GROUP BY product_id, TO_CHAR(d, 'Dy'), EXTRACT(DOW FROM d)
        ORDER BY product_id, dow_num
    ''', (list(placeholders),))

    # Index everything by product_id
    by_product = {}
    for snap in snapshot:
        pid = snap['product_id']
        by_product[pid] = {
            'snapshot': snap,
            'log_totals': {row['log']: row for row in log_totals if row['product_id'] == pid},
            'daily': [r for r in daily if r['product_id'] == pid],
            'dow_agg': [r for r in dow_agg if r['product_id'] == pid],
            'dos': [r for r in dos if r['product_id'] == pid],
            'returns': [r for r in returns if r['product_id'] == pid],
            'batches': [r for r in batches if r['product_id'] == pid],
            'weekly': [r for r in weekly if r['product_id'] == pid],
            'monthly': [r for r in monthly if r['product_id'] == pid],
            'dow_reattr': [r for r in dow_reattr if r['product_id'] == pid],
        }
    return by_product


# ---- Plotting ----

def plot_product(pid, data, out_dir):
    """Generate a 4-panel analysis PNG for a single product."""
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.patches import Patch
    import numpy as np

    snap = data['snapshot']
    name = snap['product_name'] or pid
    shelf_life = snap['shelf_life_days']
    total = snap['total_tokens'] or 0
    in_stock = snap['in_stock'] or 0
    sold = snap['sold'] or 0
    returned = snap['returned'] or 0

    fig, axes = plt.subplots(2, 2, figsize=(16, 11))
    fig.suptitle(
        f'SKU {pid} — {name} | shelf_life={shelf_life}d\n'
        f'{total} tokens | {in_stock} in_stock, {sold} "sold", {returned} returned',
        fontsize=13, fontweight='bold'
    )

    # (0,0) Daily sweeps last 60 days
    ax = axes[0, 0]
    daily = data['daily']
    if daily:
        dates = [r['sale_date'] for r in daily]
        units = [r['units'] for r in daily]
        dows = [r['dow'] for r in daily]
        colors = ['#ff6b6b' if d in ('Sat', 'Sun') else '#4ecdc4' for d in dows]
        bars = ax.bar(dates, units, color=colors, edgecolor='black', width=0.7)
        for b, dow, u in zip(bars, dows, units):
            ax.text(b.get_x() + b.get_width()/2, b.get_height() + max(units)*0.02,
                    f'{dow}\n{u}', ha='center', fontsize=7)
        ax.legend(handles=[Patch(facecolor='#4ecdc4', label='Weekday'),
                           Patch(facecolor='#ff6b6b', label='Weekend')], loc='upper left')
    else:
        ax.text(0.5, 0.5, 'No sales data in last 60d', ha='center', va='center',
                transform=ax.transAxes, fontsize=12, color='gray')
    ax.set_title(f'Daily sweep events — last 60 days', fontweight='bold')
    ax.set_ylabel('Units swept')
    if daily:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
        ax.tick_params(axis='x', rotation=45)
    ax.grid(axis='y', alpha=0.3)

    # (0,1) DOW aggregate
    ax = axes[0, 1]
    dow_data = {r['dow_num']: r for r in data['dow_agg']}
    dow_order = [('Sun', 0), ('Mon', 1), ('Tue', 2), ('Wed', 3), ('Thu', 4), ('Fri', 5), ('Sat', 6)]
    labels = [d[0] for d in dow_order]
    vals = [float(dow_data[d[1]]['avg_per_day']) if d[1] in dow_data else 0 for d in dow_order]
    seen = [int(dow_data[d[1]]['days_seen']) if d[1] in dow_data else 0 for d in dow_order]
    bar_colors = ['#888' if s == 0 else ('#ff6b6b' if l in ('Sat', 'Sun') else '#4ecdc4')
                  for l, s in zip(labels, seen)]
    bars = ax.bar(labels, vals, color=bar_colors, edgecolor='black')
    for b, v, s in zip(bars, vals, seen):
        if v > 0:
            ax.text(b.get_x() + b.get_width()/2, b.get_height() + max(vals)*0.02 if vals else 0.5,
                    f'{s}d\n{v:.0f}', ha='center', fontsize=8)
        else:
            ax.text(b.get_x() + b.get_width()/2, max(vals)*0.05 if vals else 0.5,
                    'NO\nDATA', ha='center', fontsize=9, color='red', fontweight='bold')
    nonzero = [v for v in vals if v > 0]
    if nonzero:
        ax.axhline(y=np.mean(nonzero), color='blue', linestyle='--', alpha=0.5,
                   label=f'Mean = {np.mean(nonzero):.1f}')
        ax.legend()
    ax.set_title('Avg units swept by DOW (full history)\nMon/Fri "NO DATA" = calendar artifact',
                 fontweight='bold')
    ax.set_ylabel('Avg units per occurrence')
    ax.grid(axis='y', alpha=0.3)

    # (1,0) Days-on-shelf distribution
    ax = axes[1, 0]
    if data['dos']:
        dos_x = [str(r['days_on_shelf']) for r in data['dos']]
        dos_u = [r['units'] for r in data['dos']]
        total_u = sum(dos_u) or 1
        colors_dos = []
        for r in data['dos']:
            d = r['days_on_shelf']
            if d == shelf_life:
                colors_dos.append('#4ecdc4')  # match (new stamp)
            elif d in (12,):
                colors_dos.append('#ff6b6b')  # old 12d
            else:
                colors_dos.append('#ffd93d')  # outliers
        bars = ax.bar(dos_x, dos_u, color=colors_dos, edgecolor='black')
        for b, u in zip(bars, dos_u):
            pct = 100 * u / total_u
            ax.text(b.get_x() + b.get_width()/2, b.get_height() + max(dos_u)*0.02,
                    f'{u}\n({pct:.0f}%)', ha='center', fontsize=9, fontweight='bold')
    else:
        ax.text(0.5, 0.5, 'No days_on_shelf data', ha='center', va='center',
                transform=ax.transAxes, fontsize=12, color='gray')
    ax.set_title(f'Days-on-shelf at sweep time\n(shelf_life={shelf_life}d = correct stamp)',
                 fontweight='bold')
    ax.set_xlabel('Days on shelf when swept')
    ax.set_ylabel('Units')
    ax.grid(axis='y', alpha=0.3)

    # (1,1) Per-batch lifecycle
    ax = axes[1, 1]
    if data['batches']:
        batch_dates = [r['arrival_date'] for r in data['batches']]
        sold_arr = np.array([r['sold'] for r in data['batches']])
        ret_arr = np.array([r['returned'] for r in data['batches']])
        in_arr = np.array([r['in_stock'] for r in data['batches']])
        ax.bar(batch_dates, sold_arr, color='#4ecdc4', label='Sold', edgecolor='black', width=0.8)
        ax.bar(batch_dates, ret_arr, bottom=sold_arr, color='#ff6b6b',
               label='Returned', edgecolor='black', width=0.8)
        ax.bar(batch_dates, in_arr, bottom=sold_arr + ret_arr, color='#ffd93d',
               label='In stock', edgecolor='black', width=0.8)
        ax.legend(loc='upper left')
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
        ax.tick_params(axis='x', rotation=45)
    else:
        ax.text(0.5, 0.5, 'No batches in last 60d', ha='center', va='center',
                transform=ax.transAxes, fontsize=12, color='gray')
    ax.set_title('Per-batch lifecycle (last 60 days)', fontweight='bold')
    ax.set_ylabel('Tokens in batch')
    ax.grid(axis='y', alpha=0.3)

    plt.tight_layout()
    out_path = os.path.join(out_dir, f'{pid}_analysis.png')
    plt.savefig(out_path, dpi=100, bbox_inches='tight')
    plt.close(fig)
    return out_path


def plot_comparison(by_product, out_dir):
    """Cross-product comparison plot — 4 panels showing all products side-by-side."""
    import matplotlib.pyplot as plt
    import numpy as np

    pids = sorted(by_product.keys())
    if not pids:
        return None

    fig, axes = plt.subplots(2, 2, figsize=(18, 12))
    fig.suptitle('MLP Products — Cross-Product Comparative Analysis',
                 fontsize=14, fontweight='bold')

    # (0,0) Total sold (proxy) per product
    ax = axes[0, 0]
    sold_vals = [by_product[p]['snapshot']['sold'] or 0 for p in pids]
    in_stock_vals = [by_product[p]['snapshot']['in_stock'] or 0 for p in pids]
    ret_vals = [by_product[p]['snapshot']['returned'] or 0 for p in pids]
    x = np.arange(len(pids))
    ax.bar(x, sold_vals, label='Sold (proxy)', color='#4ecdc4', edgecolor='black')
    ax.bar(x, ret_vals, bottom=sold_vals, label='Returned', color='#ff6b6b', edgecolor='black')
    ax.bar(x, in_stock_vals,
           bottom=np.array(sold_vals) + np.array(ret_vals),
           label='In stock', color='#ffd93d', edgecolor='black')
    ax.set_xticks(x)
    ax.set_xticklabels(pids, rotation=45, ha='right', fontsize=8)
    ax.set_title('Token totals per product (sold + returned + in_stock)', fontweight='bold')
    ax.set_ylabel('Tokens')
    ax.legend()
    ax.grid(axis='y', alpha=0.3)

    # (0,1) Return rate per product (returned / (sold + returned))
    ax = axes[0, 1]
    rates = []
    for p in pids:
        s = by_product[p]['snapshot']['sold'] or 0
        r = by_product[p]['snapshot']['returned'] or 0
        rates.append(100 * r / (s + r) if (s + r) > 0 else 0)
    colors = ['#d62728' if r > 10 else '#ff7f0e' if r > 5 else '#2ca02c' for r in rates]
    bars = ax.bar(pids, rates, color=colors, edgecolor='black')
    for b, r in zip(bars, rates):
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.3,
                f'{r:.1f}%', ha='center', fontsize=8, fontweight='bold')
    ax.set_xticks(range(len(pids)))
    ax.set_xticklabels(pids, rotation=45, ha='right', fontsize=8)
    ax.set_title('Return rate by product (returned / total consumed)\nGreen ≤5%, Orange 5-10%, Red >10%',
                 fontweight='bold')
    ax.set_ylabel('Return rate (%)')
    ax.grid(axis='y', alpha=0.3)

    # (1,0) Monthly burn rate (units/day) — uses last full month if available
    ax = axes[1, 0]
    monthly_rates = []
    for p in pids:
        months = by_product[p]['monthly']
        rate = 0
        for m in months:
            mdate = m['month']
            today = datetime.now().date()
            if mdate.year == today.year and mdate.month == today.month:
                continue  # skip partial current month
            # last full month: largest non-current month
            rate = (m['units'] or 0) / 30  # approximate days
        monthly_rates.append(rate)
    bars = ax.bar(pids, monthly_rates, color='#4ecdc4', edgecolor='black')
    for b, r in zip(bars, monthly_rates):
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + max(monthly_rates)*0.02 if monthly_rates else 0.1,
                f'{r:.1f}', ha='center', fontsize=8)
    ax.set_xticks(range(len(pids)))
    ax.set_xticklabels(pids, rotation=45, ha='right', fontsize=8)
    ax.set_title('Daily burn rate (units/day) — most recent full month',
                 fontweight='bold')
    ax.set_ylabel('Units / day')
    ax.grid(axis='y', alpha=0.3)

    # (1,1) DOS distribution heatmap (products × DOS bins)
    ax = axes[1, 1]
    dos_bins = set()
    for p in pids:
        for r in by_product[p]['dos']:
            dos_bins.add(r['days_on_shelf'])
    dos_bins = sorted(dos_bins)
    if dos_bins:
        matrix = np.zeros((len(pids), len(dos_bins)))
        for i, p in enumerate(pids):
            totals = sum(r['units'] for r in by_product[p]['dos']) or 1
            for r in by_product[p]['dos']:
                j = dos_bins.index(r['days_on_shelf'])
                matrix[i, j] = 100 * r['units'] / totals
        im = ax.imshow(matrix, aspect='auto', cmap='YlOrRd', vmin=0, vmax=100)
        ax.set_xticks(range(len(dos_bins)))
        ax.set_xticklabels(dos_bins)
        ax.set_yticks(range(len(pids)))
        ax.set_yticklabels(pids, fontsize=8)
        ax.set_xlabel('Days on shelf when swept')
        ax.set_title('DOS % per product (heatmap)\nBright = most "sales" at that shelf-age',
                     fontweight='bold')
        plt.colorbar(im, ax=ax, label='% of units')
        for i in range(len(pids)):
            for j in range(len(dos_bins)):
                v = matrix[i, j]
                if v > 5:
                    ax.text(j, i, f'{v:.0f}', ha='center', va='center',
                            fontsize=7, color='black' if v < 50 else 'white')
    else:
        ax.text(0.5, 0.5, 'No DOS data', ha='center', va='center',
                transform=ax.transAxes, fontsize=12, color='gray')

    plt.tight_layout()
    out_path = os.path.join(out_dir, '_summary_comparison.png')
    plt.savefig(out_path, dpi=100, bbox_inches='tight')
    plt.close(fig)
    return out_path


# ---- Summary export ----

def export_summary_csv(by_product, out_path):
    """Write a per-product summary row to CSV."""
    pids = sorted(by_product.keys())
    fieldnames = [
        'product_id', 'product_name', 'shelf_life_days',
        'total_tokens', 'in_stock', 'sold', 'returned', 'expired',
        'return_rate_pct', 'oldest_arrival', 'newest_arrival',
        'sales_log_rows', 'sales_log_units', 'sales_first', 'sales_last',
        'returns_log_rows', 'returns_log_units',
        'last_full_month_units', 'last_full_month_rate_per_day',
    ]
    with open(out_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for pid in pids:
            snap = by_product[pid]['snapshot']
            sales = by_product[pid]['log_totals'].get('sales', {})
            returns = by_product[pid]['log_totals'].get('returns', {})
            sold = snap['sold'] or 0
            ret = snap['returned'] or 0
            today = datetime.now().date()
            last_full = None
            for m in by_product[pid]['monthly']:
                if not (m['month'].year == today.year and m['month'].month == today.month):
                    last_full = m
            row = {
                'product_id': pid,
                'product_name': snap['product_name'],
                'shelf_life_days': snap['shelf_life_days'],
                'total_tokens': snap['total_tokens'],
                'in_stock': snap['in_stock'],
                'sold': sold,
                'returned': ret,
                'expired': snap['expired'],
                'return_rate_pct': round(100 * ret / (sold + ret), 2) if (sold + ret) > 0 else 0,
                'oldest_arrival': snap['oldest_arrival'],
                'newest_arrival': snap['newest_arrival'],
                'sales_log_rows': sales.get('rows', 0),
                'sales_log_units': sales.get('units', 0),
                'sales_first': sales.get('earliest'),
                'sales_last': sales.get('latest'),
                'returns_log_rows': returns.get('rows', 0),
                'returns_log_units': returns.get('units', 0),
                'last_full_month_units': last_full['units'] if last_full else 0,
                'last_full_month_rate_per_day': round((last_full['units'] or 0) / 30, 2) if last_full else 0,
            }
            w.writerow(row)


def push_via_scp(local_dir, remote_dest, file_globs=('*.png', '*.csv')):
    """SCP generated files from local_dir to remote_dest.

    remote_dest: full scp destination spec, e.g.
        'demo@dev-box:~/Pictures/token_analysis/'
        'demo@192.168.0.10:/tmp/tla_output/'
        'myhost:/some/path/'   (uses ~/.ssh/config alias)

    Requires ssh keys configured for passwordless auth (see module docstring).
    Returns True on success, False on any failure (local files are unaffected).
    """
    import glob
    files = []
    for pattern in file_globs:
        files.extend(glob.glob(os.path.join(local_dir, pattern)))
    if not files:
        print(f'  No files matching {file_globs} in {local_dir} — nothing to push')
        return False

    if ':' not in remote_dest:
        print(f'  ERROR: --scp-back destination must be in form host:path, got: {remote_dest!r}')
        return False
    host_part, path_part = remote_dest.split(':', 1)
    path_part = path_part.rstrip('/') or '.'

    print()
    print(f'Pushing {len(files)} file(s) to {remote_dest} ...')

    # Best-effort: create remote dir first (won't crash if it already exists)
    try:
        subprocess.run(
            ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
             host_part, f'mkdir -p {path_part}'],
            check=True, timeout=15, capture_output=True, text=True
        )
    except subprocess.CalledProcessError as e:
        print(f'  WARNING: could not pre-create remote dir: {e.stderr.strip()}')
    except subprocess.TimeoutExpired:
        print(f'  WARNING: ssh mkdir timed out — proceeding anyway')
    except FileNotFoundError:
        print(f'  ERROR: ssh command not found on this host')
        return False

    cmd = ['scp', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15'] + files + [remote_dest]
    try:
        result = subprocess.run(cmd, check=True, timeout=120, capture_output=True, text=True)
        print(f'  ✓ Pushed {len(files)} file(s) successfully')
        return True
    except subprocess.CalledProcessError as e:
        print(f'  ✗ scp failed (exit {e.returncode}):')
        if e.stderr:
            for line in e.stderr.strip().splitlines():
                print(f'    {line}')
        print(f'  Hint: ensure passwordless ssh works first:')
        print(f'    ssh-copy-id {host_part}    # on this Beelink shell')
        print(f'  Local files remain in {local_dir} — you can scp manually from dev side:')
        print(f'    scp demo@<beelink>:{local_dir}/*.png /your/dest/')
        return False
    except subprocess.TimeoutExpired:
        print(f'  ✗ scp timed out after 120s')
        return False
    except FileNotFoundError:
        print(f'  ERROR: scp command not found on this host')
        return False


def print_console_summary(by_product):
    """Print a concise per-product summary table."""
    pids = sorted(by_product.keys())
    print()
    print('=' * 100)
    print(f'{"SKU":<8} {"name":<30} {"shelf":<6} {"in_stk":<7} {"sold":<6} {"ret":<5} {"ret%":<6} {"rate/d":<7}')
    print('-' * 100)
    for pid in pids:
        snap = by_product[pid]['snapshot']
        sold = snap['sold'] or 0
        ret = snap['returned'] or 0
        rate_pct = 100 * ret / (sold + ret) if (sold + ret) > 0 else 0
        today = datetime.now().date()
        last_full = None
        for m in by_product[pid]['monthly']:
            if not (m['month'].year == today.year and m['month'].month == today.month):
                last_full = m
        rate_per_day = (last_full['units'] or 0) / 30 if last_full else 0
        name = (snap['product_name'] or '')[:28]
        print(f'{pid:<8} {name:<30} {snap["shelf_life_days"]:<6} '
              f'{snap["in_stock"]:<7} {sold:<6} {ret:<5} {rate_pct:<6.2f} {rate_per_day:<7.2f}')
    print('=' * 100)


# ---- Main ----

def main():
    parser = argparse.ArgumentParser(description='Token Log Analyzer for MLP products')
    parser.add_argument('--products', type=str, default=None,
                        help='Comma-separated SKU list (default: all 15 MLP products)')
    parser.add_argument('--output-dir', type=str, default=DEFAULT_OUTPUT_DIR,
                        help=f'Output directory (default: {DEFAULT_OUTPUT_DIR})')
    parser.add_argument('--no-plots', action='store_true',
                        help='Skip matplotlib plots, only emit CSV + console summary')
    parser.add_argument('--scp-back', type=str, default=None, metavar='USER@HOST:PATH',
                        help='After generating files, scp them to this remote destination. '
                             'Useful when running on a headless server. '
                             'Requires ssh keys (see module docstring).')
    args = parser.parse_args()

    if args.products:
        product_ids = [p.strip() for p in args.products.split(',') if p.strip()]
    else:
        product_ids = MLP_PRODUCTS_DEFAULT

    os.makedirs(args.output_dir, exist_ok=True)

    print(f'Token Log Analyzer — analyzing {len(product_ids)} products')
    print(f'Output: {args.output_dir}')
    print()

    db = get_db()
    try:
        print('Loading data from postgres...')
        by_product = load_product_data(db, product_ids)
        print(f'Loaded {len(by_product)} products with data')

        # CSV summary
        csv_path = os.path.join(args.output_dir, '_summary.csv')
        export_summary_csv(by_product, csv_path)
        print(f'Wrote {csv_path}')

        # Plots
        if not args.no_plots:
            try:
                import matplotlib
                matplotlib.use('Agg')  # headless
            except ImportError:
                print('WARNING: matplotlib not installed — skipping plots')
                args.no_plots = True

        if not args.no_plots:
            for pid in sorted(by_product.keys()):
                path = plot_product(pid, by_product[pid], args.output_dir)
                print(f'  {pid} -> {path}')

            comp_path = plot_comparison(by_product, args.output_dir)
            if comp_path:
                print(f'Cross-product comparison -> {comp_path}')

        # Console summary
        print_console_summary(by_product)

        # Optional scp-back to viewing machine
        if args.scp_back:
            push_via_scp(args.output_dir, args.scp_back)
    finally:
        db.close()


if __name__ == '__main__':
    main()
