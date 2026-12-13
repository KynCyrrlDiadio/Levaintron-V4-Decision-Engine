#!/usr/bin/env python3
"""
Decision-effectiveness probe for SKU 500113 (Mock up English Muffin Extra Crisp 6PK).

Drives the REAL trained model weights (500113.pt) and the REAL guardrail code
(MLPInventoryBridge._predict_mlp + _apply_safety_overrides) with NO database or
weather dependency. We build a tiny shim object exposing exactly the attributes
those two methods touch (device, models, _get_model, _get_config).

Tray factor 18, lead time 3 days, order_classes [0, 18] (BINARY).
Feature vector (must match build_features / data_generator_500113):
  [0] min(stock/50, 2.0)
  [1] dow/6
  [2] min(expected_sales/12, 2.0)
  [3] min(actual_sales/12, 2.0)
  [4] monthly_mult
  [5] is_holiday (0)
  [6] min(pipeline/80, 2.0)
  [7] min(return_rate/20, 2.0)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
AO = os.path.join(HERE, '..', 'Application_env', 'ai_orchestrator')
sys.path.insert(0, os.path.abspath(AO))

import torch
from mlp_inventory_bridge import MLPInventoryBridge, BreadMLPv85, PRODUCT_CONFIGS

PID = '500113'
CFG = PRODUCT_CONFIGS[PID]
NORM = CFG['norm']

# ── Load real trained weights ──────────────────────────────────────────
ckpt = torch.load(os.path.join(AO, 'models', f'{PID}.pt'),
                  map_location='cpu', weights_only=False)
sd = ckpt['model_state_dict']
model = BreadMLPv85(input_size=8, num_classes=2)
model.load_state_dict(sd)
model.eval()

# ── Shim that satisfies _predict_mlp + _apply_safety_overrides ─────────
class Shim:
    device = 'cpu'
    models = {PID: {'model': model}}
    def _get_model(self, pid): return self.models[pid]['model']
    def _get_config(self, pid): return PRODUCT_CONFIGS[pid]
shim = Shim()

def build_feats(stock, dow, expected, actual, monthly_mult, pipeline, return_rate, is_holiday=0.0):
    return [
        min(stock / NORM['inventory_max'], 2.0),
        dow / NORM['dow_max'],
        min(expected / NORM['sales_max'], 2.0),
        min(actual / NORM['sales_max'], 2.0),
        monthly_mult,
        is_holiday,
        min(pipeline / NORM['pipeline_max'], 2.0),
        min(return_rate / NORM['returns_max'], 2.0),
    ]

def decide(stock, pipeline, expected, actual, monthly_mult, return_rate, dow=1):
    feats = build_feats(stock, dow, expected, actual, monthly_mult, pipeline, return_rate)
    pred = MLPInventoryBridge._predict_mlp(shim, feats, PID)
    sales = max(expected, actual, 1.0)
    eff = stock + pipeline
    days_eff = eff / sales
    final, reason = MLPInventoryBridge._apply_safety_overrides(
        shim, pred['decision'], stock, days_eff,
        0, return_rate, pipeline, PID)
    return pred['decision'], pred['confidence'], final, reason, days_eff

def hdr(t):
    print("\n" + "="*92); print(t); print("="*92)

SEASONS = [
    ("WINTER  mult0.65 ~3.4/day", 0.65, 3.4),
    ("NORMAL  mult1.00 ~5.3/day", 1.00, 5.3),
    ("PEAK    mult1.30 ~6.9/day", 1.30, 6.9),
]

# ════════════════════════════════════════════════════════════════════════
# Q1: HIGH RETURNS + INSUFFICIENT stock+pipeline. Does stockout override returns?
# ════════════════════════════════════════════════════════════════════════
hdr("Q1  HIGH RETURNS (18%) + LOW effective stock — does it still ORDER (override returns)?")
print(f"{'season':<26}{'stock':>6}{'pipe':>6}{'days_eff':>9}{'MLP_raw':>9}{'conf':>7}{'FINAL':>7}  override")
for label, mm, dem in SEASONS:
    for stock, pipe in [(0,0),(2,0),(4,0),(8,0),(2,18),(8,18)]:
        raw, conf, final, reason, de = decide(stock, pipe, dem, dem, mm, return_rate=18.0)
        print(f"{label:<26}{stock:>6}{pipe:>6}{de:>9.1f}{raw:>9}{conf:>7.2f}{final:>7}  {reason or ''}")

# ════════════════════════════════════════════════════════════════════════
# Q2: RETURNS happening + HEALTHY stock+pipeline. Does it cut the order?
# ════════════════════════════════════════════════════════════════════════
hdr("Q2  HEALTHY effective stock + RETURNS — does it CUT the order to avoid more returns?")
print(f"{'season':<26}{'ret%':>6}{'stock':>6}{'pipe':>6}{'eff':>5}{'days_eff':>9}{'MLP_raw':>9}{'FINAL':>7}  override")
for label, mm, dem in SEASONS:
    for ret in [2.0, 8.0, 13.0, 18.0, 26.0]:
        for stock, pipe in [(20,18),(28,18),(25,0)]:
            raw, conf, final, reason, de = decide(stock, pipe, dem, dem, mm, return_rate=ret)
            print(f"{label:<26}{ret:>6.0f}{stock:>6}{pipe:>6}{stock+pipe:>5}{de:>9.1f}{raw:>9}{final:>7}  {reason or ''}")
    print("-"*92)

# ════════════════════════════════════════════════════════════════════════
# Q3: Maintained inventory band. Sweep stock to find the ORDER->CANCEL flip.
# ════════════════════════════════════════════════════════════════════════
hdr("Q3  MAINTAINED INVENTORY BAND — sweep effective stock, find ORDER(18)->CANCEL(0) boundary")
for label, mm, dem in SEASONS:
    print(f"\n--- {label}  (low-returns 2%) ---")
    print(f"{'stock':>6}{'pipe':>6}{'eff':>5}{'days_eff':>9}{'MLP_raw':>9}{'conf':>7}{'FINAL':>7}")
    for pipe in [0, 18]:
        for stock in range(0, 52, 2):
            raw, conf, final, reason, de = decide(stock, pipe, dem, dem, mm, return_rate=2.0)
            flag = "  <-- flip" if False else ""
            print(f"{stock:>6}{pipe:>6}{stock+pipe:>5}{de:>9.1f}{raw:>9}{conf:>7.2f}{final:>7}")
        print()

print("\nDONE")
