"""
Mock up Bread 100% WW 675G 500103 — Seasonal Training Data Generator

Product: Mock up Bread 100 PCT WW 675G (500103)
Tray factor: 10 pieces/tray
Lead time: 3 days
Shelf life: 12 days
Avg sales: 5.16/day (range ~3.4-7.3 depending on season)

Features (8 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0
  [3] actual_sales_rate / 10.0
  [4] monthly_multiplier (~0.65-1.40)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Order classes (v2 — full trays only, half-tray class dropped 2026-07-31):
  [0] ORDER 0  - Skip / hold
  [1] ORDER 10 - 1 tray (~1.9 days at avg)
  [2] ORDER 20 - 2 trays (~3.8 days at avg, emergency/peak)

Decision philosophy:
  Moderate seasonal product — 2.2x swing between Jun peak (7.3/day)
  and Dec trough (3.4/day). Two peaks: summer (Jun 1.40x) and Oct (1.27x).
  Two troughs: Sep (0.71x) and Dec (0.65x).

  At 5.2/day avg with 4 deliveries/week, ORDER 10 (1 tray) covers ~1.9 days
  as the workhorse and ORDER 20 (2 trays) covers emergencies and peak surges.
  v2 drops the half-tray: old ORDER-5 territory redistributed coverage-based
  (split proven on 500109/500110) — trim/high-returns/well-covered → HOLD 0,
  genuine replenishment → ORDER 10.

  Moderate seasonal awareness: slow-season damper for Sep/Dec troughs
  (mult < 0.75) to prevent overstock, but no extreme regime changes.
"""
import random
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np


# Derived from real seasonal_data_entry for 500103 at store 70012004
# 189 data points, overall avg 5.16/day
# Apr interpolated via cubic spline (Mar 0.81 → May 1.14)
MONTHLY_MULTIPLIERS = {
    1: 0.95, 2: 0.90, 3: 0.81, 4: 0.97,
    5: 1.14, 6: 1.41, 7: 1.20, 8: 0.81,
    9: 0.71, 10: 1.28, 11: 0.87, 12: 0.66
}

DOW_MULTIPLIERS = {
    0: 1.02,  # Mon: 5.3/5.16
    1: 1.11,  # Tue: 5.7/5.16
    2: 0.85,  # Wed: 4.4/5.16
    3: 0.96,  # Thu: 5.0/5.16
    4: 1.06,  # Fri: 5.5/5.16
    5: 0.93,  # Sat: 4.8/5.16
    6: 1.07,  # Sun: 5.5/5.16
}

BASE_SALES = 5.16

# Normalization constants (must match PRODUCT_CONFIGS in mlp_inventory_bridge.py)
NORM_INVENTORY = 50.0
NORM_SALES = 10.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 10, 20]
TRAY_FACTOR = 10

