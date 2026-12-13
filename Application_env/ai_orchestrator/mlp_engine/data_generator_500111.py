"""
Mock up Bread Rye 900G 500111 — Seasonal Training Data Generator

Product: MOCK UP BREAD RYE 900G (500111)
Tray factor: 5 pieces/tray
Lead time: 7 days
Shelf life: 12 days
Avg sales: 6.05/day (range ~5.0-7.5 depending on season)

Features (8 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0
  [3] actual_sales_rate / 10.0
  [4] monthly_multiplier (~0.83-1.23)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Order classes:
  [0] ORDER 0  - Skip / hold
  [1] ORDER 5  - 1 tray (~0.8 days at avg)
  [2] ORDER 10 - 2 trays (~1.7 days at avg)
  [3] ORDER 15 - 3 trays (~2.5 days at avg, peak standard)
  [4] ORDER 20 - 4 trays (~3.3 days at avg, emergency/peak)

Decision philosophy:
  Mild seasonal product — only 1.5x swing between Sep trough (5.0/day)
  and Nov peak (7.5/day). Very even demand year-round compared to other products.

  7-day lead time (same as 500107 Rye) means orders placed today arrive next week.
  Need to maintain higher stock buffers than 3-day lead products.

  At 6.05/day avg with 4 deliveries/week, ORDER 5 (1 tray) covers <1 day,
  ORDER 10 (2 trays) covers ~1.7 days as the workhorse,
  ORDER 15 (3 trays) covers ~2.5 days — sweet spot for peak months,
  and ORDER 20 (4 trays) for emergencies and peak surges.

  With TF 5, ORDER 5 is a light order that barely covers a day.
  ORDER 10 is the standard replenishment unit.
  ORDER 15 fills the gap for peak season (7.0-7.4/day demand, ~49-52/wk).
  ORDER 20 critical for 7-day lead: covers 3.3 days, need to order well ahead.
"""
import random
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np


# Derived from real seasonal_data_entry for 500111 at store 70012004
# 189 data points, overall avg 6.05/day
MONTHLY_MULTIPLIERS = {
    1: 0.92, 2: 0.92, 3: 0.93, 4: 0.92,
    5: 0.90, 6: 1.11, 7: 1.07, 8: 1.10,
    9: 0.83, 10: 0.84, 11: 1.23, 12: 1.01
}

DOW_MULTIPLIERS = {
    0: 0.99,  # Mon
    1: 1.11,  # Tue
    2: 0.88,  # Wed
    3: 0.97,  # Thu
    4: 1.06,  # Fri
    5: 0.96,  # Sat
    6: 1.02,  # Sun
}

BASE_SALES = 6.05

# Normalization constants (must match PRODUCT_CONFIGS in mlp_inventory_bridge.py)
NORM_INVENTORY = 50.0
NORM_SALES = 10.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 5, 10, 15, 20]
TRAY_FACTOR = 5

# Week-of-month multipliers — intra-month demand variance from daily_sales_log
# Only months with >8% swing from weekly mean are included
WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
    2:  {1: 0.97, 2: 0.95, 3: 1.03, 4: 1.14},  # Feb [DATA]
    3:  {1: 1.25, 2: 1.07, 3: 0.99, 4: 0.71},  # Mar [DATA]
    4:  {1: 1.11, 2: 1.01, 3: 1.01, 4: 0.92},  # Apr [INTERP Feb+Mar]
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
    6:  {1: 1.34, 2: 1.15, 3: 0.78, 4: 0.77},  # Jun [DATA]
    7:  {1: 0.99, 2: 0.85, 3: 0.65, 4: 1.28},  # Jul [DATA]
    8:  {1: 0.77, 2: 0.96, 3: 1.31, 4: 0.90},  # Aug [DATA]
    9:  {1: 1.02, 2: 1.00, 3: 0.86, 4: 1.09},  # Sep [DATA]
    10: {1: 0.99, 2: 1.03, 3: 1.00, 4: 0.99},  # Oct [DATA]
    11: {1: 0.94, 2: 1.10, 3: 0.81, 4: 1.00},  # Nov [DATA]
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class Rye900TrainingSample:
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
    elif r < 0.95:
        return round(random.uniform(8.0, 12.0), 1)
    else:
        return round(random.uniform(12.0, 15.0), 1)


