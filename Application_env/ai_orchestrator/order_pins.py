#!/usr/bin/env python3
"""
Operator order pins.

A pin says: "for this product, at this store, on this delivery date, the order
is exactly N pieces — the operator decided it" (N = 0 is a cancelled delivery).
While a pin is active no automation may change that cell:

  * the tray balancer never adds to or removes from a pinned store's cell and
    balances the route total on the remaining day-eligible filler stores
    (customers_grid_tools.balance_nearest_column -> plan_balance(pinned_stores=));
  * the MLP runner writes the pinned quantity instead of its own decision and
    credits it to the shelf, so the dates after it re-decide around it
    (run_pipeline_autonomous.load_operator_pins -> bridge.get_multi_date_decisions(pins=)).

Pins are stored under the INTERNAL store id ('70012004' = Market Demo Demoville), like
every other table. HUB customer ids are only produced for the balancer.

The table is Python-managed (CREATE TABLE IF NOT EXISTS here), so no
`npm run db:push` is needed to deploy it.

    python -m Application_env.ai_orchestrator.order_pins --list
    python -m Application_env.ai_orchestrator.order_pins --set 500101 2027-01-08 0 --reason "store asked to skip Friday"
    python -m Application_env.ai_orchestrator.order_pins --release 500101 2027-01-08
"""

import argparse
import logging
import sys
from datetime import date, datetime
from typing import Dict, List, Optional, Set

logger = logging.getLogger('levaintron-pipeline')

DEFAULT_STORE_ID = '70012004'

# Internal store id -> HUB customer id (the ids the Customers grid uses).
INTERNAL_TO_HUB_STORE: Dict[str, str] = {
    '70012004': '70012004',   # GR MARKET DEMO DEMOVILLE
}

_CREATE_SQL = '''
    CREATE TABLE IF NOT EXISTS order_pins (
        product_id VARCHAR(20) NOT NULL,
        store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
        delivery_date DATE NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity >= 0),
        active BOOLEAN NOT NULL DEFAULT TRUE,
        reason TEXT,
        source VARCHAR(30),
        created_at TIMESTAMP DEFAULT NOW(),
        updated_at TIMESTAMP DEFAULT NOW(),
        PRIMARY KEY (product_id, store_id, delivery_date)
    )
'''


def _get_db():
    from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
    return get_database()


def _ensure_table(db):
    db.cursor.execute(_CREATE_SQL)
    db.conn.commit()


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()


def get_pins(product_id: Optional[str] = None, store_id: Optional[str] = None,
             from_date=None, include_inactive: bool = False) -> List[Dict]:
    """Pin rows, oldest delivery date first. Raises on DB error.

    from_date defaults to today: a pin whose delivery date has passed is
    history, not an instruction.
    """
    start = _as_date(from_date) if from_date is not None else date.today()
    sql = ('SELECT product_id, store_id, delivery_date, quantity, active, reason, source, '
           'created_at, updated_at FROM order_pins WHERE delivery_date >= %s')
    params: list = [start]
    if not include_inactive:
        sql += ' AND active'
    if product_id is not None:
        sql += ' AND product_id = %s'
        params.append(str(product_id).strip())
    if store_id is not None:
        sql += ' AND store_id = %s'
        params.append(str(store_id).strip())
    sql += ' ORDER BY delivery_date, product_id, store_id'
    db = _get_db()
    try:
        _ensure_table(db)
        db.cursor.execute(sql, tuple(params))
        return [dict(r) for r in db.cursor.fetchall()]
    finally:
        db.close()


def pinned_hub_stores_by_date(product_id: str, from_date=None) -> Dict[date, Set[str]]:
    """{delivery_date: {HUB customer id, ...}} for a product's active pins —
    the shape the tray balancer needs. Raises on DB error (the caller decides
    how to fail)."""
    out: Dict[date, Set[str]] = {}
    for r in get_pins(product_id=product_id, from_date=from_date):
        hub_id = INTERNAL_TO_HUB_STORE.get(str(r['store_id']))
        if hub_id is None:
            logger.warning(f"order pin for unknown store {r['store_id']} "
                           f"({r['product_id']} {r['delivery_date']}) — ignored by the balancer")
            continue
        out.setdefault(_as_date(r['delivery_date']), set()).add(hub_id)
    return out


def allowed_quantities(product_id: str) -> Optional[List[int]]:
    """The product's MLP order sizes (e.g. [0, 10, 20]), or None when it has no
    MLP model. Pins are limited to these (user rule 2027-01-01: the order-size
    guardrails live in the MLP outputs, and a pin must not step outside them)."""
    from Application_env.ai_orchestrator.mlp_inventory_bridge import PRODUCT_CONFIGS
    cfg = PRODUCT_CONFIGS.get(str(product_id).strip())
    return [int(c) for c in cfg['order_classes']] if cfg else None


