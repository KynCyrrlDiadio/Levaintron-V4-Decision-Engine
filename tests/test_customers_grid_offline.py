"""Offline regression test: CustomersGridScraper parsing + row-scoped writes against
tests/fixtures/customers_grid_fixture.html (real Market Demo row block captured from HUB
2026-10-25 + synthetic Burger Joint / GROCERY DEMO / Pantry Demo / Grand Totals rows). Needs local Chrome.

    python3 tests/test_customers_grid_offline.py
"""
import sys, os, logging, pathlib
sys.path.insert(0, os.getcwd())
logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from Application_env.ai_orchestrator.customers_grid_tools import CustomersGridScraper
from Application_env.ai_orchestrator.tray_balancer_math import STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_PANTRY_DEMO

fx = pathlib.Path(__file__).parent / "fixtures" / "customers_grid_fixture.html"
opts = Options(); opts.add_argument('--headless=new'); opts.add_argument('--no-sandbox'); opts.add_argument('--window-size=1600,2400')
drv = webdriver.Chrome(options=opts)
try:
    drv.get(fx.resolve().as_uri())
    s = CustomersGridScraper(headless=True)
    s.driver = drv; s.logged_in = True; s.on_customers_page = True
    s.prepare = lambda sku, page_size=35: True
    submits = []
    s._submit_and_confirm = lambda label='': submits.append(label) or True

    ids = s._page_store_ids()
    print('STORE IDS:', ids)
    assert '1575006' not in ids, 'parent company number leaked into store ids'
    assert ids[0] == STORE_MARKET_DEMO and STORE_PANTRY_DEMO in ids

    grid = s.read_grid('500201')
    hdr = [(h['date'].isoformat(), h['dow'], h['is_current']) for h in grid['headers']]
    print('HEADERS:', hdr)
    assert len(hdr) == 14 and grid['today_pos'] == 0 and hdr[0][0] == '2026-10-25'
    print('GRAND:', grid['grand_totals'])
    assert grid['grand_totals']['2026-10-29'] == 60
    # Past the Week 44 totals column the Grand Totals row has an extra (unclassed) day
    # column; a 1:1 index mapping would read 107 (the week total) for Nov 1 and 0 for Nov 2.
    assert grid['grand_totals']['2026-10-31'] == 11 and grid['grand_totals']['2026-11-01'] == 0
    assert grid['grand_totals']['2026-11-02'] == 34 and grid['grand_totals']['2026-11-07'] == 11, grid['grand_totals']
    assert len(grid['grand_totals']) == 14

    sob = grid['blocks'][STORE_MARKET_DEMO]
    print('MARKET DEMO:', sob['name'], 'TF', sob['tf'])
    assert sob['tf'] == 24 and sob['name'] == 'FICTIONAL MARKET DEMO 4'
    thu = sob['cells'][4]; tue = sob['cells'][2]; nov3 = sob['cells'][9]
    print('MARKET DEMO Tue27:', tue, '\nMARKET DEMO Thu29:', thu, '\nMARKET DEMO Nov3:', nov3)
    assert tue == {'so': 24, 'adj': 0, 'fo': 24, 'adjustable': False, 'locked': True, 'date': '2026-10-27', 'pos': 2}
    assert thu['adj'] == 25 and thu['fo'] == 25 and thu['adjustable'] and not thu['locked']
    assert nov3['so'] == 24 and nov3['fo'] == 24 and nov3['adjustable']
    bf = grid['blocks']['70012022']['cells'][1]
    print('EASTFIELD Mon26:', bf)
    assert bf['so'] == 12 and bf['adj'] == -12 and bf['fo'] == 0 and bf['locked']
    assert len(grid['blocks']) == 8, grid['blocks'].keys()

    # 1. Sanity-check abort: pick a lead that deliberately misses the fixture's nearest
    #    adjustable column (Thu 2026-10-29), whatever today's date is.
    from datetime import date as _date
    wrong_lead = (_date(2026, 10, 29) - _date.today()).days + 1
    r = s.balance_nearest_column('500201', dry_run=True, lead_days=wrong_lead, strict_target=True)
    print('ABORT CASE:', r.get('error'))
    assert not r['success'] and 'aborting' in r['error'] and r['target_date'] == '2026-10-29'

    # 1a. Default (grid-driven): the same calendar mismatch is only flagged — the nearest
    #     adjustable column on the grid is balanced (holiday lock shifts).
    r = s.balance_nearest_column('500201', dry_run=True, lead_days=wrong_lead)
    print('GRID-DRIVEN CASE:', r.get('target_date'), r.get('off_schedule'), r.get('error'))
    assert r['success'] and r['off_schedule'] and r['target_date'] == '2026-10-29' and r['plan']['status'] == 'ok'

    # 1b. Consistency guard: a Grand Totals value that disagrees with the visible rows while
    #     every customer is on the page (8 rows < page size 35) must abort, nothing planned.
    real_rgt = s.read_grand_totals
    s.read_grand_totals = lambda headers, totals_pos: {**real_rgt(headers, totals_pos), '2026-10-29': 22}
    r = s.balance_nearest_column('500201', dry_run=True, allow_any_nearest=True)
    print('GUARD CASE:', r.get('error'))
    assert not r['success'] and 'alignment suspect' in r['error'] and 'plan' not in r
    s.read_grand_totals = real_rgt

    # 2. Dry run with override -> plan Thu Oct 29: total 60, shortfall 12 -> Pantry Demo 6, GROCERY DEMO 6 (add path)
    r = s.balance_nearest_column('500201', dry_run=True, allow_any_nearest=True)
    p = r['plan']
    print('DRY PLAN:', p['status'], p['total_fo'], p['shortfall'], [(w['store_name'], w['delta'], w['new_adj']) for w in p['writes']], p['notes'])
    assert r['success'] and p['status'] == 'ok' and p['total_fo'] == 60 and p['shortfall'] == 12 and p['action'] == 'add'
    assert [(w['store_id'], w['delta']) for w in p['writes']] == [(STORE_PANTRY_DEMO, 6), (STORE_GROCERY_DEMO, 6)]
    assert r['grand_total_fo'] == 60 and r['summed_fo'] == 60 and not submits

    # 2b. Deferred submit: write phase leaves cells pending, one submit_pending() closes it
    r = s.balance_nearest_column('500201', dry_run=False, allow_any_nearest=True, submit=False)
    print('DEFERRED:', r['success'], r.get('written'), r.get('submitted'), r.get('pending_submit'), submits)
    assert r['success'] and r['written'] == 2 and r['submitted'] is None and r['pending_submit'] and submits == []
    assert s.submit_pending('tray balance 500201+500202') and submits == ['tray balance 500201+500202']
    submits.clear()
    # reset the two cells so the live-path check below starts from the plan's expected state
    for sid, val in ((STORE_PANTRY_DEMO, 0), (STORE_GROCERY_DEMO, 0)):
        s.write_adj_for_store('500201', sid, 4, val, s.read_grid('500201'))

    # 3. Live write against the static page (inputs accept typing; read-back via value property)
    r = s.balance_nearest_column('500201', dry_run=False, allow_any_nearest=True)
    print('LIVE:', r['success'], r.get('written'), r.get('failed'), r.get('submitted'), [(w['store_name'], w['value_written'], w['value_read_back']) for w in r['writes']])
    assert r['success'] and r['written'] == 2 and r['failed'] == 0 and submits == ['tray balance 2026-10-29']
    # Row guard: the values must have landed in the Pantry Demo and GROCERY DEMO rows only, Thursday column only
    grid2 = s.read_grid('500201')
    assert grid2['blocks'][STORE_PANTRY_DEMO]['cells'][4]['adj'] == 6
    assert grid2['blocks'][STORE_GROCERY_DEMO]['cells'][4]['adj'] == 6
    assert grid2['blocks'][STORE_MARKET_DEMO]['cells'][4]['adj'] == 25
    for sid, b in grid2['blocks'].items():
        for c in b['cells']:
            if c['pos'] != 4 and sid in (STORE_PANTRY_DEMO, STORE_GROCERY_DEMO):
                assert c['adj'] == 0 or (sid == STORE_GROCERY_DEMO and c['pos'] in (1, 2, 5)), (sid, c)
    print('\nALL OFFLINE PARSER/WRITE CHECKS PASSED')
finally:
    drv.quit()
