"""
Mock up 500102 — Seasonal Training Data Generator

Product: Mock up Bread White 510G (500102)
Tray factor: 9 pieces/tray
Lead time: 3 days
Shelf life: 12 days
Avg sales: 4.0/day (range ~2-10)

Features (8 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0
  [3] actual_sales_rate / 10.0
  [4] monthly_multiplier (~0.65-1.75)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Order classes:
  [0] ORDER 0  - Skip / hold
  [1] ORDER 5  - Light top-up (~1.25 days at avg)
  [2] ORDER 9  - 1 full tray (~2.25 days at avg)
  [3] ORDER 18 - 2 full trays (~4.5 days at avg, peak/emergency)

Decision philosophy:
  Lower volume than Mock up white (~4.0 vs 5.5/day).
  Shelf life 12 days gives a wider ordering window.
  3-day lead time. 4 deliveries/week possible (Mon/Tue/Thu/Fri).
  ORDER 5 allows fine-grained control during slow/transition months.
  ORDER 9 x 4 = 36/wk matches ~28/wk avg demand with buffer.
  Peak weeks (May/Sep) can hit 7+/day = 49/wk, needs ORDER 18 mix.
  Seasonal damper: aggressive cancellation during slow months (mult < 0.80).
"""
import random
import math
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np


# Derived from user's seasonal_data_entry for 500102
MONTHLY_MULTIPLIERS = {
    1: 1.02, 2: 0.85, 3: 0.96, 4: 1.40,
    5: 1.83, 6: 0.74, 7: 1.16, 8: 1.21,
    9: 1.25, 10: 0.69, 11: 0.71, 12: 0.79
}

DOW_MULTIPLIERS = {
    0: 1.00, 1: 1.15, 2: 0.88, 3: 0.93,
    4: 1.00, 5: 0.96, 6: 1.08
}

BASE_SALES = 3.82

# Normalization constants (must match PRODUCT_CONFIGS in mlp_inventory_bridge.py)
NORM_INVENTORY = 50.0
NORM_SALES = 10.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 9, 18]  # v2 (2026-07-31): light top-up class dropped
TRAY_FACTOR = 9

# Peak→slow transition: next month's multiplier for carryover projection
# Keyed by the CURRENT monthly multiplier values — must be updated whenever
# MONTHLY_MULTIPLIERS changes (old keys 1.75/1.40 had gone stale: dead for
# May 1.83 and wrongly matching Apr 1.40 whose next month is HIGHER)
TRANSITION_NEXT_MULT = {1.83: 0.74, 1.25: 0.69}  # May→Jun, Sep→Oct

# Week-of-month multipliers — intra-month demand variance from daily_sales_log
WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
    2:  {1: 1.10, 2: 1.24, 3: 0.62, 4: 0.72},  # Feb [DATA]
    3:  {1: 0.68, 2: 1.55, 3: 1.21, 4: 0.55},  # Mar [DATA]
    4:  {1: 0.89, 2: 1.40, 3: 0.92, 4: 0.64},  # Apr [INTERP Feb+Mar]
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
    6:  {1: 0.85, 2: 0.76, 3: 1.34, 4: 1.11},  # Jun [DATA]
    7:  {1: 0.90, 2: 1.32, 3: 1.45, 4: 0.65},  # Jul [DATA]
    8:  {1: 1.79, 2: 0.62, 3: 0.71, 4: 0.72},  # Aug [DATA]
    9:  {1: 1.32, 2: 1.00, 3: 1.08, 4: 0.66},  # Sep [DATA]
    10: {1: 0.98, 2: 0.84, 3: 1.00, 4: 1.24},  # Oct [DATA]
    11: {1: 1.03, 2: 1.00, 3: 0.92, 4: 1.00},  # Nov [DATA]
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class MockupTrainingSample:
    current_inventory: int
    day_of_week: int
    expected_daily_sales: float
    actual_sales_rate: float
    monthly_multiplier: float
    is_holiday: bool
    pipeline_incoming: int
    returns_rate: float
    decision: int


def get_expected_sales(month: int, dow: int, day_of_month: int = 15) -> float:
    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    dow_mult = DOW_MULTIPLIERS.get(dow, 1.0)
    week = get_week_of_month(day_of_month)
    week_mult = WEEK_OF_MONTH_MULTIPLIERS.get(month, {}).get(week, 1.0)
    base = BASE_SALES * monthly_mult * dow_mult * week_mult
    return round(base + random.gauss(0, 0.3), 1)


