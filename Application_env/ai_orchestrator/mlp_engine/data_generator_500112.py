"""
Seasonal-Aware Training Data Generator for Tortilla MLP v2.0

SKU 500112 — Mock up Tortilla Original 10IN 10PK
  - Tray Factor 12 -> ORDER classes: [0, 12, 24] (3 classes)
  - Base sales ~7.55/day avg
  - 40-day shelf life (vs 12-day bread) — expiration rarely a concern
  - 3-day lead time, 4 deliveries/week (Mon, Tue, Thu, Fri)
  - Relatively stable year-round with mild June dip (0.76)
  - Multipliers loaded from DB (product_monthly/dow/wom_multipliers)

Features (8 inputs — same architecture as all other product MLPs):
  [0] current_inventory / 60.0    (tortilla ceiling — moves fast but stacks)
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 15.0  (scaled for tortilla demand)
  [3] actual_sales_rate / 15.0
  [4] monthly_multiplier           (~0.76-1.17)
  [5] is_holiday                   (0 or 1)
  [6] pipeline_incoming / 100.0    (pipeline resolution)
  [7] returns_rate / 20.0          (recent return rate 0-15%)

Decision philosophy (TF 12, 3 classes — v2.0):
  - ORDER 0:  Well-stocked, 40d shelf means generous hold threshold
  - ORDER 12: Standard order (1 tray) — sustaining flow, light top-up
  - ORDER 24: Max order (2 trays, ~3 days of demand) — urgency / low stock

  With 4 deliveries/week, max capacity = 96/week vs ~53/week demand.
  Two trays per slot is sufficient for any scenario including recovery
  from stockouts. Prevents the over-ordering seen with higher classes.

  40-day shelf life key insight: overstock penalty is very low (product
  almost never expires on shelf), so the MLP should lean toward ordering
  to maintain fill rate rather than aggressively cancelling. The main
  risk is shelf space, not waste.
"""
import os
import random
import math
from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional
import numpy as np

# ── DB connection ──────────────────────────────────────────────────
DB_URL = os.environ.get(
    "DEMO_DATABASE_URL",
    "postgresql://postgres:CHANGE_ME@localhost:5432/bread_orders"
)

SKU = '500112'
STORE_ID = '70012004'
PRODUCT_NAME = 'Mock up Tortilla Original 10IN 10PK'
SHELF_LIFE_DAYS = 40
LEAD_TIME_DAYS = 3
TRAY_FACTOR = 12
ORDER_CLASSES = [0, 12, 24]

# Normalization constants (MUST match inference)
NORM_INVENTORY = 60.0
NORM_SALES = 15.0
NORM_PIPELINE = 100.0
NORM_RETURNS = 20.0


def load_multipliers_from_db(sku: str = SKU, store_id: str = STORE_ID) -> dict:
    """
    Load all multipliers from DB tables populated by build_forecast_from_sales.py.
    Returns dict with keys: monthly, dow, wom, base_avg.
    """
    import psycopg2

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    # Monthly multipliers
    cur.execute("""
        SELECT month, multiplier FROM product_monthly_multipliers
        WHERE sku = %s AND store_id = %s ORDER BY month
    """, (sku, store_id))
    monthly = {row[0]: float(row[1]) for row in cur.fetchall()}

    # DOW multipliers
    cur.execute("""
        SELECT day_of_week, multiplier FROM product_dow_multipliers
        WHERE sku = %s AND store_id = %s ORDER BY day_of_week
    """, (sku, store_id))
    dow = {row[0]: float(row[1]) for row in cur.fetchall()}

    # WOM multipliers
    cur.execute("""
        SELECT month, week, multiplier FROM product_wom_multipliers
        WHERE sku = %s AND store_id = %s ORDER BY month, week
    """, (sku, store_id))
    wom = {}
    for row in cur.fetchall():
        m, w, mult = int(row[0]), int(row[1]), float(row[2])
        if m not in wom:
            wom[m] = {}
        wom[m][w] = mult

    # Base average from seasonal_pattern
    cur.execute("""
        SELECT AVG(base_avg) FROM seasonal_pattern
        WHERE sku = %s AND store_id = %s
    """, (sku, store_id))
    result = cur.fetchone()
    base_avg = float(result[0]) if result and result[0] else 7.55

    conn.close()

    # Validate completeness
    assert len(monthly) == 12, f"Expected 12 monthly multipliers, got {len(monthly)}"
    assert len(dow) == 7, f"Expected 7 DOW multipliers, got {len(dow)}"
    assert len(wom) == 12, f"Expected 12 WOM months, got {len(wom)}"

    return {
        'monthly': monthly,
        'dow': dow,
        'wom': wom,
        'base_avg': round(base_avg, 2),
    }


