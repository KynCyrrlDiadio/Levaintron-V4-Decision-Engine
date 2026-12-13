"""
Mock up Signature HB White 500114 — Seasonal Training Data Generator

Product: Mock up Signature HB White 8PK (500114) — Hamburger Buns
Tray factor: 6 pieces/tray (verified from products table)
Lead time: 3 days
Shelf life: 12 days
Avg sales: 1.74/day (range ~0.7-2.6 depending on season)

Features (9 inputs):
  [0] current_inventory / 30.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 6.0
  [3] actual_sales_rate / 6.0
  [4] monthly_multiplier (~0.42-1.51)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 40.0
  [7] returns_rate / 20.0
  [8] outdoor_score (0.0-1.0) — weather-based BBQ demand signal

Order classes:
  [0] ORDER 0  - Skip / hold
  [1] ORDER 6  - 1 tray (~3.4 days at avg, ~2.3 days at peak)
  [2] ORDER 12 - 2 trays (~6.9 days at avg, emergency restock)

Decision philosophy:
  Low-volume HB white. 3 classes is sufficient — even at peak (2.6/day) one
  tray covers nearly 2.5 days. Two trays only fires when stock=0 and pipeline
  is empty, or in extreme summer-peak combos. Flat DOW signal (0.92-1.09)
  means the model leans on monthly + weather + inventory inputs.
"""
import random
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from weather_forecast import generate_outdoor_score_for_training
from Application_env.ai_orchestrator.mlp_engine.multiplier_loader import load_product_multipliers

_DB_MULTS = load_product_multipliers('500114')
MONTHLY_MULTIPLIERS = _DB_MULTS['monthly']
DOW_MULTIPLIERS = _DB_MULTS['dow']
WEEK_OF_MONTH_MULTIPLIERS = _DB_MULTS['wom']
BASE_SALES = _DB_MULTS['base_avg']

NORM_INVENTORY = 30.0
NORM_SALES = 6.0
NORM_PIPELINE = 40.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 6, 12]
TRAY_FACTOR = 6


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class HBWhiteTrainingSample:
    current_inventory: int
    day_of_week: int
    expected_daily_sales: float
    actual_sales_rate: float
    monthly_multiplier: float
    is_holiday: bool
    pipeline_incoming: int
    returns_rate: float
    outdoor_score: float
    decision: int


def get_expected_sales(month: int, dow: int, day_of_month: int = 15) -> float:
    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    dow_mult = DOW_MULTIPLIERS.get(dow, 1.0)
    week = get_week_of_month(day_of_month)
    week_mult = WEEK_OF_MONTH_MULTIPLIERS.get(month, {}).get(week, 1.0)
    base = BASE_SALES * monthly_mult * dow_mult * week_mult
    return round(base + random.gauss(0, 0.15), 1)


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
    r = random.random()
    if r < 0.25:
        return 0
    elif r < 0.65:
        return 6
    elif r < 0.90:
        return 12
    else:
        return random.choice([12, 18])


def apply_weather_demand(effective_demand: float, outdoor_score: float,
                         monthly_multiplier: float) -> float:
    if monthly_multiplier < 0.55:
        return effective_demand

    if outdoor_score > 0.4:
        boost = 1.0 + 0.30 * ((outdoor_score - 0.4) / 0.6)
        return effective_demand * boost
    elif outdoor_score < 0.15 and monthly_multiplier > 0.8:
        suppress = 0.80 + 0.20 * (outdoor_score / 0.15)
        return effective_demand * suppress

    return effective_demand


