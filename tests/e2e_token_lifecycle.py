#!/usr/bin/env python3
"""
End-to-end token lifecycle test: dashboard API -> PostgreSQL -> Python readers.

Drives the real Express routes (control.tsx's Add / Cancel / Returns panels) and
then reads the SAME rows through ReturnsInvoiceParser, MLPInventoryBridge and the
pipeline's token-sync functions. Pins the invariants that were broken until
2026-09-17:

  * 'cancelled' tokens are excluded from every "delivered" reader (FIFO seed,
    return-rate denominators in bridge / parser / routes, tracker totals)
  * dedup guards (get_tokens_by_batch / get_tokens_by_arrival_date) STILL see
    cancelled rows, so a pipeline resync cannot resurrect a cancelled batch
  * HUB sync and verified-order creation dedup on arrival DATE, so a
    dashboard MANUAL-ADD for today is never double-counted
  * the parser self-heals a product_tokens CHECK constraint that predates
    'cancelled'

NEVER run against production. Needs a throwaway DB + a dashboard pointed at it:

  initdb -D /tmp/pgdata && pg_ctl -D /tmp/pgdata -o "-p 5433 -k /tmp" start
  createdb -h 127.0.0.1 -p 5433 levaintron_demo
  psql -h 127.0.0.1 -p 5433 levaintron_demo -f deploy/postgres_full_schema.sql
  psql ... -c "INSERT INTO products (product_id,product_name,shelf_life_days) VALUES ('500101','Mock up White 570G',16)"
  (cd dashboard && DEMO_DATABASE_URL=postgresql://$USER@127.0.0.1:5433/levaintron_demo PORT=5055 \
        PIPELINE_API_TOKEN=e2etoken NODE_ENV=development npx tsx server/index.ts &)
  E2E_DATABASE_URL=postgresql://$USER@127.0.0.1:5433/levaintron_demo E2E_API=http://127.0.0.1:5055 \
        levaintron/bin/python3 tests/e2e_token_lifecycle.py

The test SKU must exist in the bridge's product config (500101 does); the DB is
wiped for that SKU at the start of every run.
"""
import os, sys, json, urllib.request, subprocess
from datetime import date, timedelta
from urllib.parse import urlparse
os.environ['DEMO_DATABASE_URL'] = os.environ.get('E2E_DATABASE_URL', 'postgresql://demo@127.0.0.1:5433/levaintron_demo')
if 'levaintron_demo' not in os.environ['DEMO_DATABASE_URL'] or ':5432/' in os.environ['DEMO_DATABASE_URL']:
    sys.exit("refusing to run: E2E_DATABASE_URL must point at a throwaway DB on a non-default port")
_u = urlparse(os.environ['DEMO_DATABASE_URL'])
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
API = os.environ.get('E2E_API', 'http://127.0.0.1:5055'); TOK = os.environ.get('E2E_TOKEN', 'e2etoken'); SKU = os.environ.get('E2E_SKU', '500101')
today = date.today(); dA = str(today - timedelta(days=6)); dB = str(today - timedelta(days=2))
results = []
def check(name, expected, actual):
    ok = expected == actual
    results.append(ok); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: expected={expected!r} actual={actual!r}")
def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {TOK}'},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')
def sql(q):
    return subprocess.run(['psql','-h',_u.hostname,'-p',str(_u.port),'-U',_u.username,'-d',_u.path.lstrip('/'),'-Atc',q],capture_output=True,text=True).stdout.strip()

# ---- reset test SKU ----
sql(f"DELETE FROM product_tokens WHERE product_id='{SKU}'; DELETE FROM returns_invoices WHERE product_id='{SKU}' OR invoice_id LIKE 'E2E-%'; DELETE FROM token_returns_log WHERE product_id='{SKU}'; DELETE FROM token_sales_log WHERE product_id='{SKU}';")

