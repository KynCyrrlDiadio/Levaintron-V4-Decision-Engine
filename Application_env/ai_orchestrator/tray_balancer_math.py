#!/usr/bin/env python3
"""
Tray Balancer — pure math (no Selenium, no DB).

Problem (route 7001, SKU 500201 Mock up Tortillas, TF 24):
  The Burger Joint restaurants order in arbitrary piece counts and ignore the tray
  factor. The route-day total for the SKU must land on a tray multiple, so the
  shortfall is pushed onto the grocery stores as ADJ. One column (delivery
  date) is balanced per run — the nearest cell that is still adjustable.

Filler-store eligibility is decided by the TARGET DATE's weekday, and the
order of the list is the priority for the odd piece when a split is uneven:
  Mon / Thu  -> Market Demo first, then GROCERY DEMO
  Tue / Fri  -> GROCERY DEMO first, then Pantry Demo
  Sat        -> Pantry Demo only
  Wed / Sun  -> nobody delivers; a non-zero shortfall is an anomaly, not a write
(Balancer schedule change, user 2027-01-01. Until then it was Mon/Thu
Pantry Demo + GROCERY DEMO and Tue/Fri Market Demo + GROCERY DEMO.)

Operator pins (user, 2027-01-01): a store whose cell for the target date is
pinned by the operator (order_pins table — Market Demo only today) is never added to
and never drained. The column is still balanced to the Grand Totals tray
multiple, on the remaining stores that deliver that weekday (GROCERY DEMO / Pantry Demo, plus
Value Foods Demo for the bagels). The pinned store's pieces still count in the total.

Big-shortfall rule (user, 2026-10-26): when the shortfall is MORE than half a
tray (e.g. 23 of 24, or 5 of 9) the column sits just above a tray boundary, so
instead of adding ~a whole tray we REMOVE the excess (TF - shortfall) from the
grocery stores' existing positive ADJ filler — day-eligible stores first (taken
evenly, remainder from the lowest-priority store), then any other grocery
store holding filler in that column. ADJ never goes below 0 and S.O. is never
touched. If not enough removable filler exists, fall back to adding.

All quantities are raw pieces exactly as HUB displays them.
"""

from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

__all__ = [
    'STORE_MARKET_DEMO', 'STORE_GROCERY_DEMO', 'STORE_PANTRY_DEMO', 'FILLER_STORES', 'BURGER_JOINT_STORES',
    'FILLER_PRIORITY_BY_WEEKDAY', 'TRAY_FACTOR_DEFAULT', 'STORE_NAMES',
    'PRODUCT_TRAY_FACTORS', 'PRODUCT_NAMES', 'DEFAULT_PRODUCTS',
    'PRODUCT_FILLER_EXCLUDE', 'PRODUCT_FILLER_PRIORITY', 'filler_stores_for', 'STORE_VALUE_FOODS_DEMO',
    'PRODUCT_LEAD_DAYS', 'lead_days_for',
    'ColumnRow', 'PlannedWrite', 'BalancePlan',
    'compute_shortfall', 'eligible_stores', 'split_shortfall', 'plan_balance',
    'subtract_threshold', 'allocate_removal',
]

TRAY_FACTOR_DEFAULT = 24

# Known tray factors per SKU (user-confirmed 2026-10-25). The grid's own "TF n"
# badge is cross-checked against this table and the run aborts on a mismatch.
PRODUCT_TRAY_FACTORS: Dict[str, int] = {
    '500201': 24,   # Mock up 7 inch original tortillas
    '500202': 9,    # Mock up Texas toast white
    '500203': 9,    # Mock up Texas toast whole wheat
    '500109': 12,   # Mock up Bagels Everything 6PK  (Market Demo MLP orders in 6s since v3)
    '500110': 12,   # Mock up Bagels Original 6PK    (Market Demo MLP orders in 6s since v3)
}
PRODUCT_NAMES: Dict[str, str] = {
    '500201': 'Mock up 7 inch original tortillas',
    '500202': 'Mock up Texas toast white',
    '500203': 'Mock up Texas toast whole wheat',
    '500109': 'Mock up Bagels Everything 6PK',
    '500110': 'Mock up Bagels Original 6PK',
}
DEFAULT_PRODUCTS = ['500201', '500202', '500203']