def get_correct_decision(
    current_inventory: int,
    expected_daily_sales: float,
    actual_sales_rate: float,
    monthly_multiplier: float,
    is_holiday: bool,
    day_of_week: int,
    pipeline_incoming: int,
    returns_rate: float = 0.0,
    outdoor_score: float = 0.5
) -> int:
    effective_demand = max(0.3, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.2

    effective_demand = apply_weather_demand(effective_demand, outdoor_score, monthly_multiplier)

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand

    peak_season = monthly_multiplier > 1.2
    slow_season = monthly_multiplier < 0.65
    very_slow = monthly_multiplier < 0.55
    high_demand = effective_demand >= 2.3
    weather_hot = outdoor_score > 0.6

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0 ──
    cancel_threshold = 22 if peak_season else 14
    if effective_stock > cancel_threshold:
        return 0

    if very_slow and days_eff > 12:
        return 0
    elif slow_season and days_eff > 10:
        return 0
    elif not peak_season and days_eff > 9:
        return 0
    elif peak_season and days_eff > 7:
        return 0

    if very_slow and effective_stock > 10:
        return 0

    if very_high_returns and days_eff > 3:
        return 0

    if current_inventory > 8 and pipeline_incoming > 6 and not peak_season:
        return 0

    if slow_season and pipeline_incoming >= 6 and current_inventory > 5:
        return 0

    # ── ORDER 12 ──
    if current_inventory == 0 and pipeline_incoming == 0:
        if very_slow:
            return 6
        return 12

    if current_inventory == 0 and pipeline_incoming < 6 and high_demand:
        return 12

    if current_inventory < 2 and pipeline_incoming < 6:
        if very_slow:
            return 6
        return 12

    if peak_season and high_demand and days_eff < 2:
        return 12

    if weather_hot and high_demand and days_eff < 2 and not slow_season:
        return 12

    # ── ORDER 6 ──
    trim_threshold = 5.0 if peak_season else 4.5
    if days_eff > trim_threshold:
        return 6

    if slow_season:
        return 6

    if peak_season:
        return 6

    return 6


def generate_hb_white_sample(month: int = None, dow: int = None) -> HBWhiteTrainingSample:
    if month is None:
        month = random.randint(1, 12)
    if dow is None:
        dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)

    noise = random.gauss(0, 0.5)
    actual_sales = max(0.3, expected_sales + noise)

    is_holiday = random.random() < 0.05
    if month == 12 and random.random() < 0.3:
        is_holiday = True
    if month == 7 and random.random() < 0.15:
        is_holiday = True

    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()
    outdoor_score = generate_outdoor_score_for_training(month)

    r = random.random()
    if r < 0.05:
        current_inventory = random.randint(0, 2)
    elif r < 0.12:
        current_inventory = random.randint(2, 4)
    elif r < 0.22:
        current_inventory = random.randint(12, 22)
    elif r < 0.35:
        current_inventory = random.randint(7, 14)
    elif r < 0.60:
        current_inventory = random.randint(3, 9)
    elif r < 0.80:
        current_inventory = random.randint(2, 6)
    else:
        base = max(2, int(expected_sales * random.uniform(1.5, 3.5)))
        current_inventory = max(1, min(22, base + random.randint(-2, 2)))

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate, outdoor_score
    )

    return HBWhiteTrainingSample(
        current_inventory=current_inventory,
        day_of_week=dow,
        expected_daily_sales=round(expected_sales, 2),
        actual_sales_rate=round(actual_sales, 2),
        monthly_multiplier=round(monthly_mult, 3),
        is_holiday=is_holiday,
        pipeline_incoming=pipeline_incoming,
        returns_rate=round(returns_rate, 1),
        outdoor_score=round(outdoor_score, 3),
        decision=decision
    )


WEATHER_ACTIVE_MONTHS = [4, 5, 6, 7, 8, 9, 10]


def generate_weather_extreme_sample() -> HBWhiteTrainingSample:
    """Forced weather-active sample to teach the MLP that input [8] carries information."""
    month = random.choice(WEATHER_ACTIVE_MONTHS)
    dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)
    noise = random.gauss(0, 0.5)
    actual_sales = max(0.3, expected_sales + noise)

    is_holiday = random.random() < 0.05
    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()

    if random.random() < 0.7:
        outdoor_score = round(random.uniform(0.4, 1.0), 3)
    else:
        outdoor_score = round(random.uniform(0.0, 0.15), 3)

    r = random.random()
    if r < 0.10:
        current_inventory = random.randint(0, 2)
    elif r < 0.30:
        current_inventory = random.randint(3, 6)
    elif r < 0.60:
        current_inventory = random.randint(5, 12)
    else:
        current_inventory = random.randint(8, 20)

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate, outdoor_score
    )

    return HBWhiteTrainingSample(
        current_inventory=current_inventory, day_of_week=dow,
        expected_daily_sales=round(expected_sales, 2),
        actual_sales_rate=round(actual_sales, 2),
        monthly_multiplier=round(monthly_mult, 3),
        is_holiday=is_holiday, pipeline_incoming=pipeline_incoming,
        returns_rate=round(returns_rate, 1),
        outdoor_score=outdoor_score, decision=decision
    )


def generate_hb_white_training_data(count: int = 50000) -> List[HBWhiteTrainingSample]:
    samples = []
    weather_quota = int(count * 0.25)
    base_quota = count - weather_quota
    samples_per_combo = max(1, base_quota // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_hb_white_sample(month=month, dow=dow))

    while len(samples) < base_quota:
        samples.append(generate_hb_white_sample())

    for _ in range(weather_quota):
        samples.append(generate_weather_extreme_sample())

    random.shuffle(samples)
    return samples[:count]


def hb_white_samples_to_tensors(samples: List[HBWhiteTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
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
            s.outdoor_score,
        ]
        for s in samples
    ], dtype=np.float32)

    decision_to_class = {0: 0, 6: 1, 12: 2}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_hb_white_class_distribution(samples: List[HBWhiteTrainingSample]) -> dict:
    counts = {0: 0, 6: 0, 12: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("MOCK UP SIGNATURE HB WHITE 500114 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 3 days | Shelf: 12 days")
    print(f"9 inputs (includes outdoor_score weather signal)")
    print("=" * 60)

    print("\nExpected sales by month (Saturday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 5)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_hb_white_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_hb_white_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = hb_white_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, weather={s.outdoor_score:.3f}, "
              f"decision=ORDER {s.decision}")