print("\n=== PHASE 1: dashboard API writes (control.tsx -> routes.ts -> Postgres) ===")
s, a = api('POST', '/api/inventory/batches/add', {'productId': SKU, 'arrivalDate': dA, 'quantity': 30})
check('add batch A status', 200, s); check('add batch A added', 30, a.get('added'))
check('add batch A expiry = arrival+16', str(date.fromisoformat(dA) + timedelta(days=16)), a.get('expiration_date'))
batchA = a.get('batch_id')
s, b = api('POST', '/api/inventory/batches/add', {'productId': SKU, 'arrivalDate': dB, 'quantity': 20})
check('add batch B added', 20, b.get('added')); batchB = b.get('batch_id')
print(f"  batch ids: A={batchA} B={batchB}")
s, f = api('POST', '/api/inventory/batches/add', {'productId': SKU, 'arrivalDate': str(today + timedelta(days=1)), 'quantity': 5})
check('add future arrival rejected', 400, s)

s, r = api('POST', '/api/returns/process', {'productId': SKU, 'unitsReturned': 5, 'invoiceId': 'E2E-INV-1', 'forceDay': True})
check('return 5 via API status', 200, s); check('return tokensUpdated', 5, r.get('tokensUpdated'))
check('returned tokens came from oldest batch A (FIFO)', '5', sql(f"select count(*) from product_tokens where product_id='{SKU}' and status='returned' and batch_id='{batchA}'"))

s, lst = api('GET', f'/api/inventory/batches?product_id={SKU}')
bB = next(x for x in lst['batches'] if x['batch_id'] == batchB)
print(f"  API arrival_date wire format for cancel: {bB['arrival_date']!r}")
s, c = api('POST', '/api/inventory/batches/cancel', {'productId': SKU, 'batchId': batchB, 'arrivalDate': bB['arrival_date']})
check('cancel batch B status', 200, s); check('cancel batch B count', 20, c.get('cancelled'))
s, lst = api('GET', f'/api/inventory/batches?product_id={SKU}')
bB = next(x for x in lst['batches'] if x['batch_id'] == batchB)
check('batches list: B.cancelled', 20, bB['cancelled']); check('batches list: B.in_stock', 0, bB['in_stock'])
check('DB: cancelled rows carry updated_at bump', '20', sql(f"select count(*) from product_tokens where product_id='{SKU}' and status='cancelled' and updated_at > created_at"))

s, t = api('GET', f'/api/inventory/tokens?product_id={SKU}')
check('/api/inventory/tokens in_stock', 25, t.get('in_stock')); check('/api/inventory/tokens exposes cancelled', 20, t.get('cancelled'))
s, rs = api('GET', f'/api/returns/summary?product_id={SKU}')
check('/api/returns/summary totalDelivered30d excludes cancelled', 30, rs.get('totalDelivered30d'))
check('/api/returns/summary returnRate30d = 5/30', 16.67, rs.get('returnRate30d'))
s, ts = api('GET', '/api/tracker/summary')
row = next((x for x in ts if x.get('product_id') == SKU), {}) if isinstance(ts, list) else {}
check('/api/tracker/summary total_tokens excludes cancelled', 30, int(row.get('total_tokens', -1)))

print("\n=== PHASE 2: Python readers on the same rows (returns parser + MLP bridge) ===")
from Application_env.ai_orchestrator.returns_invoice_parser import ReturnsInvoiceParser
p = ReturnsInvoiceParser(store_id='70012004', enforce_return_days=False)
summ = p.get_inventory_summary(SKU)
check('parser summary in_stock', 25, summ.get('in_stock')); check('parser summary exposes cancelled', 20, summ.get('cancelled'))
check('parser return_rate_14d = 5/30', 16.67, summ.get('return_rate_14d'))
check('parser get_tokens_by_batch(B) still sees cancelled rows (dedup invariant)', 20, len(p.get_tokens_by_batch(SKU, batchB)))
check('parser get_tokens_by_arrival_date(dB) still sees cancelled rows', 20, len(p.get_tokens_by_arrival_date(SKU, dB)))

from Application_env.ai_orchestrator.mlp_inventory_bridge import MLPInventoryBridge
br = MLPInventoryBridge(store_id='70012004', lite_mode=True)
inv = br.get_inferred_inventory(SKU)
check('bridge FIFO seed total_tokens excludes cancelled', 30, inv['burn_info'].get('total_tokens'))
check('bridge FIFO num_batches (cancelled-only batch dropped)', 1, inv['burn_info'].get('num_batches'))
check('bridge estimated_inventory <= 30', True, inv['estimated_inventory'] <= 30)
check('bridge active_tokens (db_raw_count)', 25, inv['active_tokens'])
sr = br.get_inferred_sales_rate(SKU, 14)
check('bridge sales-rate total_delivered excludes cancelled', 30, sr['total_delivered'])
check('bridge return_rate_pct = 5/30', 16.7, sr['return_rate_pct'])

