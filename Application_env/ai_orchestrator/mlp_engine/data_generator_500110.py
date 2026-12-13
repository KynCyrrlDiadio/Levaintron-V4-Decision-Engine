"""
Mock up Bagels Original 6PK 500110 — Seasonal Training Data Generator

Product: Mock up Bagels Original 6PK (500110)
Tray factor: 12 pieces/tray
Lead time: 3 days
Shelf life: 16 days
Avg sales: 4.02/day (range ~2.9-4.7 depending on season)

Features (8 inputs — no weather signal, bagels are not weather-sensitive):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0
  [3] actual_sales_rate / 10.0
  [4] monthly_multiplier (~0.71-1.17)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Order classes (v2 — full trays only, half-tray class dropped 2026-07-31):
  [0] ORDER 0  - Skip / hold
  [1] ORDER 12 - 1 tray (~3.0 days at avg)
  [2] ORDER 24 - 2 trays (~6.0 days at avg, emergency/peak)

Decision philosophy:
  Very identical sibling of 500109 (Bagels Everything 6PK) — same Mock up
  bagel family, same TF=12, same lead time. Volume is ~11% lower
  (4.02 vs 4.53/day) so each order class buys slightly more days of coverage.
  v2 drops the half-tray class: the old ORDER-6 territory is redistributed
  coverage-based — trim/high-returns/well-covered cases → HOLD 0, genuine
  replenishment cases → ORDER 12.

  Seasonal swing 1.65x (Apr 0.71 trough to Dec 1.17 peak) — comparable
  stability to 500109's 1.6x. Two mild peaks: Jan (1.16) and Dec (1.17).
  One outlier trough: Apr (0.71).

  DOW shape: Tue (1.11) and Sun (1.10) lead, Wed (0.84) trough.
  Strong weekend pull, classic bagel curve.

  Known data caveats (multipliers baked in as-is per DB):
    - Apr monthly = 0.71 driven by 7 days of sparse data including
      Apr 14-15 = 1 piece each (likely under-counted or stockout).
      MLP will treat April as genuinely slow season — neutralize the
      DB row if more April data later contradicts this.
    - Jun W3 = 1.58 driven by a 5-day promo-shaped cluster
      (Jun 13-17 = 7,7,7,7,9). If that bump was a one-off promo not
      an annual pattern, every 3rd week of June will over-order ~58%.
      Easy reversal:
        UPDATE product_wom_multipliers SET multiplier = 1.0
        WHERE sku = '500110' AND month = 6 AND week = 3;
    - 4 months (Jan, Apr, May, Dec) are [FLAT] — under the 14-day
      data threshold, defaulting to 1.0 across all WOM cells.

Multipliers are loaded from Postgres (populated by
build_forecast_from_sales.py). Single source of truth — no drift between
DB and hardcoded values. Note: 500110's daily_sales_log rows live under
    Multipliers are loaded from the DB under store_id='70012004' (the only store id in use).
"""
import random
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from Application_env.ai_orchestrator.mlp_engine.multiplier_loader import load_product_multipliers

# v3 (2026-11-11): 4-class half-tray head [0, 6, 12, 18]. Multipliers come from
# the DB tables rebuilt from daily_sales_log (incl. Aug–Nov 2026 partial sheets)
# via multiplier_loader — no hardcoded values.
_DB_MULTS = load_product_multipliers('500110', store_id='70012004')
MONTHLY_MULTIPLIERS = _DB_MULTS['monthly']
DOW_MULTIPLIERS = _DB_MULTS['dow']
WEEK_OF_MONTH_MULTIPLIERS = _DB_MULTS['wom']
BASE_SALES = _DB_MULTS['base_avg']

NORM_INVENTORY = 50.0
NORM_SALES = 10.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0
NORM_DOW = 6.0

ORDER_CLASSES = [0, 6, 12, 18]
TRAY_FACTOR = 12


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


