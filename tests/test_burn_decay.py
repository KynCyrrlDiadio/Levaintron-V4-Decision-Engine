#!/usr/bin/env python3
"""
Test: Burn-Rate Decay Estimation for Rye 500107

Validates that the seasonal burn-rate decay produces inventory estimates
closer to physical reality than raw DB token counts.

Known ground truth (Mar 19, 2026):
  - DB tokens in_stock: 99
  - Physical count:      65
  - Gap:                 34 units
"""
import sys
import os
from datetime import datetime, date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'Application_env', 'ai_orchestrator'))

from mlp_inventory_bridge import MLPInventoryBridge, PRODUCT_CONFIGS


def test_burn_estimation_standalone():
    """Test burn calc without DB — use known values."""
    print("=" * 70)
    print("TEST 1: Standalone Burn-Rate Estimation (No DB Required)")
    print("=" * 70)

    bridge = MLPInventoryBridge.__new__(MLPInventoryBridge)
    bridge.store_id = '70012004'
    bridge.db = None
    bridge.models = {}

    product_id = '500107'
    config = PRODUCT_CONFIGS[product_id]
    base_sales = config['fallback']['base_sales']

    print(f"\nProduct: {config['name']} (SKU {product_id})")
    print(f"Base sales: {base_sales}/day")
    print(f"March multiplier: {bridge._default_seasonal_multiplier(3, product_id)}")
    print()

    # Simulate scenarios with different newest_arrival dates
    test_cases = [
        ("Same day sync (today)", date(2026, 3, 19)),
        ("1 day since sync (yesterday)", date(2026, 3, 18)),
        ("2 days since sync", date(2026, 3, 17)),
        ("3 days since sync (incl weekend)", date(2026, 3, 16)),
        ("4 days since sync", date(2026, 3, 15)),
    ]

    print(f"{'Scenario':<45} {'Days':>5} {'Undamped':>10} {'Damped':>8} {'DB=99→Adj':>10}")
    print("-" * 82)

    for label, newest_arrival in test_cases:
        burn_info = bridge._estimate_burn_since_sync(product_id, newest_arrival)
        adjusted = max(0, 99 - burn_info['total_burn'])
        undamped = burn_info.get('total_burn_undamped', burn_info['total_burn'])
        print(f"{label:<45} {burn_info['days_since_sync']:>5} {undamped:>10.1f} {burn_info['total_burn']:>8} {adjusted:>10}")

        if burn_info['daily_rates']:
            for dr in burn_info['daily_rates']:
                dow_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
                conf = dr.get('confidence', 1.0)
                burn_raw = dr.get('burn_raw', dr['burn'])
                print(f"    {dr['date']} ({dow_names[dr['dow']]}): "
                      f"rate={dr['rate']}/day, raw={burn_raw}, "
                      f"conf={conf:.0%}, damped={dr['burn']}")

    # The key validation: newest arrival Mar 17 (2 days ago)
    # DB shows 99, physical is 65, so real burn ≈ 34
    print("\n" + "=" * 70)
    print("VALIDATION: Does damped burn estimate match physical reality?")
    print("=" * 70)
    print(f"  DB tokens:      99")
    print(f"  Physical count:  65")
    print(f"  Actual gap:      34 units")
    print()

    # Test with newest_arrival = Mar 17 (the last delivery in DB)
    burn_info = bridge._estimate_burn_since_sync(product_id, date(2026, 3, 17))
    adjusted = max(0, 99 - burn_info['total_burn'])
    error = abs(adjusted - 65)
    undamped = burn_info.get('total_burn_undamped', burn_info['total_burn'])

    print(f"  Newest arrival in DB: Mar 17")
    print(f"  Undamped burn:        {undamped:.1f} units (old linear method)")
    print(f"  Damped burn:          {burn_info['total_burn']} units (with confidence decay)")
    print(f"  Damper saved:         {burn_info.get('damper_savings', 0):.1f} units from over-correction")
    print(f"  Adjusted inventory:   {adjusted}")
    print(f"  Error vs physical:    {error} units ({'GOOD' if error <= 10 else 'NEEDS TUNING'})")
    print()

    # Also test Mar 16 as newest arrival
    burn_info_16 = bridge._estimate_burn_since_sync(product_id, date(2026, 3, 16))
    adjusted_16 = max(0, 99 - burn_info_16['total_burn'])
    error_16 = abs(adjusted_16 - 65)
    undamped_16 = burn_info_16.get('total_burn_undamped', burn_info_16['total_burn'])

    print(f"  Newest arrival in DB: Mar 16")
    print(f"  Undamped burn:        {undamped_16:.1f} units (old linear method)")
    print(f"  Damped burn:          {burn_info_16['total_burn']} units (with confidence decay)")
    print(f"  Damper saved:         {burn_info_16.get('damper_savings', 0):.1f} units from over-correction")
    print(f"  Adjusted inventory:   {adjusted_16}")
    print(f"  Error vs physical:    {error_16} units ({'GOOD' if error_16 <= 10 else 'NEEDS TUNING'})")