# ── Load multipliers at module level ──────────────────────────────
# Lazy-loaded: call _get_mults() to access
_CACHED_MULTS: Optional[dict] = None


def _get_mults() -> dict:
    global _CACHED_MULTS
    if _CACHED_MULTS is None:
        _CACHED_MULTS = load_multipliers_from_db()
        print(f"  Loaded multipliers from DB for {SKU}")
        print(f"  Base avg: {_CACHED_MULTS['base_avg']}/day")
        print(f"  Monthly range: {min(_CACHED_MULTS['monthly'].values()):.2f} - "
              f"{max(_CACHED_MULTS['monthly'].values()):.2f}")
    return _CACHED_MULTS


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class TortillaTrainingSample:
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
    mults = _get_mults()
    monthly_mult = mults['monthly'].get(month, 1.0)
    dow_mult = mults['dow'].get(dow, 1.0)
    week = get_week_of_month(day_of_month)
    week_mult = mults['wom'].get(month, {}).get(week, 1.0)
    base = mults['base_avg'] * monthly_mult * dow_mult * week_mult
    return round(base + random.gauss(0, 0.4), 1)


def generate_returns_rate() -> float:
    """
    Tortilla returns are LOW — 40-day shelf life means almost nothing
    comes back stale. Distribution skewed heavily toward 0-2%.
    """
    r = random.random()
    if r < 0.60:
        return round(random.uniform(0.0, 1.0), 1)
    elif r < 0.80:
        return round(random.uniform(1.0, 3.0), 1)
    elif r < 0.92:
        return round(random.uniform(3.0, 5.0), 1)
    elif r < 0.97:
        return round(random.uniform(5.0, 8.0), 1)
    else:
        return round(random.uniform(8.0, 12.0), 1)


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
    Decision logic for Mock up Tortilla (TF 12) — v2.0 (3 classes)

    Key difference from bread: 40-day shelf life means overstock penalty
    is negligible. The MLP should prioritize fill rate over waste avoidance.
    Cancel threshold is therefore higher (more stock tolerated before hold).

    ORDER classes: [0, 12, 24]
    Demand ~7.55/day avg, 4 deliveries/week.
    Lead time: 3 days.
    Max capacity: 96/week (4 slots × 24) vs ~53/week demand.
    """
    effective_demand = max(1.0, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand

    peak_season = monthly_multiplier > 1.10
    low_season = monthly_multiplier < 0.85
    high_demand = effective_demand >= 9.0

    high_returns = returns_rate > 6.0
    very_high_returns = returns_rate > 10.0

    # ═══ ORDER 0 — cancel ═══════════════════════════════════════════
    # 40-day shelf life: generous thresholds — product won't expire
    # But with max 24/slot, cancels must be selective to avoid shortfall
    if low_season:
        cancel_threshold = 60
        cancel_days = 9
    elif peak_season:
        cancel_threshold = 50
        cancel_days = 7
    else:
        cancel_threshold = 55
        cancel_days = 8

    if effective_stock > cancel_threshold and days_eff > cancel_days:
        return 0

    # Both inventory and pipeline heavy
    if current_inventory > 40 and pipeline_incoming > 30:
        return 0
    if current_inventory > 30 and pipeline_incoming > 40:
        return 0

    # Returns-based cancel (rare for tortillas, but honor it)
    if very_high_returns and days_eff > 6.0:
        return 0

    # ═══ ORDER 24 — max order (2 trays) ═════════════════════════════
    # Emergency: near-empty shelves
    if current_inventory == 0 and pipeline_incoming == 0:
        return 24
    if current_inventory == 0 and pipeline_incoming < 12:
        return 24
    if current_inventory < 5 and pipeline_incoming < 12:
        return 24

    # Peak season urgency
    if peak_season and days_eff < 4.0:
        return 24
    if peak_season and high_demand and current_inventory < 15:
        return 24

    # Normal/low urgency — wider band to prevent chronic under-ordering
    # 4 deliveries/week: need ~25% of slots at 24 to hit 60/week target
    if days_eff < 3.5:
        return 24
    if current_inventory < 10 and pipeline_incoming < 12:
        return 24
    if current_inventory < 15 and pipeline_incoming < 24 and high_demand:
        return 24

    # Low season: slightly tighter
    if low_season and days_eff < 3.0:
        return 24

    # ═══ ORDER 12 — standard order (1 tray) ═════════════════════════
    # Workhorse: 12/slot × 4 slots = 48/week, plus 24s above = ~60/week
    # High returns trim
    if high_returns and days_eff > 5.5:
        return 0

    return 12


def generate_pipeline_incoming():
    """Pipeline incoming for TF 12 product, 3-day lead time, max 24/slot."""
    r = random.random()
    if r < 0.15:
        return 0
    elif r < 0.35:
        return 12
    elif r < 0.60:
        return random.choice([12, 24])
    elif r < 0.80:
        return random.choice([24, 36])
    else:
        return random.choice([36, 48])


def generate_sample(month: int = None, dow: int = None) -> TortillaTrainingSample:
    if month is None:
        month = random.randint(1, 12)
    if dow is None:
        dow = random.randint(0, 6)
    day_of_month = random.randint(1, 28)

    mults = _get_mults()
    monthly_mult = mults['monthly'].get(month, 1.0)
    expected_sales = get_expected_sales(month, dow, day_of_month)

    noise = random.gauss(0, 1.5)
    actual_sales = max(1.0, expected_sales + noise)

    is_holiday = random.random() < 0.05
    if month == 12 and random.random() < 0.3:
        is_holiday = True
    if month == 7 and random.random() < 0.15:
        is_holiday = True

    pipeline_incoming = generate_pipeline_incoming()
    returns_rate = generate_returns_rate()

    # Inventory distribution — tortillas stack well, wider range
    r = random.random()
    if r < 0.05:
        current_inventory = random.randint(0, 3)
    elif r < 0.10:
        current_inventory = random.randint(4, 8)
    elif r < 0.20:
        current_inventory = random.randint(30, 55)
    elif r < 0.30:
        current_inventory = random.randint(20, 40)
    elif r < 0.55:
        current_inventory = random.randint(12, 30)
    elif r < 0.75:
        current_inventory = random.randint(8, 20)
    else:
        base = max(4, int(expected_sales * random.uniform(1.5, 4.0)))
        current_inventory = max(1, min(60, base + random.randint(-5, 5)))

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate
    )

    return TortillaTrainingSample(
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


def generate_training_data(count: int = 50000) -> List[TortillaTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_sample())

    random.shuffle(samples)
    return samples[:count]


def samples_to_tensors(samples: List[TortillaTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with tortilla-specific normalization.

    Features (MUST match inference):
      [0] inventory / 60.0
      [1] day_of_week / 6.0
      [2] expected_daily_sales / 15.0
      [3] actual_sales_rate / 15.0
      [4] monthly_multiplier
      [5] is_holiday (0 or 1)
      [6] pipeline_incoming / 100.0
      [7] returns_rate / 20.0
    """
    X = np.array([
        [
            s.current_inventory / NORM_INVENTORY,
            s.day_of_week / 6.0,
            s.expected_daily_sales / NORM_SALES,
            s.actual_sales_rate / NORM_SALES,
            s.monthly_multiplier,
            float(s.is_holiday),
            s.pipeline_incoming / NORM_PIPELINE,
            s.returns_rate / NORM_RETURNS,
        ]
        for s in samples
    ], dtype=np.float32)

    decision_to_class = {v: i for i, v in enumerate(ORDER_CLASSES)}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_class_distribution(samples: List[TortillaTrainingSample]) -> dict:
    counts = {c: 0 for c in ORDER_CLASSES}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    mults = _get_mults()

    print("=" * 60)
    print(f"TORTILLA TRAINING DATA GENERATOR v2.0 (TF {TRAY_FACTOR})")
    print(f"SKU {SKU} — {PRODUCT_NAME}")
    print(f"Order classes: {ORDER_CLASSES}  ({len(ORDER_CLASSES)} classes)")
    print(f"Shelf life: {SHELF_LIFE_DAYS} days | Lead time: {LEAD_TIME_DAYS} days")
    print(f"Base sales: {mults['base_avg']}/day (from DB)")
    print(f"Normalization: inv/{NORM_INVENTORY}, sales/{NORM_SALES}, "
          f"pipeline/{NORM_PIPELINE}")
    print("=" * 60)

    print("\nMultipliers from DB:")
    print("  Monthly:", {m: f"{v:.2f}" for m, v in sorted(mults['monthly'].items())})
    print("  DOW:", {d: f"{v:.2f}" for d, v in sorted(mults['dow'].items())})

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = mults['monthly'][month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}  (8 features)")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
