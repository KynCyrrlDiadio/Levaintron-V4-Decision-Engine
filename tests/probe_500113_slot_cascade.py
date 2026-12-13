#!/usr/bin/env python3
"""
End-to-end 4-slot cascade probe for SKU 500113 (Mock up English Muffin Extra Crisp 6PK).

Drives the REAL MLPInventoryBridge.get_multi_date_decisions() — the exact code the
production pipeline runs across the week's adjustable HUB delivery slots. The only
things stubbed are the three DB-leaf reads, so we can dial scenario inputs:
    get_inferred_inventory   -> controlled current_stock
    get_inferred_sales_rate  -> controlled daily_sales_rate + return_rate_pct
    get_forecast_for_date    -> controlled season (monthly_mult) x real DOW shape

Everything else is genuine: the forward-stock projection (cumulative_ordered +
per-date pipeline arrival - consumed_by_then), per-slot get_mlp_decision (real model
weights + real _apply_safety_overrides), tray conversion.

Slots = next Thu/Fri/Mon/Tue (4 delivery days, indices 0,1,3,4). Lead time 3 days.
"""
import os, sys
from datetime import datetime, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
AO = os.path.join(HERE, '..', 'Application_env', 'ai_orchestrator')
sys.path.insert(0, os.path.abspath(AO))
os.chdir(AO)  # so relative imports inside the module resolve

from mlp_inventory_bridge import MLPInventoryBridge

PID = '500113'
bridge = MLPInventoryBridge()

# ── Scenario state (rebound per run) ───────────────────────────────────
STATE = {'stock': 0, 'actual': 5.3, 'returns': 2.0, 'season_base': 5.3, 'season_mm': 1.0}

def stub_inventory(pid):
    return {'estimated_inventory': STATE['stock'], 'expiring_soon': 0,
            'active_tokens': STATE['stock'], 'db_raw_count': STATE['stock'],
            'burn_decay_applied': 0, 'data_source': 'probe_stub'}

def stub_sales(pid, days_back=14):
    return {'daily_sales_rate': STATE['actual'], 'return_rate_pct': STATE['returns'],
            'total_sold': 0, 'total_returned': 0, 'total_delivered': 0,
            'period_days': days_back, 'data_source': 'probe_stub'}

def stub_forecast(pid, target_date):
    dow = target_date.weekday()
    dow_mult = bridge._default_dow_multiplier(dow, pid)   # real DOW shape
    expected = STATE['season_base'] * dow_mult
    return {'expected_sales': round(expected, 2),
            'monthly_multiplier': STATE['season_mm'],
            'dow_multiplier': dow_mult, 'week_multiplier': 1.0,
            'confidence': 'probe', 'source': 'probe_stub'}

bridge.get_inferred_inventory = stub_inventory
bridge.get_inferred_sales_rate = stub_sales
bridge.get_forecast_for_date = stub_forecast

# ── Build the 4 adjustable delivery slots (next Thu/Fri/Mon/Tue) ───────
def next_slots(n_days_search=14):
    today = datetime.now().date()
    slots, idx = [], 0
    d = today + timedelta(days=1)
    col = 5
    while len(slots) < 4 and (d - today).days <= n_days_search:
        if d.weekday() in (0, 1, 3, 4):  # Mon Tue Thu Fri
            slots.append({'date': d.strftime('%Y-%m-%d'),
                          'fo_value': 0, 'current_adj': 0, 'current_so': 0,
                          'column_index': col, 'offset_from_today': (d - today).days,
                          'dow': ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][d.weekday()]})
            col += 1
        d += timedelta(days=1)
    return slots

SLOTS = next_slots()

SEASONS = [
    ('WINTER mm0.65 ~3.4/day', 0.65, 3.4),
    ('NORMAL mm1.00 ~5.3/day', 1.00, 5.3),
    ('PEAK   mm1.30 ~6.9/day', 1.30, 6.9),
]

def run(label, stock, returns, locked, season):
    sname, mm, base = season
    STATE.update(stock=stock, actual=base, returns=returns, season_base=base, season_mm=mm)
    decisions = bridge.get_multi_date_decisions(PID, [dict(s) for s in SLOTS],
                                                locked_pipeline_by_date=locked)
    locked_str = ', '.join(f"{k}:{v['fo_value']}" for k, v in locked.items()) or 'none'
    print(f"\n### {label}")
    print(f"    season={sname}  start_stock={stock}  returns={returns}%  locked_pipeline={{{locked_str}}}")
    print(f"    {'slot':<14}{'du':>3}{'proj_stk':>9}{'pipe_rem':>9}{'exp':>6}{'d_eff':>7}{'raw':>5}{'FINAL':>7}{'cum':>5}  override")
    cum = 0
    for d in decisions:
        cum += d['final_decision']
        ov = d['override_reason'] or ''
        print(f"    {d['delivery_date']}({d['dow']:<3}){(d['offset_from_today'] if 'offset_from_today' in d else ''):>0}"
              f"{d.get('offset_from_today',''):>3}"
              f"{d['projected_stock_at_delivery']:>9}"
              f"{d['inputs']['pipeline_incoming']:>9}"
              f"{d['inputs']['expected_sales']:>6.1f}"
              f"{d['days_effective_inventory']:>7.1f}"
              f"{d['mlp_raw_decision']:>5}"
              f"{d['final_decision']:>7}"
              f"{cum:>5}  {ov}")
    fired = sum(1 for d in decisions if d['final_decision'] > 0)
    print(f"    => week total: {cum} units ({fired}/4 slots fired)")

print("="*100)
print(f"4-SLOT CASCADE — SKU {PID}  slots={[s['date']+'('+s['dow']+')' for s in SLOTS]}")
print("  du=days_until  proj_stk=projected on-hand at delivery (start+arrived_pipeline+cum_ordered-consumed)")
print("  pipe_rem=pipeline still inbound after this slot  d_eff=days_effective  raw=MLP pre-override")
print("="*100)

# A) Lean start, no pipeline — watch the fire-then-cancel cascade across seasons
print("\n" + "#"*100 + "\n# A) LEAN START (stock 8), NO locked pipeline, low returns — fire-then-cancel cascade\n" + "#"*100)
for season in SEASONS:
    run("A lean-start", stock=8, returns=2.0, locked={}, season=season)

# B) Healthy start + a locked tray arriving on slot 1 — should cancel
print("\n" + "#"*100 + "\n# B) HEALTHY START (stock 20) + 1 locked tray (18) arriving on first slot\n" + "#"*100)
lockedB = {SLOTS[0]['date']: {'fo_value': 18}}
for season in SEASONS:
    run("B healthy+pipeline", stock=20, returns=2.0, locked=lockedB, season=season)

# C) High returns (20%) + lean start — does stockout still force fires?
print("\n" + "#"*100 + "\n# C) HIGH RETURNS (20%) + LEAN START (stock 6), no pipeline\n" + "#"*100)
for season in SEASONS:
    run("C high-returns lean", stock=6, returns=20.0, locked={}, season=season)

# D) Overstock start (stock 35) — should cancel all
print("\n" + "#"*100 + "\n# D) OVERSTOCK START (stock 35), no pipeline, low returns\n" + "#"*100)
for season in SEASONS:
    run("D overstock", stock=35, returns=2.0, locked={}, season=season)

print("\nDONE")