print("\n=== PHASE 3: pipeline token sync vs manual-add collision (today) ===")
sql(f"DELETE FROM product_tokens WHERE product_id='{SKU}' AND arrival_date=current_date")
s, m = api('POST', '/api/inventory/batches/add', {'productId': SKU, 'arrivalDate': str(today), 'quantity': 10})
check('manual add today', 10, m.get('added'))
try:
    import logging; logging.basicConfig(level=logging.INFO, format='    %(message)s')
    from tests.run_pipeline_autonomous import sync_delivery_tokens_from_hub, create_delivery_tokens_for_verified_orders
    import tests.run_pipeline_autonomous as rp
    rp.token_parser = p
    n = sync_delivery_tokens_from_hub(SKU, [{'date': str(today), 'total_delivered': 10}])
    check('HUB sync after manual add for same day creates 0 new tokens', 0, n)
    check('DB today tokens after sync', '10', sql(f"select count(*) from product_tokens where product_id='{SKU}' and arrival_date=current_date"))
    n2 = sync_delivery_tokens_from_hub(SKU, [{'date': str(today), 'total_delivered': 10}])
    check('HUB sync idempotent on rerun', 0, n2)
    # cancelled batch must not resurrect
    s, _ = api('POST', '/api/inventory/batches/cancel', {'productId': SKU, 'batchId': m.get('batch_id'), 'arrivalDate': str(today)})
    n3 = sync_delivery_tokens_from_hub(SKU, [{'date': str(today), 'total_delivered': 10}])
    check('HUB sync does not resurrect a cancelled batch', 0, n3)
    v = create_delivery_tokens_for_verified_orders([{'verified': True, 'final_decision': 8, 'delivery_date': str(today), 'product_id': SKU}])
    check('verified-order token creation skips when day already has tokens', 0, v)
    check('all batch ids follow a known prefix', '0', sql(f"select count(*) from product_tokens where product_id='{SKU}' and batch_id !~ '^(HUB-DELIVERED|HUB-BIWEEKLY|MANUAL-ADD)-'"))
except Exception as e:
    print(f"  [SKIP] pipeline import failed: {type(e).__name__}: {e}"); results.append(False)

print("\n=== PHASE 4: CHECK constraint self-heal on a pre-'cancelled' DB ===")
sql("DELETE FROM product_tokens WHERE status='cancelled'")  # a 4-value CHECK cannot be added while cancelled rows exist
sql("ALTER TABLE product_tokens DROP CONSTRAINT check_status; ALTER TABLE product_tokens ADD CONSTRAINT check_status CHECK (status IN ('in_stock','sold','expired','returned'))")
check('constraint downgraded for test', False, 'cancelled' in sql("select pg_get_constraintdef(oid) from pg_constraint where conname='check_status'"))
p2 = ReturnsInvoiceParser(store_id='70012004', enforce_return_days=False)
r4 = p2.add_delivery_tokens(SKU, 1, arrival_date=dA, batch_id='E2E-HEAL')
check('add_delivery_tokens on stale-constraint DB succeeds', True, r4.get('success'))
check('constraint self-healed to include cancelled', True, 'cancelled' in sql("select pg_get_constraintdef(oid) from pg_constraint where conname='check_status'"))
check('cancelled status now accepted by healed constraint', 'UPDATE 1', subprocess.run(['psql','-h',_u.hostname,'-p',str(_u.port),'-U',_u.username,'-d',_u.path.lstrip('/'),'-c',"UPDATE product_tokens SET status='cancelled' WHERE batch_id='E2E-HEAL'"],capture_output=True,text=True).stdout.strip())
sql(f"DELETE FROM product_tokens WHERE batch_id='E2E-HEAL'")
print(f"\n=== RESULT: {sum(results)}/{len(results)} checks passed ===")
sys.exit(0 if all(results) else 1)
