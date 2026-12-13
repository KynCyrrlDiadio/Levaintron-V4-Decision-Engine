"""
Seasonal-Aware Training Data Generator for Bread MLP v8.5

CHANGES from v8.4:
  - RETURNS-AWARE: Added returns_rate as 8th input feature
  - MLP now sees recent return rate (0-15%) and adjusts ordering
  - When returns_rate > 5%, reduce orders unless stockout risk
  - When returns_rate > 8%, aggressively reduce to prevent waste
  - LEAD TIME: Changed from 4 days to 3 days (pipeline window)
  - v8.4 achieved 98.1-98.9% fill rate with 0% waste

Features (8 inputs - MUST match inference):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0  (from daily_forecast)
  [3] actual_sales_rate / 10.0     (observed sales)
  [4] monthly_multiplier           (~0.78-1.28)
  [5] is_holiday                   (0 or 1)
  [6] pipeline_incoming / 60.0     (scheduled deliveries in next 3 days)
  [7] returns_rate / 20.0          (recent return rate 0-15%)

Decision philosophy:
  - ORDER 0: Only when drowning (effective > 50 or days > 12) OR high returns
  - ORDER 5: days_eff > 6 (any demand) or low demand (<5/day) or elevated returns
  - ORDER 10: Default sustaining when demand >= 5/day AND days_eff 4-6
  - ORDER 20: Emergency (stock < 3 and nothing coming, or high demand + seasonal peak)

For use in Levaintron-V4-Decision-Engine project.
"""
import random
import math
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np


MONTHLY_MULTIPLIERS = {
    1: 0.74, 2: 0.93, 3: 0.82, 4: 0.98,
    5: 1.14, 6: 1.07, 7: 1.33, 8: 0.91,
    9: 0.91, 10: 1.34, 11: 0.70, 12: 0.72
}

DOW_MULTIPLIERS = {
    0: 0.99, 1: 1.07, 2: 0.89, 3: 0.94,
    4: 1.07, 5: 0.95, 6: 1.07
}

BASE_SALES = 5.52

# Week-of-month multipliers — intra-month demand variance from daily_sales_log
WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
    2:  {1: 1.11, 2: 0.89, 3: 1.17, 4: 0.78},  # Feb [DATA]
    3:  {1: 0.94, 2: 0.67, 3: 1.02, 4: 1.28},  # Mar [DATA]
    4:  {1: 1.02, 2: 0.78, 3: 1.10, 4: 1.03},  # Apr [INTERP Feb+Mar]
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
    6:  {1: 1.12, 2: 0.80, 3: 0.65, 4: 1.36},  # Jun [DATA]
    7:  {1: 0.74, 2: 0.77, 3: 0.54, 4: 1.55},  # Jul [DATA]
    8:  {1: 0.96, 2: 0.99, 3: 0.77, 4: 1.65},  # Aug [DATA]
    9:  {1: 1.14, 2: 1.00, 3: 1.10, 4: 0.80},  # Sep [DATA]
    10: {1: 1.28, 2: 0.84, 3: 1.00, 4: 0.71},  # Oct [DATA]
    11: {1: 1.50, 2: 0.70, 3: 0.78, 4: 1.00},  # Nov [DATA]
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class SeasonalTrainingSample:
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


