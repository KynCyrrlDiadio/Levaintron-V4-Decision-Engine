# Levaintron Mock up 500102 — Tuning History

## V0 — Baseline (Prior Session)

**Order Classes:** [0, 9, 18, 27]
**Training:** ~99% accuracy

| Metric | Result | Target |
|--------|--------|--------|
| Returns | 9.1% (75.9% in Dec alone) | <2% |
| Fill Rate | 93.0% | >95% |
| Stockout | 10.7% | <5% |
| Overstock | 57-58% | <5% |
| Grade | D | |

**Key Issues:**
- Death spiral: overstock → expiry → returns → MLP refuses to order → stockout → emergency dump → repeat
- Dec had 75.9% return rate — stock sitting on shelf expiring
- ORDER 27 (3 full trays) was too large, flooding the shelf
- No seasonal awareness — same ordering in peak May vs dead October
- Overstock threshold was 20 (too low for a product with 12-day shelf life)

---

## V1 — First Retrain (3 changes)

**Changes to `data_generator_mock_up.py`:**
1. **Order classes [0, 9, 18, 27] → [0, 5, 9, 18]** — removed ORDER 27, added ORDER 5 for fine-grained control
2. **Added seasonal damper (threshold 15)** — `if slow_season and effective_stock > 15: return 0`
3. **Rewrote `get_correct_decision()`** — emergency capped at ORDER 18 (slow season: ORDER 9), slow season default ORDER 5

**Changes to simulator:**
- Overstock threshold raised from 20 → 30
- Emergency logic: seasonal-aware (ORDER 9 in slow months instead of 18)
- Chart colors/legend updated for new classes

**Changes to bridge:** order_classes updated to [0, 5, 9, 18]

**Training:** 99.0% accuracy, 594 epochs, 4.2 min

| Metric | V0 | V1 | Target |
|--------|-----|-----|--------|
| Returns | 9.1% | 0.0% | <2% ✅ |
| Fill Rate | 93.0% | 94.6% | >95% |
| Stockout | 10.7% | 11.2-11.3% | <5% |
| Overstock | 57% | 0.3% | <5% ✅ |
| Grade | D | C | |

**Key Issues:**
- Death spiral SOLVED, returns eliminated
- But **over-corrected**: damper at 15 too aggressive, ORDER 5 too small for slow season
- Oct 69%, Jun 70-82%, chronic stockouts in slow months
- Sawtooth starvation: arrive → comfortable → MLP cancels → starve → wait 3-5 days

---

## V2 — Second Retrain (2 changes)

**Changes to `data_generator_mock_up.py`:**
1. **Relaxed seasonal damper 15 → 20** — `if slow_season and effective_stock > 20: return 0`
2. **Slow season default ORDER 5 → ORDER 9** — more volume per delivery during slow months

**Training:** 98.6% accuracy, 603 epochs, 4.2 min

| Metric | V1 | V2 | Target |
|--------|-----|-----|--------|
| Returns | 0.0% | 0.0-0.1% | <2% ✅ |
| Fill Rate | 94.6% | 95.7-95.8% | >95% ✅ |
| Stockout | 11.3% | 9.0-10.2% | <5% |
| Overstock | 0.3% | 0.0% | <5% ✅ |
| Grade | C | C | |

**Key Issues:**
- Fill rate crossed 95% target
- Stockout still concentrated in Jun (82-83%), Oct (77-85%), Nov (88-93%), Dec (82-83%)
- Sawtooth pattern persisted: MLP orders 2x/week ORDER 9 but cancels other days, creating 3-day gaps
- Minor returns appeared in 3-year run: 2 in Jun, 1 in Oct (Sep→Oct transition overshoot)

---

## V3 — Third Retrain (2 changes)

**Changes to `data_generator_mock_up.py`:**
1. **Slow-season cancel threshold days_eff > 5 → > 6** — fewer premature cancellations
2. **ORDER 5 slow-season gap-filler** — `if slow_season and 3 < days_eff <= 5: return 5` instead of canceling

**Training:** 98.4% accuracy, 712 epochs, 5.3 min

| Metric | V2 | V3 | Target |
|--------|-----|-----|--------|
| Returns | 0.0-0.1% | 0.0% | <2% ✅ |
| Fill Rate | 95.7-95.8% | 97.3-97.5% | >95% ✅ |
| Stockout | 9.0-10.2% | 6.2-6.3% | <5% |
| Overstock | 0.0% | 0.0% | <5% ✅ |
| Grade | C | B GOOD | |

**Monthly detail (1095d):**

| Month | V2 Fill | V3 Fill | Change |
|-------|---------|---------|--------|
| Jun | 82.4% | 87.3% | +4.9% |
| Oct | 84.9% | 86.2% | +1.3% |
| Nov | 88.8% | 95.8% | +7.0% ✅ |
| Dec | 82.9% | 100.0% | +17.1% ✅ |

**Remaining issue:** Jun and Oct stockouts caused by peak→slow transition gap (May→Jun, Sep→Oct). Stock from peak orders carries over, MLP correctly cancels early slow-month deliveries, but creates a 3-5 day gap before new orders arrive.

---

## V4 — Fourth Retrain (1 change)

**Changes to `data_generator_mock_up.py`:**
1. **Transition damper** — During May (1.75x) and Sep (1.40x), project effective_stock against next month's demand (Jun 0.73x / Oct 0.65x). If transition_days > 8 → ORDER 0, if > 5 → ORDER 5. Prevents over-ordering in late peak that creates carryover glut. Entry: `effective_stock > 12`, `days_current > 1.5`.

**Training:** 98.6% accuracy, 856 epochs, 5.9 min