def generate_returns_rate() -> float:
    r = random.random()
    if r < 0.40:
        return round(random.uniform(0.0, 2.0), 1)
    elif r < 0.70:
        return round(random.uniform(2.0, 5.0), 1)
    elif r < 0.85:
        return round(random.uniform(5.0, 8.0), 1)
    elif r < 0.93:
        return round(random.uniform(8.0, 12.0), 1)
    elif r < 0.97:
        return round(random.uniform(12.0, 15.0), 1)
    else:
        # Post-expiry returns spikes — production bridge clamps the feature at
        # 40% (2.0 normalized); keep that region in-distribution (500109 lesson)
        return round(random.uniform(15.0, 40.0), 1)


def generate_pipeline_incoming():
    """Pipeline values in tray multiples of 9 (matching Mock up tray factor)."""
    r = random.random()
    if r < 0.20:
        return 0
    elif r < 0.45:
        return 9
    elif r < 0.70:
        return 18
    elif r < 0.85:
        return 27
    else:
        return random.choice([27, 36, 45])


def get_correct_decision(
    current_inventory: int,
    expected_daily_sales: float,
    actual_sales_rate: float,
    monthly_multiplier: float,
    is_holiday: bool,
    day_of_week: int,
    pipeline_incoming: int,
    returns_rate: float = 0.0
) -> int:
    """
    Decision logic for Mock up 500102.

    Lower volume product (~4.0/day avg vs 5.5 for Mock up).
    Shelf life 12 days, lead time 3 days.
    Order classes: [0, 9, 18] (v2 2026-07-31 — light top-up 5 dropped)
      - 0  = skip/cancel
      - 9  = 1 full tray (~2.25 days at avg)
      - 18 = 2 full trays (~4.5 days at avg, peak/emergency)

    v2 conversion per the 3-class playbook: coverage-based split (old 5-trims
    -> HOLD 0), anti-starvation guards on all days-based holds, desperation
    tier, returns holds only above 3 days coverage, returns tail to 40%.

    Peak season (May at 1.75x): demand hits 7+/day, burns through stock faster.
    Low season (Oct at 0.65x): demand drops to ~2.6/day, risk of overstock/waste.

    SEASONAL DAMPER: During slow season, cancel when stock > 28
    to prevent the overstock → expiry → return rate death spiral.
    Threshold accounts for 2 cancelled deliveries + 3-day lead time gap.

    TRANSITION DAMPER: In May/Sep, project stock coverage using next month's
    lower demand (Jun 0.73x / Oct 0.65x). Only fires at effective_stock > 18
    and days_current > 3.0 to avoid starving Sep/May when coverage is still tight.
    """
    effective_demand = max(0.5, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.4

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand
    days_current = current_inventory / effective_demand

    peak_season = monthly_multiplier > 1.1
    slow_season = monthly_multiplier < 0.80
    moderate_season = not peak_season and not slow_season
    high_demand = effective_demand >= 5.0
    hot_peak = monthly_multiplier > 1.35       # Apr 1.40, May 1.83

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0: Well-stocked / trim territory ──────────────────────
    # Quantity caps (unguarded — true floods may cancel even an empty shelf)
    cancel_threshold = 40 if peak_season else 35
    if effective_stock > cancel_threshold:
        return 0

    # SEASONAL DAMPER: cancel during slow months, but allow enough buffer
    # Threshold 28 accounts for 2 cancelled deliveries (-18) + 3-day lead time (~8 consumed)
    if slow_season and effective_stock > 28:
        return 0

    if current_inventory > 18 and pipeline_incoming > 9 and not peak_season:
        return 0

    # Days-based holds all carry the anti-starvation guard: an empty shelf
    # is never held on the strength of other pending deliveries (500103 Dec)
    if days_eff > 6 and days_current >= 1.0:
        return 0

    if very_high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    if high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    # Slow season gets the LOOSEST days-hold (6.0): a 9-tray vs ~2.8/day
    # demand means a 4.5d ceiling put the reorder point at 1.3 days of shelf —
    # under the 3-day lead time (Oct/Nov starvation). 6.0d ceiling = reorder
    # at ~2.8d shelf ~= lead time; the eff>28 quantity cap still bounds stock.
    trim_threshold = 5.5 if peak_season else (6.0 if slow_season else 5.0)
    if days_eff > trim_threshold and days_current >= 1.0:
        return 0

    # ── TRANSITION DAMPER: peak→slow carryover prevention ──────────
    # Orders placed in May/Sep carry into Jun/Oct where demand drops
    # to ~40% of peak. Project coverage using next month's demand; the old
    # "→5" tier becomes a hold (days_current > 3.0 means the shelf is safe).
    next_mult = TRANSITION_NEXT_MULT.get(monthly_multiplier)
    if next_mult and effective_stock > 18:
        transition_demand = max(0.5, BASE_SALES * next_mult)
        transition_days = effective_stock / transition_demand
        if transition_days > 5 and days_current > 3.0:
            return 0

    # ── ORDER 18: Emergency / peak surge (slow season caps at one tray) ──
    if current_inventory == 0 and pipeline_incoming == 0:
        if slow_season:
            return 9
        return 18

    # Desperation catch-up: under 1.5 days coverage a single tray from
    # near-empty lands back on the edge (slow season: one tray is enough)
    if days_eff < 1.5:
        return 9 if slow_season else 18

    if current_inventory == 0 and pipeline_incoming < 9 and high_demand:
        return 18

    if current_inventory < 3 and pipeline_incoming < 9:
        if slow_season:
            return 9
        return 18

    if peak_season and effective_demand >= 6.0 and days_eff < 2:
        return 18

    if hot_peak and high_demand and days_eff < 2.5:
        return 18

    if peak_season and effective_demand >= 5.5 and current_inventory < 6 and pipeline_incoming < 9:
        return 18

    # ── ORDER 9: Standard replenishment (the workhorse) ─────────────
    if current_inventory < 3 and pipeline_incoming >= 9:
        return 9

    if current_inventory < 6 and pipeline_incoming < 9:
        return 9

    if peak_season and days_eff < 4:
        return 9

    if high_demand and days_eff < 3.5:
        return 9

    if moderate_season and days_eff < 4.0:
        return 9

    # Slow season: full tray up to the 6-day ceiling
    if slow_season and days_eff <= 6.0:
        return 9

    # Default: coverage below the trim threshold and nothing held → order
    return 9


def generate_mock_up_sample(month: int = None, dow: int = None) -> MockupTrainingSample:
    if month is None:
        month = random.randint(1, 12)
    if dow is None:
        dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)

    noise = random.gauss(0, 0.8)
    actual_sales = max(0.5, expected_sales + noise)

    is_holiday = random.random() < 0.05
    if month == 12 and random.random() < 0.3:
        is_holiday = True
    if month == 7 and random.random() < 0.15:
        is_holiday = True

    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()

    # Inventory distribution reflecting real scenarios
    r = random.random()
    if r < 0.05:
        current_inventory = random.randint(0, 2)
    elif r < 0.12:
        current_inventory = random.randint(3, 5)
    elif r < 0.22:
        current_inventory = random.randint(20, 40)
    elif r < 0.35:
        current_inventory = random.randint(12, 25)
    elif r < 0.60:
        current_inventory = random.randint(6, 15)
    elif r < 0.80:
        current_inventory = random.randint(4, 10)
    else:
        base = max(2, int(expected_sales * random.uniform(1.5, 3.5)))
        current_inventory = max(1, min(40, base + random.randint(-3, 3)))

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate
    )

    return MockupTrainingSample(
        current_inventory=current_inventory,
        day_of_week=dow,
        expected_daily_sales=round(expected_sales, 2),
        actual_sales_rate=round(actual_sales, 2),
        monthly_multiplier=round(monthly_mult, 3),
        is_holiday=is_holiday,
        pipeline_incoming=pipeline_incoming,
        returns_rate=round(returns_rate, 1),
        decision=decision
    )


def generate_mock_up_training_data(count: int = 50000) -> List[MockupTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_mock_up_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_mock_up_sample())

    random.shuffle(samples)
    return samples[:count]


def mock_up_samples_to_tensors(samples: List[MockupTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with Mock up normalization.
    MUST match PRODUCT_CONFIGS['500102']['norm'] in mlp_inventory_bridge.py.
    """
    X = np.array([
        [
            s.current_inventory / NORM_INVENTORY,
            s.day_of_week / NORM_DOW,
            s.expected_daily_sales / NORM_SALES,
            s.actual_sales_rate / NORM_SALES,
            s.monthly_multiplier,
            float(s.is_holiday),
            s.pipeline_incoming / NORM_PIPELINE,
            s.returns_rate / NORM_RETURNS,
        ]
        for s in samples
    ], dtype=np.float32)

    decision_to_class = {0: 0, 9: 1, 18: 2}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_mock_up_class_distribution(samples: List[MockupTrainingSample]) -> dict:
    counts = {0: 0, 9: 0, 18: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("MOCK UP 500102 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 3 days | Shelf: 12 days")
    print("=" * 60)

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_mock_up_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_mock_up_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = mock_up_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