def generate_pipeline_incoming():
    """Pipeline values in order-class multiples (matching 500111 MLP outputs).
    Higher pipeline values than 3-day lead products because 7-day lead means
    more orders can be in-flight simultaneously."""
    r = random.random()
    if r < 0.15:
        return 0
    elif r < 0.25:
        return 5
    elif r < 0.40:
        return 10
    elif r < 0.55:
        return 20
    elif r < 0.70:
        return 15  # 5+10 from consecutive orders
    elif r < 0.82:
        return 25  # multiple in-flight orders
    elif r < 0.92:
        return 30
    else:
        return random.choice([35, 40])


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
    Decision logic for Mock up Rye 900G 500111 v2.0.

    Mild seasonal product: 1.5x swing (Nov peak → Sep trough).
    TF 5, lead time 7 days, shelf life 12 days.
    Order classes: [0, 5, 10, 15, 20]
      - 0  = skip/cancel
      - 5  = 1 tray (~0.8 days at avg)
      - 10 = 2 trays (~1.7 days at avg)
      - 15 = 3 trays (~2.5 days at avg, peak standard)
      - 20 = 4 trays (~3.3 days at avg)

    7-day lead time means orders placed today arrive next week.
    At 6.05/day, 7 lead days = ~42 units consumed before delivery arrives.
    Must maintain higher stock buffers and order more aggressively.
    Cancel thresholds raised; ORDER 20 fires at wider coverage gaps.
    """
    effective_demand = max(0.5, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand
    days_current = current_inventory / effective_demand

    peak_season = monthly_multiplier > 1.10    # Jun, Aug, Nov
    slow_season = monthly_multiplier < 0.85    # Sep, Oct
    moderate_season = not peak_season and not slow_season
    high_demand = effective_demand >= 6.5
    very_high_demand = effective_demand >= 7.5

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0: Well-stocked ──────────────────────────────────────
    # 7-day lead time — cancel thresholds must be high. Low season gets
    # TIGHTER cancel (like 500107) to prevent stockout spirals.
    if slow_season:
        cancel_stock = 65
        cancel_days = 11
    elif peak_season:
        cancel_stock = 60
        cancel_days = 9
    else:
        cancel_stock = 55
        cancel_days = 9
    if effective_stock > cancel_stock or days_eff > cancel_days:
        return 0

    if very_high_returns and days_eff > 6:
        return 0

    if current_inventory > 35 and pipeline_incoming > 25:
        return 0

    # ── ORDER 20: Emergency / peak surge ──────────────────────────
    # 7-day lead: must be aggressive — ORDER 20 fires sooner.
    # At 6.05/day avg, ORDER 20 covers 3.3 days. Need it whenever
    # stock won't last until next delivery + lead time.
    if current_inventory == 0 and pipeline_incoming == 0:
        return 20

    if current_inventory == 0 and pipeline_incoming < 10:
        return 20

    if current_inventory < 5 and pipeline_incoming < 10:
        return 20

    if current_inventory < 5 and pipeline_incoming == 0:
        return 20

    if peak_season and very_high_demand and days_eff < 7.0:
        return 20

    if peak_season and high_demand and days_eff < 6.5:
        return 20

    if peak_season and days_eff < 6.0:
        return 20

    if days_eff < 4.0:
        return 20

    if current_inventory < 8 and pipeline_incoming < 10:
        return 20

    if high_demand and days_eff < 5.0:
        return 20

    # ── ORDER 15: Peak season standard / high-demand buffer ─────
    # Fills the gap between ORDER 10 (1.7 days) and ORDER 20 (3.3 days).
    # At 7.0-7.4/day peak demand, ORDER 15 covers ~2.5 days — sweet spot
    # for 4 deliveries/week (15 × 4 = 60/wk vs ~49-52/wk demand).
    if peak_season and very_high_demand and days_eff < 8.0:
        return 15

    if peak_season and high_demand and days_eff < 7.5:
        return 15

    if peak_season and days_eff < 7.0:
        return 15

    if high_demand and days_eff < 6.0:
        return 15

    if current_inventory < 10 and pipeline_incoming < 15 and days_eff < 6.0:
        return 15

    # ── ORDER 10: Standard replenishment ──────────────────────────
    if current_inventory < 5 and pipeline_incoming >= 10:
        return 10

    if current_inventory < 10 and pipeline_incoming < 15:
        return 10

    if peak_season and days_eff < 8.0:
        return 10

    if high_demand and days_eff < 7.0:
        return 10

    if very_high_demand and days_eff < 7.5:
        return 10

    if moderate_season and days_eff < 6.0:
        return 10

    if slow_season and days_eff < 5.5:
        return 10

    # ── ORDER 5: Light replenishment / fine-tuning ────────────────
    if very_high_returns and days_eff > 5:
        return 5

    if high_returns and days_eff > 5.5:
        return 5

    if slow_season and days_eff >= 5.0:
        return 5

    trim_threshold = 8.5 if peak_season else 8.0
    if days_eff > trim_threshold:
        return 5

    # Default: ORDER 10 for peak + moderate, ORDER 5 only for slow
    if peak_season or moderate_season:
        return 10

    return 5


def generate_rye900_sample(month: int = None, dow: int = None) -> Rye900TrainingSample:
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
    if month == 7 and random.random() < 0.10:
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

    return Rye900TrainingSample(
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


def generate_rye900_training_data(count: int = 50000) -> List[Rye900TrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_rye900_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_rye900_sample())

    random.shuffle(samples)
    return samples[:count]


def rye900_samples_to_tensors(samples: List[Rye900TrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with 500111 normalization.
    MUST match PRODUCT_CONFIGS['500111']['norm'] in mlp_inventory_bridge.py.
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

    decision_to_class = {0: 0, 5: 1, 10: 2, 15: 3, 20: 4}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_rye900_class_distribution(samples: List[Rye900TrainingSample]) -> dict:
    counts = {0: 0, 5: 0, 10: 0, 15: 0, 20: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("Mock up RYE 900G 500111 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 7 days | Shelf: 12 days")
    print("=" * 60)

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_rye900_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_rye900_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = rye900_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
