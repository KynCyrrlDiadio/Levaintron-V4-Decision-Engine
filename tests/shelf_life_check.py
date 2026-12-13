import sys
sys.path.insert(0, '.')
from Application_env.ai_orchestrator.returns_invoice_parser import ReturnsInvoiceParser

p = ReturnsInvoiceParser(store_id='70012004', enforce_return_days=False)
checks = [('500101', 16), ('500112', 30), ('500323', 90), ('500301', 20)]
for sku, expected in checks:
    r = p.add_delivery_tokens(product_id=sku, quantity=0, arrival_date='2026-05-13')
    got = r.get('expiration_date')
    ok = 'OK' if got else 'FAIL'
    print(f'{sku}: expected={expected}d expires={got}  [{ok}]')