STORE_MARKET_DEMO = '70012004'   # FICTIONAL MARKET DEMO 4
STORE_GROCERY_DEMO = '70012001'      # FICTIONAL GROCERY DEMO 1
STORE_PANTRY_DEMO = '70012002'     # PANTRY (Demoville) — NOT Pantry Demo #2 70013015
STORE_VALUE_FOODS_DEMO = '70012003'    # FICTIONAL VALUE FOODS DEMO 3 (bagel filler, user-confirmed 2026-11-11; GR Value Foods Demo is 70012011)

BURGER_JOINT_STORES = {
    '70012021': 'BURGER JOINT DEMO 21',
    '70012022': 'BURGER JOINT DEMO 22',
    '70012023': 'BURGER JOINT DEMO 23',
    '70012024': 'BURGER JOINT DEMO 24',
}

STORE_NAMES = {
    STORE_MARKET_DEMO: 'Market Demo Demoville',
    STORE_GROCERY_DEMO: 'GROCERY DEMO Eastfield',
    STORE_PANTRY_DEMO: 'Pantry Demo Demoville',
    STORE_VALUE_FOODS_DEMO: 'Value Foods Demo Eastfield',
    **BURGER_JOINT_STORES,
}

FILLER_STORES = (STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_PANTRY_DEMO)

# Stores that must NEVER be used as filler for a given SKU. The bagels' Market Demo
# column is written by the MLP pipeline (half-tray classes), so the balancer
# completes the tray on GROCERY DEMO / Pantry Demo only and never adds to or removes from
# Market Demo (user rule 2026-11-08 / 2026-11-11).
PRODUCT_FILLER_EXCLUDE: Dict[str, tuple] = {
    '500109': (STORE_MARKET_DEMO,),
    '500110': (STORE_MARKET_DEMO,),
}

# Per-SKU weekday → filler priority, overriding FILLER_PRIORITY_BY_WEEKDAY.
# Bagels: the balancer absorbs the Market Demo MLP's half-tray remainders on Mon /
# Tue / Thu / Fri only and never writes Market Demo. User rule 2027-01-01: Mon/Thu GROCERY DEMO only; Tue/Fri an even three-way split over Pantry Demo, GROCERY DEMO
# and Value Foods Demo, and when it is not even the odd pieces go to Pantry Demo first, then
# GROCERY DEMO, Value Foods Demo last. No bagel balancing Wed/Sat/Sun. (2026-11-11 to 2027-01-01
# it was Mon/Thu Pantry Demo + GROCERY DEMO, Tue/Fri GROCERY DEMO + Value Foods Demo.)
_BAGEL_FILLERS: Dict[int, List[str]] = {
    0: [STORE_GROCERY_DEMO],
    1: [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO],
    2: [],
    3: [STORE_GROCERY_DEMO],
    4: [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO],
    5: [],
    6: [],
}
PRODUCT_FILLER_PRIORITY: Dict[str, Dict[int, List[str]]] = {
    '500109': _BAGEL_FILLERS,
    '500110': _BAGEL_FILLERS,
}

# HUB's lock front is PER PRODUCT: a column locks at 12:00 noon `lead` days
# before delivery. Tortillas / Texas Toast lock 3 days out; the bagels lock 4
# days out (verified in the Beelink pipeline journal: Fri 2026-11-06 03:14 the
# bagel rows already showed Mon Nov 9 locked while 500108 still had it open).
PRODUCT_LEAD_DAYS: Dict[str, int] = {
    '500109': 4,
    '500110': 4,
}


def lead_days_for(sku: Optional[str], default: int = 3) -> int:
    return PRODUCT_LEAD_DAYS.get(sku or '', default)