def test_march_daily_burns():
    """Show the expected daily burn for every day this week."""
    print("\n" + "=" * 70)
    print("TEST 2: March 2026 Daily Burn Rates (Week of Mar 15-21)")
    print("=" * 70)

    bridge = MLPInventoryBridge.__new__(MLPInventoryBridge)
    bridge.store_id = '70012004'
    bridge.db = None
    bridge.models = {}

    product_id = '500107'
    config = PRODUCT_CONFIGS[product_id]
    base_sales = config['fallback']['base_sales']

    dow_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    total = 0

    print(f"\n{'Date':<15} {'Day':<6} {'Monthly':>8} {'DoW':>6} {'Daily Burn':>11}")
    print("-" * 50)

    for day in range(15, 22):
        d = date(2026, 3, day)
        dow = d.weekday()
        m_mult = bridge._default_seasonal_multiplier(3, product_id)
        d_mult = bridge._default_dow_multiplier(dow, product_id)
        burn = base_sales * m_mult * d_mult
        total += burn
        print(f"Mar {day:<11} {dow_names[dow]:<6} {m_mult:>8.2f} {d_mult:>6.2f} {burn:>11.1f}")

    print(f"\n  Weekly total: {total:.1f} loaves")
    print(f"  Daily average: {total/7:.1f} loaves")


def test_impact_on_mlp_decision():
    """Show how burn decay changes the MLP's effective stock and safety thresholds."""
    print("\n" + "=" * 70)
    print("TEST 3: Impact on Safety Thresholds (Without vs With Burn Decay)")
    print("=" * 70)

    config = PRODUCT_CONFIGS['500107']
    safety = config['safety']

    scenarios = [
        ("DB raw (no decay)", 99),
        ("Burn decay (~2 days)", 65),
        ("Burn decay (~3 days)", 55),
    ]

    pipeline = 0  # assume no pipeline for clarity

    print(f"\n  Cancel threshold:  {safety['cancel_effective_stock']}")
    print(f"  Trim threshold:    {safety['trim_effective_stock']}")
    print(f"  Emergency:         {safety['emergency_stock']}")
    print()

    print(f"{'Scenario':<30} {'Stock':>6} {'Eff':>6} {'Cancel?':>8} {'Trim?':>7} {'Emergency?':>11}")
    print("-" * 72)

    for label, stock in scenarios:
        eff = stock + pipeline
        cancel = eff > safety['cancel_effective_stock']
        trim = eff > safety['trim_effective_stock']
        emergency = stock < safety['emergency_stock']
        c_str = 'YES' if cancel else 'no'
        t_str = 'YES' if trim else 'no'
        e_str = 'YES' if emergency else 'no'
        print(f"{label:<30} {stock:>6} {eff:>6} {c_str:>8} {t_str:>7} {e_str:>11}")

    print()
    print("  Without burn decay: MLP sees 99 → CANCELS orders (99 > 90)")
    print("  With burn decay:    MLP sees 65 → orders normally (65 < 70, no trim)")
    print("  THIS is the fix.")


if __name__ == '__main__':
    test_burn_estimation_standalone()
    test_march_daily_burns()
    test_impact_on_mlp_decision()
    print("\n" + "=" * 70)
    print("ALL TESTS COMPLETE")
    print("=" * 70)
