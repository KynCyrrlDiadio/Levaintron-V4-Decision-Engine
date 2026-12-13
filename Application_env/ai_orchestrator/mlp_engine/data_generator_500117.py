"""
Mock up WG Bread 12 Grain 600G 500117 — Seasonal Training Data Generator

Product: Mock up Whole Grain 12 Grain 600G (500117)
Tray factor: 10 pieces/tray (verified from products table)
Lead time: 3 days
Shelf life: 16 days
Avg sales: 3.02/day (range ~1.1-4.1 depending on season — real POS data)

Features (8 inputs — no weather signal, this product is not weather-sensitive):
  [0] current_inventory / 30.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 6.0
  [3] actual_sales_rate / 6.0
  [4] monthly_multiplier (~0.38-1.37)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Order classes:
  [0] ORDER 0  - Skip / hold (overstocked, comfortable, or excess returns)
  [1] ORDER 10 - 1 tray (~3.3 days at avg, default sustaining)
  [2] ORDER 20 - 2 trays (~6.6 days at avg, emergency restock only)

Decision philosophy:
  Whole-grain 12-grain bread, low-volume — ~3.02/day with 4 deliveries/week.
  Steady-state pattern is to skip ~3-of-4 delivery slots (hence ~75% ORDER 0
  in training data). ORDER 10 = standard replenish, ORDER 20 = true
  emergency only (stock=0 + empty/near-empty pipeline).

  Peak season (multiplier > 1.1): May (1.37), Dec (1.28), Aug (1.17),
  Jul (1.11). Slow season: Apr (0.38) is the steep outlier — small-sample
  month, may be promo-distorted or genuine spring slump. The MLP will
  treat April as genuinely low unless the multiplier is later refined
  with more data.

  No weather features — this whole-grain product is not BBQ-/outdoor-
  meal-driven; demand is steady seasonal + DOW only.

  DOW shape (from real POS data, May 2025 - Apr 2026):
  Sun 1.12 peak | Wed 0.77 trough | range 47% peak-to-trough.
"""
import random
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from Application_env.ai_orchestrator.mlp_engine.multiplier_loader import load_product_multipliers

_DB_MULTS = load_product_multipliers('500117')
MONTHLY_MULTIPLIERS = _DB_MULTS['monthly']
DOW_MULTIPLIERS = _DB_MULTS['dow']
WEEK_OF_MONTH_MULTIPLIERS = _DB_MULTS['wom']
BASE_SALES = _DB_MULTS['base_avg']

NORM_INVENTORY = 30.0
NORM_SALES = 6.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 10, 20]
TRAY_FACTOR = 10


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class TwelveGrainTrainingSample:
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
    return round(base + random.gauss(0, 0.25), 1)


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
    """Realistic 3-day pipeline window for ~3.02/day product with TF=10.
    Most often 0-20 (0-2 trays scheduled in next 3 days). 30+ is rare."""
    r = random.random()
    if r < 0.30:
        return 0
    elif r < 0.65:
        return 10
    elif r < 0.90:
        return 20
    else:
        return random.choice([20, 30])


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
    3-class decision logic for 500117 [0, 10, 20].

    ORDER 0:  hold — overstocked, comfortable cover, or returns too high
    ORDER 10: default sustaining — replenish at standard rate
    ORDER 20: emergency only — stock=0 + empty pipeline, or critical near-empty
    """
    effective_demand = max(0.4, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand

    peak_season = monthly_multiplier > 1.1
    slow_season = monthly_multiplier < 0.75
    very_slow = monthly_multiplier < 0.60
    high_demand = effective_demand >= 3.5

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0: hold (overstock, sufficient cover, or excess returns) ──
    # Tightened from 18/22 to 16/20 (2026-05-14) — 500117 has 3.6x seasonal swing,
    # the wider band caused 74-piece overshoot in v1 simulation after deep April trough.
    cancel_threshold = 16 if peak_season else 20
    if effective_stock > cancel_threshold:
        return 0

    if very_slow and days_eff > 3.5:
        return 0
    elif slow_season and days_eff > 4.0:
        return 0
    elif not peak_season and days_eff > 4.5:
        return 0
    elif peak_season and days_eff > 3.5:
        return 0

    if very_high_returns and days_eff > 2.0:
        return 0

    if high_returns and days_eff > 3.0:
        return 0

    if effective_stock > 14 and monthly_multiplier < 0.85:
        return 0

    # ── ORDER 20: emergency only — stock truly depleted with no relief ─
    if current_inventory == 0 and pipeline_incoming == 0:
        if very_slow:
            return 10
        return 20

    if current_inventory == 0 and pipeline_incoming < 10 and high_demand:
        return 20

    if current_inventory < 3 and pipeline_incoming == 0:
        if very_slow:
            return 10
        return 20

    # ── ORDER 10: default sustaining (everything else) ───────
    return 10


def generate_twelve_grain_sample(month: int = None, dow: int = None) -> TwelveGrainTrainingSample:
    if month is None:
        month = random.randint(1, 12)
    if dow is None:
        dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)

    noise = random.gauss(0, 0.6)
    actual_sales = max(0.4, expected_sales + noise)

    is_holiday = random.random() < 0.05
    if month == 12 and random.random() < 0.3:
        is_holiday = True
    if month == 7 and random.random() < 0.15:
        is_holiday = True

    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()

    # Inventory distribution tuned for ~3.02/day product.
    # Most sample inventories sit 0-12 (typical operating range);
    # overstock cases (15+) intentionally less common.
    r = random.random()
    if r < 0.12:
        current_inventory = random.randint(0, 2)        # critical low → ORDER 20 candidates
    elif r < 0.32:
        current_inventory = random.randint(2, 6)        # low-typical
    elif r < 0.58:
        current_inventory = random.randint(5, 11)       # typical operating range
    elif r < 0.78:
        current_inventory = random.randint(8, 14)       # comfortable
    elif r < 0.90:
        current_inventory = random.randint(13, 19)      # high (likely ORDER 0)
    else:
        current_inventory = random.randint(18, 26)      # overstock (definite ORDER 0)

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate
    )

    return TwelveGrainTrainingSample(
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


def generate_twelve_grain_training_data(count: int = 50000) -> List[TwelveGrainTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_twelve_grain_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_twelve_grain_sample())

    random.shuffle(samples)
    return samples[:count]


def twelve_grain_samples_to_tensors(samples: List[TwelveGrainTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with 12 Grain normalization.
    MUST match PRODUCT_CONFIGS['500117']['norm'] in mlp_inventory_bridge.py.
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

    decision_to_class = {0: 0, 10: 1, 20: 2}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_twelve_grain_class_distribution(samples: List[TwelveGrainTrainingSample]) -> dict:
    counts = {0: 0, 10: 0, 20: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("MOCK UP WG BREAD 12 GRAIN 600G 500117 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 3 days | Shelf: 16 days")
    print(f"8 inputs (no weather signal — not weather-sensitive)")
    print("=" * 60)

    print("\nExpected sales by month (Saturday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 5)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_twelve_grain_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_twelve_grain_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = twelve_grain_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, "
              f"decision=ORDER {s.decision}")