def filler_stores_for(sku: Optional[str] = None) -> tuple:
    """Every store that may act as filler for this SKU (grid rows that must be
    present; also the pool for the subtract rule), minus per-SKU exclusions."""
    excl = PRODUCT_FILLER_EXCLUDE.get(sku or '', ())
    table = PRODUCT_FILLER_PRIORITY.get(sku or '')
    if table:
        pool: List[str] = []
        for day in sorted(table):
            for sid in table[day]:
                if sid not in pool and sid not in excl:
                    pool.append(sid)
        return tuple(pool)
    return tuple(s for s in FILLER_STORES if s not in excl)

# Python weekday(): Mon=0 ... Sun=6. List order == odd-piece priority.
FILLER_PRIORITY_BY_WEEKDAY: Dict[int, List[str]] = {
    0: [STORE_MARKET_DEMO, STORE_GROCERY_DEMO],    # Monday
    1: [STORE_GROCERY_DEMO, STORE_PANTRY_DEMO],      # Tuesday
    2: [],                           # Wednesday — no route deliveries
    3: [STORE_MARKET_DEMO, STORE_GROCERY_DEMO],    # Thursday
    4: [STORE_GROCERY_DEMO, STORE_PANTRY_DEMO],      # Friday
    5: [STORE_PANTRY_DEMO],                 # Saturday
    6: [],                           # Sunday — no route deliveries
}


@dataclass
class ColumnRow:
    """One store's cells in the target column."""
    store_id: str
    so: int = 0
    adj: int = 0
    fo: int = 0
    adjustable: bool = False
    store_name: str = ''


@dataclass
class PlannedWrite:
    store_id: str
    store_name: str
    current_adj: int
    delta: int
    new_adj: int


@dataclass
class BalancePlan:
    target_date: str                  # 'YYYY-MM-DD'
    weekday: int                      # Mon=0
    tray_factor: int
    total_fo: int
    shortfall: int
    status: str                       # ok | nothing_to_do | no_eligible_store | no_delivery_day_anomaly
    excess: int = 0                   # TF - shortfall: pieces above the tray boundary below
    action: str = 'none'              # add | subtract | none
    writes: List[PlannedWrite] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    rows: List[ColumnRow] = field(default_factory=list)

    @property
    def trays_after(self) -> int:
        return (self.total_fo + sum(w.delta for w in self.writes)) // self.tray_factor

    def to_dict(self) -> dict:
        d = asdict(self)
        d['trays_after'] = self.trays_after
        return d


def compute_shortfall(total_fo: int, tray_factor: int = TRAY_FACTOR_DEFAULT) -> int:
    """Pieces needed to lift total_fo to the next tray multiple (0 if already on one)."""
    if tray_factor <= 0:
        raise ValueError(f'tray_factor must be positive, got {tray_factor}')
    if total_fo < 0:
        raise ValueError(f'total_fo cannot be negative, got {total_fo}')
    return (-total_fo) % tray_factor


def eligible_stores(target: date, sku: Optional[str] = None) -> List[str]:
    """Priority-ordered filler stores for the target delivery date: the SKU's
    own weekday table if it has one (bagels), else the route default minus the
    SKU's excluded stores."""
    allowed = filler_stores_for(sku)
    table = PRODUCT_FILLER_PRIORITY.get(sku or '', FILLER_PRIORITY_BY_WEEKDAY)
    return [s for s in table.get(target.weekday(), []) if s in allowed]


def expected_target_date(today: date, lead_days: int = 3, sku: Optional[str] = None) -> date:
    """The column a run should balance: today + lead_days, rolled forward past
    days nobody delivers (Wed / Sun — those columns are ALWAYS locked on HUB).
    The lock front advances one column every 12:00 noon, so a Sunday run sees
    Mon/Tue (lead) + Wed (always locked) and must target Thursday; a Thursday
    run skips Sunday and targets Monday.
    For a SKU with its own filler table (bagels) the roll also skips the days
    that SKU is not balanced on (Sat), and PRODUCT_LEAD_DAYS overrides lead_days
    (bagels lock 4 days out): Thu→Mon, Fri→Tue, Sat→Thu, Mon→Fri, Tue/Wed→next Mon."""
    target = today + timedelta(days=lead_days_for(sku, lead_days))
    while not eligible_stores(target, sku):
        target += timedelta(days=1)
    return target


