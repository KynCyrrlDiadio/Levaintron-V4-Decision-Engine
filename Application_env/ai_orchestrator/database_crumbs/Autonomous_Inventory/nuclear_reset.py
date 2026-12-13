#!/usr/bin/env python3
"""
Nuclear Reset - Full or Partial Token Database Cleanup

Modes:
  1) Full Reset   - clears all 5 clearable tables at once
  2) Partial Reset - interactive per-table selection

Clearable tables:
  - product_tokens       (FIFO inventory tokens)
  - returns_invoices     (return invoice records)
  - token_sales_log      (sales/expiry log)
  - token_returns_log    (return transaction log)
  - mlp_order_log        (MLP order history)

Always preserved:
  - products             (156-product master catalog)
  - stores               (store config)
  - seasonal_pattern     (ML seasonal training data)
  - daily_forecast       (ML demand forecasts)
  - daily_sales_log      (historical sales data)
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from config import get_database, STORE_ID, STORE_NAME, USE_POSTGRESQL
from datetime import datetime

CLEARABLE_TABLES = [
    ('product_tokens', 'FIFO inventory tokens (your live stock)'),
    ('returns_invoices', 'Return invoice records'),
    ('token_sales_log', 'Sales / expiry history log'),
    ('token_returns_log', 'Return transaction log'),
    ('mlp_order_log', 'MLP order history'),
]

PRESERVED_TABLES = [
    'products',
    'stores',
    'seasonal_pattern',
    'daily_forecast',
    'daily_sales_log',
]


def W(n=70):
    return '=' * n


def w(n=70):
    return '-' * n


def get_count(db, table: str) -> int:
    try:
        db.cursor.execute(f'SELECT COUNT(*) AS c FROM {table}')
        row = db.cursor.fetchone()
        return row['c'] if row else 0
    except Exception:
        db.conn.rollback()
        return 0


def print_header(db):
    print()
    print(W())
    print('☢️  CRUMBS DATABASE RESET TOOL')
    print(f'    Store : {STORE_NAME} (ID {STORE_ID})')
    print(f'    DB    : {"PostgreSQL" if USE_POSTGRESQL else "SQLite"}')
    print(f'    Time  : {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    print(W())


def print_table_state(db, selected: list[str] | None = None):
    """
    Print current row counts.
    If selected is provided, mark those tables as targeted.
    """
    print()
    print('📊 CURRENT DATABASE STATE:')
    print(w())
    print(
        f'  {"#":<4} {"Table":<30} {"Records":>8}   {"Action":<12}  Description'
    )
    print(w())

    for i, (table, desc) in enumerate(CLEARABLE_TABLES, start=1):
        count = get_count(db, table)
        if selected is None:
            action = '❌ CLEAR'
        else:
            action = '❌ CLEAR' if table in selected else '✅ KEEP '
        print(f'  {i:<4} {table:<30} {count:>8}   {action:<12}  {desc}')

    print()
    for table in PRESERVED_TABLES:
        count = get_count(db, table)
        print(
            f'  {"":4} {table:<30} {count:>8}   {"✅ KEEP":<12}  (always preserved)'
        )

    print(w())


def choose_mode() -> str:
    print()
    print(W())
    print('  SELECT RESET MODE')
    print(w())
    print('  [1]  Full Reset    — clear ALL 5 clearable tables')
    print('  [2]  Partial Reset — choose which tables to clear')
    print('  [Q]  Quit          — exit without changes')
    print(W())
    while True:
        choice = input('\n  Enter choice [1 / 2 / Q]: ').strip().upper()
        if choice in ('1', '2', 'Q'):
            return choice
        print('  ⚠️  Please enter 1, 2, or Q.')


def choose_tables(db) -> list[str]:
    """Interactive per-table toggle. Returns list of table names to clear."""
    table_names = [t for t, _ in CLEARABLE_TABLES]
    selected = set(table_names)

    while True:
        print()
        print(W())
        print('  PARTIAL RESET — toggle tables on/off')
        print('  (enter the number to toggle; \'D\' when done; \'Q\' to quit)')
        print(w())

        for i, (table, desc) in enumerate(CLEARABLE_TABLES, start=1):
            count = get_count(db, table)
            mark = '❌ CLEAR' if table in selected else '✅ KEEP '
            print(f'  [{i}]  {mark}   {table:<30} {count:>6} records   {desc}')

        print(w())
        action_count = sum(1 for t in table_names if t in selected)
        keep_count = len(table_names) - action_count
        print(f'  Selected to clear: {action_count}   Keeping: {keep_count}')
        print(w())

        raw = input('  Toggle [1-5] / D=done / Q=quit: ').strip().upper()

        if raw == 'Q':
            return []
        if raw == 'D':
            if not selected:
                print(
                    '\n  ⚠️  Nothing selected — pick at least one table or press Q.'
                )
                continue
            return list(selected)
        if raw.isdigit():
            idx = int(raw) - 1
            if 0 <= idx < len(table_names):
                t = table_names[idx]
                if t in selected:
                    selected.remove(t)
                    print(f'  → {t} will be KEPT')
                else:
                    selected.add(t)
                    print(f'  → {t} will be CLEARED')
            else:
                print('  ⚠️  Number out of range.')
        else:
            print('  ⚠️  Unrecognized input.')


def confirm_and_execute(db, tables_to_clear: list[str], mode_label: str):
    if not tables_to_clear:
        print('\n❌ No tables selected. Nothing was deleted.')
        return

    total = sum(get_count(db, t) for t in tables_to_clear)

    print()
    print(W())
    print(f'  ⚠️  {mode_label.upper()} — FINAL CONFIRMATION')
    print(w())
    print(f'  About to permanently delete {total} records from:')
    for t in tables_to_clear:
        count = get_count(db, t)
        print(f'    ❌  {t:<30}  {count:>6} records')
    print()
    print('  This CANNOT be undone.')
    print(W())

    keyword = 'NUCLEAR RESET' if mode_label == 'Full Reset' else 'PARTIAL RESET'
    confirm = input(
        f"\n  Type '{keyword}' to proceed (anything else cancels): ").strip()

    if confirm != keyword:
        print('\n❌ Reset cancelled. Nothing was deleted.')
        return

    print(f'\n☢️  Executing {mode_label}...\n')

    db.conn.rollback()

    for table in tables_to_clear:
        try:
            db.cursor.execute(f'DELETE FROM {table}')
            deleted = db.cursor.rowcount
            print(f'  ✅ Cleared {deleted:>6} rows  ← {table}')
        except Exception as e:
            print(f'  ⚠️  Could not clear {table}: {e}')

    db.conn.commit()

    print()
    print(W())
    print(f'  ☢️  {mode_label.upper()} COMPLETE')
    print(w())
    print('  Final state:')
    for table in tables_to_clear:
        remaining = get_count(db, table)
        symbol = '✅' if remaining == 0 else '⚠️ '
        print(f'    {symbol}  {table:<30}  {remaining:>6} records remaining')
    print(w())

    print('\n🚀 NEXT STEPS:')
    print(w())
    if 'product_tokens' in tables_to_clear:
        print('  1. Re-insert product_tokens (manual SQL or HUB sync)')
    print('  2. Restart the pipeline daemon:')
    print('       sudo systemctl restart levaintron-pipeline.service')
    print('  3. Verify:')
    print('       sudo -u postgres psql -d levaintron_demo -c \\')
    print(
        '         "SELECT product_id, status, COUNT(*) FROM product_tokens GROUP BY 1,2"'
    )
    print(W())


def main():
    db = get_database()

    print_header(db)
    print_table_state(db)

    mode = choose_mode()

    if mode == 'Q':
        print('\n👋 Exiting. Nothing was changed.')
        db.close()
        return

    if mode == '1':
        tables_to_clear = [t for t, _ in CLEARABLE_TABLES]
        print_table_state(db, selected=tables_to_clear)
        confirm_and_execute(db, tables_to_clear, 'Full Reset')

    elif mode == '2':
        tables_to_clear = choose_tables(db)
        if not tables_to_clear:
            print('\n👋 Exiting. Nothing was changed.')
            db.close()
            return
        print_table_state(db, selected=tables_to_clear)
        confirm_and_execute(db, tables_to_clear, 'Partial Reset')

    db.close()


if __name__ == '__main__':
    main()