| Metric | V3 | V4 | Target |
|--------|-----|-----|--------|
| Returns | 0.0% | 0.0% | <2% ✅ |
| Fill Rate | 97.5% | 97.2% | >95% ✅ |
| Stockout | 6.2% | 5.8% | <5% |
| Overstock | 0.0% | 0.0% | <5% ✅ |
| Grade | B | B GOOD | |

**Monthly detail (1095d):**

| Month | V3 Fill | V4 Fill | Change |
|-------|---------|---------|--------|
| Jun | 87.3% | 87.7% | +0.4% |
| Sep | 99.4% | 94.0% | -5.4% ⚠ |
| Oct | 86.2% | 86.2% | 0% |
| Nov | 95.8% | 100% | +4.2% ✅ |

**Remaining issues:** Jun (87.7%), Sep (94.0%), Oct (86.2%). Transition damper helped Nov but was too aggressive for Sep (effective_stock > 12 at 5.6/day demand = only 2.1 days coverage, capping orders prematurely).

---

## V5 — FAILED EXPERIMENT (rolled back)

**Changes:** ORDER_CLASSES [0, 5, 9, 18] → [0, 9, 14, 18]. Replaced ORDER 5 with ORDER 14 (~3.5 days coverage) to give each delivery more impact.

**Training:** 98.0% accuracy

**Result:** Regression across ALL months. ORDER 14 was 56% larger than ORDER 9, making deliveries too large for slow months (~5 days coverage at 2.6/day demand), overshooting damper thresholds faster, triggering more cancellations, creating bigger gaps.

| Month | V4 Fill | V5 Fill | Change |
|-------|---------|---------|--------|
| Sep | 94.0% | 93.2% | -0.8% |
| Nov | 100% | 90.0% | -10.0% |
| Dec | 100% | 88.9% | -11.1% |

**Conclusion:** ORDER 5 is critical for smooth stabilization — it provides small, frequent top-ups that keep stock flowing without triggering cancellation thresholds. Fully rolled back to [0, 5, 9, 18].

---

## V6 — Sixth Retrain (3 changes)

**Changes to `data_generator_mock_up.py`:**
1. **Raised slow-season cancel threshold: `effective_stock > 20` → `> 28`** — at Oct demand 2.6/day, 28 units = 10.8 days. Accounts for 2 cancelled deliveries (-18) + 3-day lead time (~8 consumed). Still under 12-day shelf life expiry risk.
2. **Removed `if slow_season and days_eff > 6: return 0`** — let universal `days_eff > 8` handle it. At days_eff 6-8 in slow season, ORDER 5 gap-fillers now maintain flow instead of creating delivery gaps.
3. **Relaxed transition damper: `effective_stock > 12` → `> 18`, `days_current > 1.5` → `> 3.0`** — in Sep at 5.6/day demand, effective_stock 12 = only 2.1 days coverage. New thresholds only fire when genuinely overstocked going into the transition.

**Changes to simulator:** `_fallback_decision()` updated to match (removed slow-season days_eff > 5 cancel, raised effective_stock threshold to 28).

**Training:** 98.3% accuracy, 800 epochs, 5.7 min

**365d results:**

| Metric | V4 | V6 | Target |
|--------|-----|-----|--------|
| Returns | 0.0% | 0.0% | <2% ✅ |
| Fill Rate | 97.0% | 99.1% | >95% ✅ |
| Stockout | 2.5% | 2.5% | <5% ✅ |
| Overstock | 0.0% | 0.0% | <5% ✅ |
| Grade | B | A+ EXCELLENT | |

**1095d results:**

| Metric | V4 | V6 | Target |
|--------|-----|-----|--------|
| Returns | 0.0% | 0.0% | <2% ✅ |
| Fill Rate | 97.2% | 98.6% | >95% ✅ |
| Stockout | 5.8% | 3.2% | <5% ✅ |
| Overstock | 0.0% | 0.1% | <5% ✅ |
| Grade | B | A GREAT | |

**Monthly detail (1095d):**

| Month | V4 Fill | V6 Fill | Change |
|-------|---------|---------|--------|
| Jun | 87.7% | 90.8% | +3.1% |
| Sep | 94.0% | 99.0% | +5.0% ✅ |
| Oct | 86.2% | 92.3% | +6.1% |
| Nov | 100% | 100% | held ✅ |
| Dec | 100% | 99.6% | held ✅ |

**Key wins:**
- Sep essentially fixed (99.0%) — relaxed transition damper stopped starving Sep peak
- Oct +6.1%, Jun +3.1% — removing days_eff > 6 cancel lets ORDER 5 gap-fillers maintain flow
- 0.0% returns maintained, 0.1% overstock (1 day)

**Remaining issues:** Jun (90.8%, 10 S/O days) and Oct (92.3%, 9 S/O days) still below 95%. Both are structural peak→slow transition gaps — May→Jun and Sep→Oct demand cliffs create delivery gaps when carryover stock gets consumed but MLP cancels future Jun/Oct deliveries based on projected stock that includes the carryover.

---

## Full Trajectory

| Metric | V0 | V1 | V2 | V3 | V4 | V5 ❌ | V6 |
|--------|-----|-----|-----|-----|-----|-------|-----|
| Returns | 9.1% | 0.0% | 0.0% | 0.0% | 0.0% | — | 0.0% |
| Fill Rate | 93.0% | 94.6% | 95.8% | 97.5% | 97.2% | regress | 98.6% |
| Stockout | 10.7% | 11.3% | 9.0% | 6.2% | 5.8% | regress | 3.2% |
| Overstock | 57% | 0.3% | 0.0% | 0.0% | 0.0% | — | 0.1% |
| Grade | D | C | C | B | B | — | A |
