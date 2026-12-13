#!/usr/bin/env python3
"""
Probe: ask the MLPs directly what they order on the SAME day with varying rain.

Holds everything constant (current_stock, pipeline, season, demand) and only
varies precip_prob from 0% to 95% on a hot summer day. Shows the resulting
outdoor_score and the order class the MLP picks.
"""
import os
import sys
from pathlib import Path

import torch
import numpy as np

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'Application_env' / 'ai_orchestrator'))

from Application_env.ai_orchestrator.weather_forecast import compute_outdoor_score
from mlp_engine.mlp_model import BreadMLP

# (sku, name, order_classes, norm_inv, norm_sales, norm_pipeline, norm_returns, base_demand)
PRODUCTS = [
    ('500105', 'HB Original (hot dog buns)', [0, 7, 14, 21], 40.0, 8.0, 50.0, 20.0, 5.5),
    ('500104', 'HD Original',                 [0, 8, 16, 24, 32], 50.0, 10.0, 60.0, 20.0, 7.5),
    ('500106', 'Mock up HB',                [0, 6, 12, 18], 40.0, 8.0, 50.0, 20.0, 3.5),
    ('500108', 'Sausage Buns',                [0, 9, 18], 40.0, 8.0, 50.0, 20.0, 3.5),
]

MODEL_DIR = PROJECT_ROOT / 'Application_env' / 'ai_orchestrator' / 'models'

# Held-constant scenario:
#   - Saturday in late July (peak BBQ season)
#   - Stock low-ish: 5 units on hand, 8 units in pipeline (1 tray scheduled)
#   - Returns at low baseline 1.5%
TEMP_MAX = 26.0   # warm day, 26°C high
TEMP_MIN = 16.0   # 16°C low → avg 21 → temp_score = 0.80
DAY_OF_WEEK = 5   # Saturday
MONTHLY_MULT = 1.55  # July peak
IS_HOLIDAY = False
CURRENT_STOCK = 5
PIPELINE = 8
RETURNS_RATE = 1.5

PRECIP_LEVELS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95]
PRECIP_MM_LEVELS = [(10, 0.0, 'sunny'), (40, 0.0, 'false alarm dry'),
                    (90, 0.0, 'false alarm dry'), (90, 1.0, 'drizzle'),
                    (90, 5.0, 'rain'), (95, 10.0, 'heavy'),
                    (95, 20.0, 'downpour')]


def load_model(sku):
    p = MODEL_DIR / f'{sku}.pt'
    ckpt = torch.load(str(p), map_location='cpu', weights_only=False)
    sd = ckpt['model_state_dict'] if isinstance(ckpt, dict) and 'model_state_dict' in ckpt else ckpt
    first_w = next((sd[k] for k in sd if 'weight' in k), None)
    last_w = None
    for k in sd:
        if 'weight' in k: last_w = sd[k]
    in_size = first_w.shape[1]
    n_classes = last_w.shape[0]
    model = BreadMLP(input_size=in_size, num_classes=n_classes)
    model.load_state_dict(sd)
    model.eval()
    return model, in_size, n_classes


def main():
    print('=' * 92)
    print('  RAIN PROBE — same day, only rain varies')
    print(f'  Scenario: Saturday late July, temp 16-26°C, peak season (mult={MONTHLY_MULT})')
    print(f'  Stock={CURRENT_STOCK}, pipeline={PIPELINE}, returns_rate={RETURNS_RATE}%')
    print('=' * 92)

    for sku, name, classes, n_inv, n_sales, n_pipe, n_ret, base_demand in PRODUCTS:
        print(f'\n--- {sku} {name} | classes={classes} ---')
        try:
            model, in_size, n_classes = load_model(sku)
        except Exception as e:
            print(f'  Load failed: {e}')
            continue

        if in_size != 9:
            print(f'  Skipping — model has {in_size} inputs (not weather-aware)')
            continue

        expected_sales = base_demand * MONTHLY_MULT * 1.15  # Saturday DOW boost ~15% for BBQ
        print(f'  Expected sales today: {expected_sales:.1f} units/day')
        print(f'  {"Rain%":>6} {"mm":>6} {"Score":>6} {"Zone":<12} {"OrderQty":>9} {"Conf":>7}  desc')
        print('  ' + '-' * 80)

        baseline = None
        for precip, mm, _ in PRECIP_MM_LEVELS:
            score = compute_outdoor_score(TEMP_MAX, TEMP_MIN, precip, 3, mm)  # weathercode 3 = overcast (not snow)

            # Determine zone label
            if score < 0.15:
                zone = 'SUPPRESS'
            elif score < 0.4:
                zone = 'DEADBAND'
            elif score < 0.6:
                zone = 'BOOST'
            else:
                zone = 'WEATHER_HOT'

            features = [
                CURRENT_STOCK / n_inv,
                DAY_OF_WEEK / 6.0,
                expected_sales / n_sales,
                expected_sales / n_sales,
                MONTHLY_MULT,
                1.0 if IS_HOLIDAY else 0.0,
                PIPELINE / n_pipe,
                RETURNS_RATE / n_ret,
                score,
            ]
            with torch.no_grad():
                x = torch.tensor([features], dtype=torch.float32)
                logits = model(x)
                probs = torch.softmax(logits, dim=1)
                cls_idx = torch.argmax(probs, dim=1).item()
                conf = probs[0][cls_idx].item()

            qty = classes[cls_idx]
            if baseline is None:
                baseline = qty
                delta = ''
            else:
                delta = f'(Δ{qty - baseline:+d})'

            desc = PRECIP_MM_LEVELS[len([x for x in PRECIP_MM_LEVELS if x[0] < precip or (x[0] == precip and x[1] < mm)])-0][2] if False else ''
            label = next((d for p, m, d in PRECIP_MM_LEVELS if p == precip and m == mm), '')
            print(f'  {precip:>5}% {mm:>5.1f}mm {score:>6.3f} {zone:<12} {qty:>9d} {conf*100:>6.1f}%  {label} {delta}')


if __name__ == '__main__':
    main()