def split_shortfall(shortfall: int, stores: List[str]) -> Dict[str, int]:
    """Even split; the remainder goes one piece at a time down the priority list."""
    if shortfall < 0:
        raise ValueError('shortfall cannot be negative')
    if not stores:
        return {}
    n = len(stores)
    base, rem = divmod(shortfall, n)
    return {s: base + (1 if i < rem else 0) for i, s in enumerate(stores)}


def subtract_threshold(tray_factor: int) -> int:
    """Shortfalls strictly above this trigger the subtract rule (12 for TF 24, 4 for TF 9)."""
    return tray_factor // 2


def allocate_removal(excess: int, primary: List[str], secondary: List[str],
                     removable: Dict[str, int]) -> Dict[str, int]:
    """Pieces to remove per store. Primary stores (day-eligible, priority order)
    are drained evenly, integer remainders falling on the LOWEST-priority store
    first; whatever cannot be covered spills to secondary stores in order.
    Returns {} if the total removable filler is short of `excess`."""
    if excess <= 0:
        return {}
    if sum(max(removable.get(sid, 0), 0) for sid in primary + secondary) < excess:
        return {}
    out: Dict[str, int] = {}
    left = excess
    pool = [sid for sid in primary if removable.get(sid, 0) > 0]
    while left > 0 and pool:
        base, rem = divmod(left, len(pool))
        progressed = False
        # remainder goes to the lowest-priority store(s) first
        extra_for = set(list(reversed(pool))[:rem])
        for sid in pool:
            want = base + (1 if sid in extra_for else 0)
            room = removable[sid] - out.get(sid, 0)
            take = min(want, room)
            if take > 0:
                out[sid] = out.get(sid, 0) + take
                left -= take
                progressed = True
        pool = [sid for sid in pool if removable[sid] - out.get(sid, 0) > 0]
        if not progressed:
            break
    for sid in secondary:
        if left <= 0:
            break
        take = min(left, max(removable.get(sid, 0), 0))
        if take > 0:
            out[sid] = out.get(sid, 0) + take
            left -= take
    assert left == 0, 'allocate_removal under-allocated despite capacity check'
    return out