def get_correct_decision_seasonal(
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
    Decision logic v9.1 — 3-class [0, 10, 20], full trays only (2026-07-31).

    Tray factor = 10 (loaves per tray). Demand ~5.5/day avg, 4 deliveries/wk.
    ORDER 10 × 4 = 40/wk matches ~38/wk demand; ORDER 20 covers peaks
    (Jul 1.33 / Oct 1.34 → ~51/wk needs a 20 in the mix) and emergencies.

    Conversion per the 3-class playbook (500110/500109/500103 lessons):
      - coverage-based split: old 5/15 trim territory → HOLD 0 or ORDER 10/20
      - hold ceiling 5.0 days (peak 5.5); quantity caps keep the old
        overstock discipline (eff>35, slow eff>25, inv>18 & pipe>10)
      - returns holds require days_eff > 3 (never starve at thin coverage)
      - ANTI-STARVATION: every days-based hold requires days_current >= 1.0 —
        an empty shelf is never held on other pending deliveries (500103 Dec)
      - desperation tier: days_eff < 1.5 → ORDER 20 (thin ~1.8-day trays)
    """
    effective_demand = max(0.5, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.4

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand
    days_current = current_inventory / effective_demand

    peak_season = monthly_multiplier > 1.1     # May, Jul, Oct
    slow_season = monthly_multiplier < 0.80    # Nov, Dec, Jan
    moderate_season = not peak_season and not slow_season
    high_demand = effective_demand >= 5.5
    very_high_demand = effective_demand >= 7.0
    hot_peak = monthly_multiplier > 1.30       # Jul, Oct

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0: Well-stocked / trim territory ────────────────────
    # Quantity caps (unguarded — true floods may cancel even an empty shelf)
    if effective_stock > 35:
        return 0

    if slow_season and effective_stock > 25:
        return 0

    if current_inventory > 18 and pipeline_incoming > 10:
        return 0

    # Days-based holds all carry the anti-starvation guard
    if days_eff > 6 and days_current >= 1.0:
        return 0

    if very_high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    if high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    if slow_season and days_eff > 4.5 and days_current >= 1.0:
        return 0

    trim_threshold = 5.5 if peak_season else 5.0
    if days_eff > trim_threshold and days_current >= 1.0:
        return 0

    # ── ORDER 20: Emergency / peak surge ──────────────────────────
    if current_inventory == 0 and pipeline_incoming == 0:
        return 20

    # Desperation catch-up (all seasons): one thin tray from near-empty
    # just lands back on the edge
    if days_eff < 1.5:
        return 20

    if current_inventory == 0 and pipeline_incoming < 10 and high_demand:
        return 20

    if current_inventory < 3 and pipeline_incoming < 10:
        return 20

    if peak_season and very_high_demand and days_eff < 2.0:
        return 20

    if hot_peak and high_demand and days_eff < 2.5:
        return 20

    if current_inventory < 3 and pipeline_incoming == 0:
        return 20

    # ── ORDER 10: Standard replenishment (the workhorse) ──────────
    if current_inventory < 3 and pipeline_incoming >= 10:
        return 10

    if current_inventory < 6 and pipeline_incoming < 10:
        return 10

    if peak_season and days_eff < 3.5:
        return 10

    if high_demand and days_eff < 3.5:
        return 10

    if very_high_demand and days_eff < 4.0:
        return 10

    if moderate_season and days_eff < 4.0:
        return 10

    # Slow season: full tray only under ~4.5 days coverage
    if slow_season and days_eff <= 4.5:
        return 10

    # Default: coverage below the trim threshold and nothing held → order
    return 10


def generate_pipeline_incoming():
    """Pipeline values in order-class multiples (v9.1: [0, 10, 20])."""
    r = random.random()
    if r < 0.20:
        return 0
    elif r < 0.55:
        return 10
    elif r < 0.80:
        return 20
    elif r < 0.93:
        return 30  # 10+20 from consecutive orders
    else:
        return 40


def generate_seasonal_sample(month: int = None, dow: int = None) -> SeasonalTrainingSample:
    if month is None:
        month = random.randint(1, 12)
    if dow is None:
        dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)

    noise = random.gauss(0, 1.0)
    actual_sales = max(0.5, expected_sales + noise)

    is_holiday = random.random() < 0.05
    if month == 12 and random.random() < 0.3:
        is_holiday = True
    if month == 7 and random.random() < 0.15:
        is_holiday = True

    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()

    r = random.random()
    if r < 0.05:
        current_inventory = random.randint(0, 2)
    elif r < 0.10:
        current_inventory = random.randint(3, 5)
    elif r < 0.20:
        current_inventory = random.randint(20, 40)
    elif r < 0.30:
        current_inventory = random.randint(15, 30)
    elif r < 0.55:
        current_inventory = random.randint(8, 18)
    elif r < 0.75:
        current_inventory = random.randint(6, 12)
    else:
        base = max(3, int(expected_sales * random.uniform(1.5, 3.5)))
        current_inventory = max(1, min(45, base + random.randint(-3, 3)))

    decision = get_correct_decision_seasonal(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate
    )

    return SeasonalTrainingSample(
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


def generate_seasonal_training_data(count: int = 50000) -> List[SeasonalTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_seasonal_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_seasonal_sample())

    random.shuffle(samples)
    return samples[:count]


def seasonal_samples_to_tensors(samples: List[SeasonalTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with RETURNS-AWARE normalization.

    Features (MUST match inference in simulator v8.5):
      [0] inventory / 50.0
      [1] day_of_week / 6.0
      [2] expected_daily_sales / 10.0
      [3] actual_sales_rate / 10.0
      [4] monthly_multiplier  (already ~0.78-1.28)
      [5] is_holiday (0 or 1)
      [6] pipeline_incoming / 60.0  (max ~60 loaves in pipeline)
      [7] returns_rate / 20.0       (max ~15-20% return rate)
    """
    X = np.array([
        [
            s.current_inventory / 50.0,
            s.day_of_week / 6.0,
            s.expected_daily_sales / 10.0,
            s.actual_sales_rate / 10.0,
            s.monthly_multiplier,
            float(s.is_holiday),
            s.pipeline_incoming / 60.0,
            s.returns_rate / 20.0,
        ]
        for s in samples
    ], dtype=np.float32)

    decision_to_class = {0: 0, 10: 1, 20: 2}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_seasonal_class_distribution(samples: List[SeasonalTrainingSample]) -> dict:
    counts = {0: 0, 10: 0, 20: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("SEASONAL-AWARE TRAINING DATA GENERATOR v8.5")
    print("MLP sees: inventory + expected_sales + pipeline + returns_rate")
    print("=" * 60)

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 seasonal-aware training samples...")
    samples = generate_seasonal_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_seasonal_class_distribution(samples).items():
        print(f"  Order {decision}: {count}")

    X, y = seasonal_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}  (8 features including pipeline + returns)")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
