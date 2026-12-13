"""
Seasonal-Aware Training Data Generator for English Muffin MLP v2.0 — BINARY

SKU 500113 — Mock up English Muffin Extra Crisp 6PK
  - Tray Factor 18 -> ORDER classes: [0, 18] (2 classes — BINARY)
  - Base sales ~5.25/day avg → weekly demand ~37
  - One tray (18) covers ~3.4 days at avg demand
  - Target: 18/week (1 tray) in winter, 36/week (2 trays) in summer
  - 4 delivery slots/week → MLP decides cancel/order per slot
  - 12-day shelf life, 3-day lead time
  - Multipliers loaded from DB (product_monthly/dow/wom_multipliers)

Features (8 inputs — same architecture as all other product MLPs):
  [0] current_inventory / 50.0    (moderate ceiling)
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 12.0  (scaled for muffin demand range)
  [3] actual_sales_rate / 12.0
  [4] monthly_multiplier           (~0.60-1.35)
  [5] is_holiday                   (0 or 1)
  [6] pipeline_incoming / 80.0     (pipeline resolution)
  [7] returns_rate / 20.0          (recent return rate 0-15%)

Decision philosophy (TF 18, 2 classes — v2.0 BINARY):
  - ORDER 0:  Cancel this delivery slot. Stock + pipeline sufficient.
  - ORDER 18: Fire this delivery slot. Need one tray.

  Weekly throughput targets:
    Deep winter (Dec 0.60, Jan 0.70): ~21/week demand → 18/week (1 tray)
    Low season (Feb 0.62, Mar 0.78): ~25/week → 18/week
    Normal (Apr, Jun, Oct, Nov): ~35/week → 36/week (2 trays)
    Peak (May 1.28, Jul 1.29, Aug 1.35, Sep 1.17): ~45/week → 36/week

  With 4 slots/week, cancelling 2-3 slots is normal.
  12-day shelf: overstock in winter is very dangerous.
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

SKU = '500113'
STORE_ID = '70012004'
PRODUCT_NAME = 'Mock up English Muffin Extra Crisp 6PK'
SHELF_LIFE_DAYS = 12
LEAD_TIME_DAYS = 3
TRAY_FACTOR = 18
ORDER_CLASSES = [0, 18]

# Normalization constants (MUST match inference)
NORM_INVENTORY = 50.0
NORM_SALES = 12.0
NORM_PIPELINE = 80.0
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
    base_avg = float(result[0]) if result and result[0] else 5.25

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
class MuffinTrainingSample:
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
    English muffin returns — same risk as bread (12-day shelf life).
    Winter months with low demand (0.60x) create high stale risk.
    Distribution mirrors bread products.
    """
    r = random.random()
    if r < 0.40:
        return round(random.uniform(0.0, 2.0), 1)
    elif r < 0.65:
        return round(random.uniform(2.0, 5.0), 1)
    elif r < 0.80:
        return round(random.uniform(5.0, 8.0), 1)
    elif r < 0.93:
        return round(random.uniform(8.0, 12.0), 1)
    else:
        return round(random.uniform(12.0, 15.0), 1)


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
    BINARY decision logic for English Muffin (TF 18) — v2.0

    Simple question: should this delivery slot fire (18) or cancel (0)?

    With 4 delivery slots/week and ~5.3/day demand:
      - Winter (~3/day, 21/week): fire 1 slot/week → 18/week
      - Normal (~5/day, 35/week): fire 2 slots/week → 36/week
      - Peak (~7/day, 49/week): fire 2-3 slots/week → 36-54/week

    12-day shelf life: one tray (18) at 3/day demand = 6 days to sell,
    leaving only 6 days of margin before expiry. Overstock kills.

    Key metric: days_eff = (inventory + pipeline) / expected_demand
      - days_eff < 3: ORDER 18 (need stock within lead time)
      - days_eff 3-5: season-dependent (peak=order, winter=cancel)
      - days_eff > 5: ORDER 0 (enough stock, don't risk stales)
    """
    effective_demand = max(1.0, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand

    peak_season = monthly_multiplier > 1.15    # May-Sep
    low_season = monthly_multiplier < 0.80     # Dec, Jan, Feb, Mar
    deep_winter = monthly_multiplier < 0.70    # Dec (0.60), Feb (0.62)

    high_returns = returns_rate > 7.0
    very_high_returns = returns_rate > 11.0

    # ═══ ALWAYS CANCEL — too much stock ═════════════════════════════
    # 12-day shelf: anything past ~6 days coverage risks stales
    if deep_winter and days_eff > 5.0:
        return 0
    if low_season and days_eff > 5.5:
        return 0
    if days_eff > 6.0:
        return 0

    # Absolute stock thresholds (12-day shelf)
    if deep_winter and effective_stock > 20:
        return 0
    if low_season and effective_stock > 25:
        return 0
    if effective_stock > 38:
        return 0

    # High returns -> cancel earlier
    if very_high_returns and days_eff > 4.0:
        return 0
    if high_returns and days_eff > 4.5:
        return 0

    # ══��� ALWAYS ORDER — critically low ══════════════════════════════
    if current_inventory <= 3 and pipeline_incoming == 0:
        return 18
    if days_eff < 1.5:
        return 18

    # ═══ PEAK SEASON — order more aggressively ══════════════════════
    if peak_season:
        # Peak: order if days_eff < 5.5 (fire ~3 slots/week)
        if days_eff < 5.5:
            return 18
        return 0

    # ═══ LOW SEASON / DEEP WINTER — cancel aggressively ═════════════
    if deep_winter:
        # Deep winter: 18 covers 6 days at 3/day → fire 1-2 slots/week
        # Need days_eff 5.5 to catch transition months (Oct/Mar/Dec)
        if days_eff < 5.5:
            return 18
        return 0

    if low_season:
        # Low: fire 1-2 slots/week
        if days_eff < 5.5:
            return 18
        return 0

    # ═══ NORMAL SEASON — balanced ═══════════════════════════════════
    # Normal: fire 2-3 slots/week (~36-54/week for ~35/week demand)
    if days_eff < 6.0:
        return 18
    return 0


def generate_pipeline_incoming():
    """
    Pipeline incoming for TF 18 binary model, 3-day lead time.
    With binary [0, 18], pipeline is 0 or multiples of 18.
    Most often 0 or 18 (since we cancel most slots).
    """
    r = random.random()
    if r < 0.40:
        return 0
    elif r < 0.75:
        return 18
    elif r < 0.92:
        return 36
    else:
        return 54


def generate_sample(month: int = None, dow: int = None) -> MuffinTrainingSample:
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

    # Inventory distribution — realistic for 5/day demand, 12-day shelf
    # Stock rarely exceeds 40 (would expire), usually 0-25 range
    r = random.random()
    if r < 0.10:
        current_inventory = random.randint(0, 2)
    elif r < 0.25:
        current_inventory = random.randint(3, 8)
    elif r < 0.50:
        current_inventory = random.randint(5, 15)
    elif r < 0.70:
        current_inventory = random.randint(10, 22)
    elif r < 0.85:
        current_inventory = random.randint(18, 30)
    elif r < 0.95:
        current_inventory = random.randint(25, 40)
    else:
        current_inventory = random.randint(0, 35)

    decision = get_correct_decision(
        current_inventory, expected_sales, actual_sales,
        monthly_mult, is_holiday, dow, pipeline_incoming,
        returns_rate
    )

    return MuffinTrainingSample(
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


def generate_training_data(count: int = 50000) -> List[MuffinTrainingSample]:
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


def samples_to_tensors(samples: List[MuffinTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with muffin-specific normalization.

    Features (MUST match inference):
      [0] inventory / 50.0
      [1] day_of_week / 6.0
      [2] expected_daily_sales / 12.0
      [3] actual_sales_rate / 12.0
      [4] monthly_multiplier
      [5] is_holiday (0 or 1)
      [6] pipeline_incoming / 80.0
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


def get_class_distribution(samples: List[MuffinTrainingSample]) -> dict:
    counts = {c: 0 for c in ORDER_CLASSES}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    mults = _get_mults()

    print("=" * 60)
    print(f"ENGLISH MUFFIN TRAINING DATA GENERATOR v1.0 (TF {TRAY_FACTOR})")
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

    print(f"\nSeasonal swing: {max(mults['monthly'].values()):.2f}x peak / "
          f"{min(mults['monthly'].values()):.2f}x trough = "
          f"{max(mults['monthly'].values())/min(mults['monthly'].values()):.1f}x range")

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