def plan_balance(rows: List[ColumnRow], target: date,
                 tray_factor: int = TRAY_FACTOR_DEFAULT,
                 total_fo_override: Optional[int] = None,
                 sku: Optional[str] = None,
                 pinned_stores: Optional[Iterable[str]] = None) -> BalancePlan:
    """
    Build the write plan for one column.

    rows: every customer row in the column (Burger Joint, grocery, anything else on the
          route). F.O. already reflects each store's own ADJ (e.g. Eastfield
          S.O. 12 / ADJ -12 / F.O. 0).
    total_fo_override: the HUB "Grand Totals" F.O. for the column. When given it
          is authoritative (it covers every customer regardless of grid paging);
          the summed rows are only a cross-check recorded in notes.
    sku:  enables per-SKU filler exclusions (PRODUCT_FILLER_EXCLUDE) for both
          the add split and the subtract rule.
    pinned_stores: HUB store ids whose cell in THIS column is pinned by the
          operator. They are removed from both the add split and the subtract
          pool; the other day-eligible stores absorb the whole shortfall.
    """
    pinned = {str(s) for s in (pinned_stores or ())}
    fillers = tuple(s for s in filler_stores_for(sku) if s not in pinned)
    summed = sum(max(r.fo, 0) for r in rows)
    if total_fo_override is not None:
        total_fo = int(total_fo_override)
    else:
        total_fo = summed
    shortfall = compute_shortfall(total_fo, tray_factor)
    plan = BalancePlan(
        target_date=target.isoformat(), weekday=target.weekday(),
        tray_factor=tray_factor, total_fo=total_fo, shortfall=shortfall,
        status='ok', rows=list(rows),
    )
    if total_fo_override is not None and summed != total_fo:
        plan.notes.append(f'Grand Totals F.O. {total_fo} vs summed visible rows {summed} '
                          f'— using Grand Totals (rows may be paged out)')

    if shortfall == 0:
        plan.status = 'nothing_to_do'
        plan.notes.append(f'{total_fo} pieces already = {total_fo // tray_factor} full trays')
        return plan

    day_stores = eligible_stores(target, sku)
    priority = [s for s in day_stores if s not in pinned]
    for sid in day_stores:
        if sid in pinned:
            plan.notes.append(f'{STORE_NAMES.get(sid, sid)} is pinned by the operator for '
                              f'{target.isoformat()} — left untouched, balancing on the other stores')
    if day_stores and not priority:
        plan.status = 'no_eligible_store'
        plan.notes.append(f'{target.strftime("%a")}: every filler store for this day is pinned — nothing written')
        return plan
    if not priority and not eligible_stores(target):
        plan.status = 'no_delivery_day_anomaly'
        plan.notes.append(
            f'{target.strftime("%a")} has no route deliveries yet the column holds '
            f'{total_fo} pieces (shortfall {shortfall}). Nothing written — check HUB.')
        return plan
    if not priority:
        plan.status = 'no_eligible_store'
        plan.notes.append(f'{target.strftime("%a")}: SKU {sku} is not balanced on this weekday '
                          f'(no filler store configured) — nothing written')
        return plan

    by_id = {r.store_id: r for r in rows}
    usable: List[str] = []
    for sid in priority:
        r = by_id.get(sid)
        if r is None:
            plan.notes.append(f'{STORE_NAMES.get(sid, sid)} row not found in grid — dropped from split')
        elif not r.adjustable:
            plan.notes.append(f'{STORE_NAMES.get(sid, sid)} ADJ cell is locked — dropped from split')
        else:
            usable.append(sid)

    if not usable:
        plan.status = 'no_eligible_store'
        plan.notes.append(f'No adjustable filler store for {target.strftime("%a")} — nothing written')
        return plan

    # ── Big-shortfall rule: remove the excess instead of adding most of a tray ──
    plan.excess = tray_factor - shortfall
    if shortfall > subtract_threshold(tray_factor):
        removable = {sid: max(by_id[sid].adj, 0) for sid in fillers
                     if sid in by_id and by_id[sid].adjustable}
        secondary = [sid for sid in fillers if sid not in usable and removable.get(sid, 0) > 0]
        removal = allocate_removal(plan.excess, usable, secondary, removable)
        if removal:
            plan.action = 'subtract'
            for sid in usable + secondary:
                take = removal.get(sid, 0)
                if take == 0:
                    continue
                r = by_id[sid]
                plan.writes.append(PlannedWrite(
                    store_id=sid, store_name=STORE_NAMES.get(sid, r.store_name or sid),
                    current_adj=r.adj, delta=-take, new_adj=r.adj - take,
                ))
            spilled = [STORE_NAMES.get(sid, sid) for sid in secondary if removal.get(sid, 0)]
            plan.notes.append(f'shortfall {shortfall} > {subtract_threshold(tray_factor)}: removed '
                              f'{plan.excess} excess pieces from existing filler instead of adding {shortfall}'
                              + (f' (spilled to {", ".join(spilled)})' if spilled else ''))
            assert sum(w.delta for w in plan.writes) == -plan.excess, 'removal does not equal excess'
            return plan
        have = sum(removable.values())
        plan.notes.append(f'shortfall {shortfall} > {subtract_threshold(tray_factor)} but only {have} '
                          f'removable filler piece(s) (< {plan.excess}) — adding instead')

    plan.action = 'add'
    shares = split_shortfall(shortfall, usable)
    for sid in usable:
        delta = shares[sid]
        if delta == 0:
            continue
        r = by_id[sid]
        plan.writes.append(PlannedWrite(
            store_id=sid, store_name=STORE_NAMES.get(sid, r.store_name or sid),
            current_adj=r.adj, delta=delta, new_adj=r.adj + delta,
        ))

    # Sanity: the plan must close the gap exactly.
    assert sum(w.delta for w in plan.writes) == shortfall, 'split does not equal shortfall'
    return plan