# Week-of-month multipliers — intra-month demand variance from daily_sales_log
WEEK_OF_MONTH_MULTIPLIERS = {
    1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
    2:  {1: 1.14, 2: 0.90, 3: 1.24, 4: 0.58},  # Feb [DATA]
    3:  {1: 0.60, 2: 0.72, 3: 1.06, 4: 1.50},  # Mar [DATA]
    4:  {1: 0.87, 2: 0.81, 3: 1.15, 4: 1.04},  # Apr [INTERP Feb+Mar]
    5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
    6:  {1: 0.91, 2: 0.98, 3: 1.01, 4: 1.08},  # Jun [DATA]
    7:  {1: 0.83, 2: 1.10, 3: 0.55, 4: 1.29},  # Jul [DATA]
    8:  {1: 0.75, 2: 1.10, 3: 0.75, 4: 1.92},  # Aug [DATA]
    9:  {1: 1.13, 2: 1.00, 3: 1.00, 4: 0.89},  # Sep [DATA]
    10: {1: 1.25, 2: 0.82, 3: 1.00, 4: 0.79},  # Oct [DATA]
    11: {1: 1.29, 2: 0.83, 3: 0.89, 4: 1.00},  # Nov [DATA]
    12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class WWTrainingSample:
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
    """Pipeline values in order-class multiples (matching WW MLP outputs)."""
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
    Decision logic for Mock up Bread 100% WW 500103 (v2, 3-class).

    Moderate seasonal product: 2.2x swing (Jun peak → Dec trough).
    TF 10, lead time 3 days, shelf life 12 days.
    Order classes: [0, 10, 20]
      - 0  = skip/cancel
      - 10 = 1 tray (~1.9 days at avg, ~1.4 days at peak)
      - 20 = 2 trays (~3.8 days at avg, ~2.7 days at peak)

    v2 (2026-07-31): half-tray ORDER 5 dropped; territory redistributed
    coverage-based per the 500109/500110 split. Lessons pre-applied:
      - returns holds require days_eff > 3 (never starve at thin coverage)
      - slow-season single boundary at 4.0 days (Dec stockout history says
        don't over-hold the troughs; 500109 Jan says don't go leaner than 4)
      - hold ceiling 5.0/5.5 days — trays here are thin (~1.9d each) so
      　the ceiling matters more than it did for bagels
    """
    effective_demand = max(0.5, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand
    days_current = current_inventory / effective_demand

    peak_season = monthly_multiplier > 1.10    # May, Jun, Jul, Oct
    slow_season = monthly_multiplier < 0.75    # Sep, Dec
    moderate_season = not peak_season and not slow_season
    high_demand = effective_demand >= 5.5
    very_high_demand = effective_demand >= 7.0
    hot_peak = monthly_multiplier > 1.30       # Jun only — highest demand month

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    # ── ORDER 0: Well-stocked / trim territory ────────────────────
    if effective_stock > 35:
        return 0

    # Blanket cancel requires the shelf itself to be non-empty: at
    # days_current < 1 the hold bets entirely on one other delivery, and
    # mutual cross-date cancels then starve Dec (thin 10-pc trays make the
    # pipeline quantum ~= the 6d cap, so this band flaps). True floods are
    # already caught by effective_stock > 35 above.
    if days_eff > 6 and days_current >= 1.0:
        return 0

    # Returns guardrails: hold ONLY above 3 days coverage — below that a
    # returns spike must not starve the store (500109 cascade lesson)
    if very_high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    if high_returns and days_eff > 3 and days_current >= 1.0:
        return 0

    if current_inventory > 20 and pipeline_incoming > 10:
        return 0

    # Slow season: cancel but less aggressively (sim showed stockouts in Dec)
    if slow_season and effective_stock > 25:
        return 0

    if slow_season and days_eff > 5.5 and days_current >= 1.0:
        return 0

    # Hold ceiling: order down to ~5 days coverage (500110 lesson — the old
    # 4.5 trim band under-orders once half-tray top-ups are gone)
    # ALL days-based holds carry the days_current guard: an empty shelf must
    # never be held on the strength of other pending deliveries (they cancel
    # each other in a dance — the Dec starvation mechanism, 3 sim runs deep)
    trim_threshold = 5.5 if peak_season else 5.0
    if days_eff > trim_threshold and days_current >= 1.0:
        return 0

    # ── ORDER 20: Emergency / peak surge ──────────────────────────
    if current_inventory == 0 and pipeline_incoming == 0:
        return 20

    # Desperation catch-up (all seasons): under 1.5 days of total coverage a
    # single thin tray just lands back on the edge — order two (Dec/Aug lesson)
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

    # Peak season with low coverage: ORDER 20 to keep up
    if peak_season and days_eff < 2.0 and high_demand:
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

    # Slow season: replenish a full tray under ~4.5 days coverage (Dec cascade)
    # (the >4.0d slow-season case already held above)
    if slow_season and days_eff <= 5.5:
        return 10

    # Default: coverage is below the trim threshold and nothing held → order

    return 10


def generate_ww_sample(month: int = None, dow: int = None) -> WWTrainingSample:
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

    return WWTrainingSample(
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


def generate_ww_training_data(count: int = 50000) -> List[WWTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_ww_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_ww_sample())

    random.shuffle(samples)
    return samples[:count]


def ww_samples_to_tensors(samples: List[WWTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with WW normalization.
    MUST match PRODUCT_CONFIGS['500103']['norm'] in mlp_inventory_bridge.py.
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


def get_ww_class_distribution(samples: List[WWTrainingSample]) -> dict:
    counts = {0: 0, 10: 0, 20: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("MOCK UP BREAD 100% WW 500103 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 3 days | Shelf: 12 days")
    print("=" * 60)

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_ww_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_ww_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = ww_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