def set_pin(product_id: str, delivery_date, quantity: int, store_id: str = DEFAULT_STORE_ID,
            reason: Optional[str] = None, source: str = 'cli', enforce_classes: bool = True) -> Dict:
    """Create or replace the pin for one (product, store, date). Returns the stored row.

    With enforce_classes (default) the quantity must be one of the product's
    MLP order sizes; 0 (cancel) is always allowed, and a product without an MLP
    model is not checked."""
    product_id = str(product_id).strip()
    store_id = str(store_id).strip()
    day = _as_date(delivery_date)
    quantity = int(quantity)
    if quantity < 0:
        raise ValueError(f'pin quantity cannot be negative, got {quantity}')
    if store_id not in INTERNAL_TO_HUB_STORE:
        raise ValueError(f'unknown store {store_id!r} — pins are supported for {sorted(INTERNAL_TO_HUB_STORE)}')
    if day < date.today():
        raise ValueError(f'delivery date {day} is in the past')
    if enforce_classes and quantity != 0:
        allowed = allowed_quantities(product_id)
        if allowed is not None and quantity not in allowed:
            raise ValueError(f'{quantity} is not an order size for {product_id} (allowed: {allowed})')
    db = _get_db()
    try:
        _ensure_table(db)
        db.cursor.execute('''
            INSERT INTO order_pins (product_id, store_id, delivery_date, quantity, active, reason, source,
                                    created_at, updated_at)
            VALUES (%s, %s, %s, %s, TRUE, %s, %s, NOW(), NOW())
            ON CONFLICT (product_id, store_id, delivery_date) DO UPDATE
            SET quantity = EXCLUDED.quantity, active = TRUE, reason = EXCLUDED.reason,
                source = EXCLUDED.source, updated_at = NOW()
        ''', (product_id, store_id, day, quantity, reason, source))
        db.conn.commit()
        return {'product_id': product_id, 'store_id': store_id, 'delivery_date': day.isoformat(),
                'quantity': quantity, 'active': True, 'reason': reason, 'source': source}
    finally:
        db.close()


def release_pin(product_id: str, delivery_date, store_id: str = DEFAULT_STORE_ID) -> int:
    """Deactivate a pin (row kept for audit). Returns the number of pins released."""
    db = _get_db()
    try:
        _ensure_table(db)
        db.cursor.execute('''
            UPDATE order_pins SET active = FALSE, updated_at = NOW()
            WHERE product_id = %s AND store_id = %s AND delivery_date = %s AND active
        ''', (str(product_id).strip(), str(store_id).strip(), _as_date(delivery_date)))
        released = db.cursor.rowcount or 0
        db.conn.commit()
        return released
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description='Operator order pins')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--list', action='store_true', help='Show active pins from today on')
    group.add_argument('--set', nargs=3, metavar=('PRODUCT_ID', 'DATE', 'QTY'),
                       help='Pin a quantity (0 = cancel the delivery) for YYYY-MM-DD')
    group.add_argument('--release', nargs=2, metavar=('PRODUCT_ID', 'DATE'),
                       help='Release a pin; automation takes the cell back')
    parser.add_argument('--store-id', default=DEFAULT_STORE_ID)
    parser.add_argument('--reason', default=None, help='Note stored with --set')
    parser.add_argument('--all', action='store_true', help='With --list: include released pins')
    parser.add_argument('--source', default='cli', help='Who set the pin (stored with --set)')
    parser.add_argument('--any-quantity', action='store_true',
                        help='With --set: skip the MLP order-size check')
    parser.add_argument('--json', action='store_true', help='Machine-readable output (one JSON line)')
    args = parser.parse_args()

    if args.json:
        import json
        try:
            if args.list:
                out = {'pins': get_pins(include_inactive=args.all)}
            elif args.set:
                pid, day, qty = args.set
                out = {'pin': set_pin(pid, day, int(qty), store_id=args.store_id, reason=args.reason,
                                      source=args.source, enforce_classes=not args.any_quantity)}
            else:
                pid, day = args.release
                out = {'released': release_pin(pid, day, store_id=args.store_id)}
        except ValueError as e:
            out = {'error': str(e)}
        sys.stdout.write(json.dumps(out, default=str) + '\n')
        return 2 if out.get('error') else 0

    if args.list:
        pins = get_pins(include_inactive=args.all)
        if not pins:
            print('No active order pins.')
        for r in pins:
            state = '' if r['active'] else '  [released]'
            note = f" — {r['reason']}" if r.get('reason') else ''
            print(f"  {r['delivery_date']}  {r['product_id']}  store {r['store_id']}  "
                  f"qty {r['quantity']}{note}{state}")
        return 0

    try:
        if args.set:
            pid, day, qty = args.set
            print(set_pin(pid, day, int(qty), store_id=args.store_id, reason=args.reason,
                          source=args.source, enforce_classes=not args.any_quantity))
        else:
            pid, day = args.release
            n = release_pin(pid, day, store_id=args.store_id)
            print(f'released {n} pin(s) for {pid} on {day}')
    except ValueError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
