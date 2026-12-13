#!/usr/bin/env python3
"""
Per-product MLP kill switch.

A row in mlp_kill_switch with disabled = TRUE tells the autonomous pipeline
runner to leave that product's HUB cells alone: no MLP inference, no S.O.
zeroing, no ADJ writes. The runner still reads the grid for that product so
delivered-token sync and token maturity keep the FIFO inventory current.

The table is Python-managed (CREATE TABLE IF NOT EXISTS here, mirrored by the
dashboard route) so no `npm run db:push` is needed to deploy it. The dashboard
Control page flips rows through /api/mlp-kill-switch; this module's CLI does
the same from a shell:

    python -m Application_env.ai_orchestrator.mlp_kill_switch --list
    python -m Application_env.ai_orchestrator.mlp_kill_switch --disable 500113 --reason "promo week, ordering by hand"
    python -m Application_env.ai_orchestrator.mlp_kill_switch --enable 500113

The runner reads the table once at the start of each run, so a flip takes
effect on the next run with no daemon restart.
"""

import argparse
import logging
import sys

logger = logging.getLogger('levaintron-pipeline')

_CREATE_SQL = '''
    CREATE TABLE IF NOT EXISTS mlp_kill_switch (
        product_id VARCHAR(20) PRIMARY KEY,
        disabled BOOLEAN NOT NULL DEFAULT FALSE,
        reason TEXT,
        updated_at TIMESTAMP DEFAULT NOW()
    )
'''


def _get_db():
    from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
    return get_database()


def _ensure_table(db):
    db.cursor.execute(_CREATE_SQL)
    db.conn.commit()


def get_kill_switch_rows():
    """All rows as [{'product_id', 'disabled', 'reason', 'updated_at'}]. Raises on DB error."""
    db = _get_db()
    try:
        _ensure_table(db)
        db.cursor.execute(
            'SELECT product_id, disabled, reason, updated_at FROM mlp_kill_switch ORDER BY product_id'
        )
        return [dict(r) for r in db.cursor.fetchall()]
    finally:
        db.close()


def get_disabled_products():
    """Product IDs whose MLP is switched off, as {product_id: reason}.

    Fails OPEN: if the table cannot be read the run proceeds with every MLP
    enabled (an unreadable switch must not silently stop all ordering). The
    failure is logged at ERROR so it shows in the journal.
    """
    try:
        return {
            r['product_id']: (r.get('reason') or '')
            for r in get_kill_switch_rows() if r.get('disabled')
        }
    except Exception as e:
        logger.error(f"MLP kill switch could not be read ({type(e).__name__}: {e}) — "
                     f"treating ALL products as enabled for this run")
        return {}


def set_disabled(product_id, disabled, reason=None):
    """Upsert one product's switch. Returns the stored state."""
    product_id = str(product_id).strip()
    db = _get_db()
    try:
        _ensure_table(db)
        db.cursor.execute('''
            INSERT INTO mlp_kill_switch (product_id, disabled, reason, updated_at)
            VALUES (%s, %s, %s, NOW())
            ON CONFLICT (product_id) DO UPDATE
            SET disabled = EXCLUDED.disabled, reason = EXCLUDED.reason, updated_at = NOW()
        ''', (product_id, bool(disabled), reason))
        db.conn.commit()
        return {'product_id': product_id, 'disabled': bool(disabled), 'reason': reason}
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description='Per-product MLP kill switch')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--list', action='store_true', help='Show every switch row')
    group.add_argument('--disable', metavar='PRODUCT_ID', help='Switch the MLP OFF for a product')
    group.add_argument('--enable', metavar='PRODUCT_ID', help='Switch the MLP back ON for a product')
    parser.add_argument('--reason', default=None, help='Note stored with --disable')
    args = parser.parse_args()

    if args.list:
        rows = get_kill_switch_rows()
        if not rows:
            print('No kill-switch rows — every product MLP is enabled.')
        for r in rows:
            state = 'DISABLED' if r['disabled'] else 'enabled'
            note = f" — {r['reason']}" if r.get('reason') else ''
            print(f"  {r['product_id']}: {state}{note}  (updated {r.get('updated_at')})")
        return 0

    if args.disable:
        print(set_disabled(args.disable, True, args.reason))
    else:
        print(set_disabled(args.enable, False, None))
    return 0


if __name__ == '__main__':
    sys.exit(main())