@dataclass
class BagelsOriginalTrainingSample:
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
    """Pipeline values in order-class multiples (v3 half-tray classes 0/6/12/18,
    stacked across consecutive delivery dates)."""
    r = random.random()
    if r < 0.20:
        return 0
    elif r < 0.32:
        return 6
    elif r < 0.60:
        return 12
    elif r < 0.78:
        return 18
    elif r < 0.90:
        return 24
    elif r < 0.96:
        return 30
    else:
        return 36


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
    Decision logic for Mock up Bagels Original 500110 (v3, 4-class half-tray).

    TF 12, lead time 3 days, shelf life 12 days (sim) / 16 (prod tagging).
    Order classes: [0, 6, 12, 18]
      - 0  = hold / cancel
      - 6  = half tray: top-up band between replenish threshold and hold
             ceiling (never the answer to a nearly-empty shelf)
      - 12 = 1 tray: standard replenishment (the workhorse)
      - 18 = 1.5 trays: empty shelf / surge (replaces v2's 24)

    v3 (2026-11-11): rebuilt on the Aug–Nov 2026 partial sheets. Keeps the
    v2 lessons: returns holds need > 3 days coverage, slow-season boundary
    >= 4.0 d, hold ceiling 5.0 d (peak 5.5), and adds the playbook's
    anti-starvation guard (`days_current >= 1.0` on every days-based hold).
    """
    effective_demand = max(0.5, expected_daily_sales)
    if is_holiday:
        effective_demand *= 1.3

    effective_stock = current_inventory + pipeline_incoming
    days_eff = effective_stock / effective_demand
    days_current = current_inventory / effective_demand

    peak_season = monthly_multiplier > 1.15
    slow_season = monthly_multiplier < 0.88
    moderate_season = not peak_season and not slow_season
    high_demand = effective_demand >= 5.0
    very_high_demand = effective_demand >= 6.0

    high_returns = returns_rate > 8.0
    very_high_returns = returns_rate > 12.0

    shelf_ok = days_current >= 1.0          # anti-starvation guard
    # v3.2: slow-season ceiling 6.0 — reorder-point floor is lead 3 d + a
    # tray's worth of demand (12/2.8 ≈ 4 d at the Apr/Jan trough) — 5.0 held
    # at 5.2 d coverage, the Fri→Mon gap drained the shelf, emergency flood.
    trim_threshold = 6.0 if slow_season else (5.5 if peak_season else 5.0)

    # ── ORDER 0: pure quantity caps (unguarded) ───────────────────
    if effective_stock > 35:
        return 0
    if current_inventory > 18 and pipeline_incoming > 12:
        return 0

    # ── ORDER 0: days-based holds (guarded by shelf_ok) ───────────
    if shelf_ok:
        if slow_season and effective_stock > 22:
            return 0
        if days_eff > 6:
            return 0
        if very_high_returns and days_eff > 3:
            return 0
        if slow_season and days_eff > trim_threshold:
            return 0
        if days_eff > trim_threshold:
            return 0

    # v3.3b: an empty shelf with a big pipeline FALLS THROUGH to the full-tray
    # tiers below (playbook anti-starvation rule). v3.1/v3.2 routed it to a
    # half tray, and consecutive dates each saw the next date's 6 as cover →
    # a chain of 6s → April trough (500110 sim: Apr 1–8 got 0,0,0,6,6). The
    # slow-season quantity cap is shelf-guarded too, else inv 1 + pipe 24 → 0.

    # ── ORDER 18: empty shelf / surge ─────────────────────────────
    # v3.1: 30k sim graded C (32 stockout days, Jun/Dec worst) with the
    # leaner v3.0 tiers — the 3-day Fri→Mon gap at 5+/day needs 1.5 trays.
    if current_inventory == 0 and pipeline_incoming == 0:
        return 18
    if current_inventory == 0 and pipeline_incoming < 12 and high_demand:
        return 18
    if current_inventory < 3 and pipeline_incoming < 12:
        return 18
    if current_inventory < 6 and pipeline_incoming == 0 and high_demand:
        return 18
    if peak_season and days_eff < 2.5:
        return 18
    if high_demand and days_eff < 2.0:
        return 18

    # ── ORDER 12: standard replenishment (v3.1: v2's 4.0 d thresholds) ──
    if current_inventory < 3 and pipeline_incoming >= 12:
        return 12
    if current_inventory < 6 and pipeline_incoming < 12:
        return 12
    if peak_season and days_eff < 4.0:
        return 12
    if high_demand and days_eff < 3.5:
        return 12
    if very_high_demand and days_eff < 4.0:
        return 12
    if moderate_season and days_eff < 4.0:
        return 12
    if slow_season and days_eff <= 4.0:
        return 12

    # ── ORDER 6: top-up band / gentle returns trim ────────────────
    # moderate/high 4.0–5.0 d, peak 4.0–5.5 d, slow 4.0–6.0 d coverage → half
    # tray; high (8–12%) returns with adequate coverage → half tray, not a hold
    return 6


def generate_bagels_original_sample(month: int = None, dow: int = None) -> BagelsOriginalTrainingSample:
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

    # Inventory distribution reflecting real scenarios at ~4.02/day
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

    return BagelsOriginalTrainingSample(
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


def generate_bagels_original_training_data(count: int = 50000) -> List[BagelsOriginalTrainingSample]:
    samples = []
    samples_per_combo = max(1, count // (12 * 7))

    for month in range(1, 13):
        for dow in range(7):
            for _ in range(samples_per_combo):
                samples.append(generate_bagels_original_sample(month=month, dow=dow))

    while len(samples) < count:
        samples.append(generate_bagels_original_sample())

    random.shuffle(samples)
    return samples[:count]


def bagels_original_samples_to_tensors(samples: List[BagelsOriginalTrainingSample]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert to tensors with Bagels Original normalization.
    MUST match PRODUCT_CONFIGS['500110']['norm'] in mlp_inventory_bridge.py.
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

    decision_to_class = {0: 0, 6: 1, 12: 2, 18: 3}
    y = np.array([decision_to_class[s.decision] for s in samples], dtype=np.int64)

    return X, y


def get_bagels_original_class_distribution(samples: List[BagelsOriginalTrainingSample]) -> dict:
    counts = {0: 0, 6: 0, 12: 0, 18: 0}
    for s in samples:
        counts[s.decision] += 1
    total = len(samples)
    return {k: f"{v} ({v/total*100:.1f}%)" for k, v in counts.items()}


if __name__ == "__main__":
    print("=" * 60)
    print("MOCK UP BAGELS ORIGINAL 500110 TRAINING DATA GENERATOR")
    print(f"Base sales: {BASE_SALES:.2f}/day | Classes: {ORDER_CLASSES}")
    print(f"Tray factor: {TRAY_FACTOR} | Lead: 3 days | Shelf: 16 days")
    print("=" * 60)

    print("\nExpected sales by month (Monday):")
    for month in range(1, 13):
        sales = get_expected_sales(month, 0)
        mult = MONTHLY_MULTIPLIERS[month]
        print(f"  Month {month:2d}: expected={sales:.1f}/day, multiplier={mult:.2f}")

    print("\nGenerating 50,000 training samples...")
    samples = generate_bagels_original_training_data(50000)

    print(f"\nClass distribution:")
    for decision, count in get_bagels_original_class_distribution(samples).items():
        print(f"  Order {decision:2d}: {count}")

    X, y = bagels_original_samples_to_tensors(samples)
    print(f"\nFeatures shape: {X.shape}")
    print(f"Labels shape: {y.shape}")

    print("\nSample entries:")
    for s in samples[:8]:
        print(f"  inv={s.current_inventory:3d}, expected={s.expected_daily_sales:.1f}, "
              f"pipeline={s.pipeline_incoming:2d}, returns={s.returns_rate:.1f}%, "
              f"mult={s.monthly_multiplier:.2f}, decision=ORDER {s.decision}")
