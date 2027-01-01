#!/usr/bin/env python3
"""Unit tests for tray_balancer_math — numbers taken from the live HUB
Customers grid screenshot of 2026-10-25 (route 7001, SKU 500201, TF 24)."""
import sys
import unittest
from datetime import date

sys.path.insert(0, '.')
from Application_env.ai_orchestrator.tray_balancer_math import (  # noqa: E402
    ColumnRow, compute_shortfall, eligible_stores, split_shortfall, plan_balance,
    STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_PANTRY_DEMO, PRODUCT_TRAY_FACTORS, DEFAULT_PRODUCTS,
    subtract_threshold, allocate_removal, expected_target_date,
    filler_stores_for, PRODUCT_FILLER_EXCLUDE, STORE_VALUE_FOODS_DEMO, PRODUCT_LEAD_DAYS, lead_days_for,
)

BURGER_JOINT = ['70012021', '70012022', '70012023', '70012024']


def rows(burger_joint_fo, market_demo=(0, 0, 0, True), grocery_demo=(0, 0, 0, True), pantry_demo=(0, 0, 0, True), value_foods_demo=None):
    out = [ColumnRow(store_id=s, fo=f, adjustable=True) for s, f in zip(BURGER_JOINT, burger_joint_fo)]
    for sid, (so, adj, fo, adjus) in ((STORE_MARKET_DEMO, market_demo), (STORE_GROCERY_DEMO, grocery_demo), (STORE_PANTRY_DEMO, pantry_demo)):
        out.append(ColumnRow(store_id=sid, so=so, adj=adj, fo=fo, adjustable=adjus))
    if value_foods_demo is not None:
        so, adj, fo, adjus = value_foods_demo
        out.append(ColumnRow(store_id=STORE_VALUE_FOODS_DEMO, so=so, adj=adj, fo=fo, adjustable=adjus))
    return out


class ShortfallTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(compute_shortfall(22), 2)
        self.assertEqual(compute_shortfall(24), 0)
        self.assertEqual(compute_shortfall(0), 0)
        self.assertEqual(compute_shortfall(25), 23)
        self.assertEqual(compute_shortfall(34), 14)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            compute_shortfall(10, 0)
        with self.assertRaises(ValueError):
            compute_shortfall(-1)


class EligibilityTests(unittest.TestCase):
    def test_priority_by_weekday(self):
        # Balancer schedule 2027-01-01: Market Demo Mon/Thu, Pantry Demo Tue/Fri/Sat, GROCERY DEMO every delivery day.
        self.assertEqual(eligible_stores(date(2026, 11, 2)), [STORE_MARKET_DEMO, STORE_GROCERY_DEMO])  # Mon
        self.assertEqual(eligible_stores(date(2026, 11, 3)), [STORE_GROCERY_DEMO, STORE_PANTRY_DEMO])    # Tue
        self.assertEqual(eligible_stores(date(2026, 11, 4)), [])                         # Wed
        self.assertEqual(eligible_stores(date(2026, 11, 5)), [STORE_MARKET_DEMO, STORE_GROCERY_DEMO])  # Thu
        self.assertEqual(eligible_stores(date(2026, 11, 6)), [STORE_GROCERY_DEMO, STORE_PANTRY_DEMO])    # Fri
        self.assertEqual(eligible_stores(date(2026, 11, 7)), [STORE_PANTRY_DEMO])               # Sat
        self.assertEqual(eligible_stores(date(2026, 11, 8)), [])                         # Sun


class SplitTests(unittest.TestCase):
    def test_even_and_odd(self):
        self.assertEqual(split_shortfall(14, [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO]), {STORE_PANTRY_DEMO: 7, STORE_GROCERY_DEMO: 7})
        self.assertEqual(split_shortfall(1, [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO]), {STORE_PANTRY_DEMO: 1, STORE_GROCERY_DEMO: 0})
        self.assertEqual(split_shortfall(23, [STORE_MARKET_DEMO, STORE_GROCERY_DEMO]), {STORE_MARKET_DEMO: 12, STORE_GROCERY_DEMO: 11})
        self.assertEqual(split_shortfall(13, [STORE_PANTRY_DEMO]), {STORE_PANTRY_DEMO: 13})
        self.assertEqual(split_shortfall(5, []), {})


class PlanWeek45Tests(unittest.TestCase):
    """Week 45 columns from the screenshot — none balanced yet. Store days
    follow the 2027-01-01 balancer schedule (Mon/Thu Market Demo + GROCERY DEMO, Tue/Fri GROCERY DEMO + Pantry Demo)."""

    def test_mon_nov2_34_needs_14_market_demo_grocery_demo(self):
        plan = plan_balance(rows([12, 12, 4, 6]), date(2026, 11, 2))
        self.assertEqual(plan.total_fo, 34)
        self.assertEqual(plan.shortfall, 14)
        self.assertEqual(plan.status, 'ok')
        self.assertEqual([(w.store_id, w.delta, w.new_adj) for w in plan.writes],
                         [(STORE_MARKET_DEMO, 7, 7), (STORE_GROCERY_DEMO, 7, 7)])
        self.assertEqual(plan.trays_after, 2)

    def test_tue_nov3_market_demo_so24_plus_burger_joint4_needs_20(self):
        plan = plan_balance(rows([0, 0, 4, 0], market_demo=(24, 0, 24, True)), date(2026, 11, 3))
        self.assertEqual(plan.total_fo, 28)
        self.assertEqual(plan.shortfall, 20)
        # Tuesday: Market Demo is not a filler; its S.O. 24 is base demand, nothing removable -> add
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes],
                         [(STORE_GROCERY_DEMO, 10), (STORE_PANTRY_DEMO, 10)])

    def test_thu_nov5_23_needs_1_goes_to_market_demo(self):
        plan = plan_balance(rows([0, 12, 6, 5]), date(2026, 11, 5))
        self.assertEqual(plan.shortfall, 1)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_MARKET_DEMO, 1)])

    def test_fri_nov6_12_needs_12_grocery_demo_pantry_demo(self):
        plan = plan_balance(rows([12, 0, 0, 0]), date(2026, 11, 6))
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes],
                         [(STORE_GROCERY_DEMO, 6), (STORE_PANTRY_DEMO, 6)])

    def test_sat_nov7_11_needs_13_pantry_demo_only(self):
        plan = plan_balance(rows([0, 0, 6, 5]), date(2026, 11, 7))
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_PANTRY_DEMO, 13)])


class PlanEdgeTests(unittest.TestCase):
    def test_already_balanced_week44_mon(self):
        # Mon Oct 26: Burger Joint 22 + GROCERY DEMO ADJ 2 already written by hand -> 24
        plan = plan_balance(rows([12, 0, 4, 6], grocery_demo=(0, 2, 2, True)), date(2026, 10, 26))
        self.assertEqual(plan.status, 'nothing_to_do')
        self.assertEqual(plan.writes, [])

    def test_delta_on_top_of_existing_adj(self):
        # Partial hand fill: GROCERY DEMO already +3 on a Monday needing 14 -> total 37, shortfall 11
        plan = plan_balance(rows([12, 12, 4, 6], grocery_demo=(0, 3, 3, True)), date(2026, 11, 2))
        self.assertEqual(plan.shortfall, 11)
        self.assertEqual([(w.store_id, w.current_adj, w.new_adj) for w in plan.writes],
                         [(STORE_MARKET_DEMO, 0, 6), (STORE_GROCERY_DEMO, 3, 8)])

    def test_negative_adj_is_reflected_in_fo_not_double_counted(self):
        # Eastfield S.O. 12 / ADJ -12 / F.O. 0 — F.O. is what counts
        rs = rows([12, 0, 4, 6])
        rs[1] = ColumnRow(store_id='70012022', so=12, adj=-12, fo=0, adjustable=False)
        plan = plan_balance(rs, date(2026, 11, 2))
        self.assertEqual(plan.total_fo, 22)
        self.assertEqual(plan.shortfall, 2)

    def test_wednesday_anomaly_no_write(self):
        plan = plan_balance(rows([5, 0, 0, 0]), date(2026, 11, 4))
        self.assertEqual(plan.status, 'no_delivery_day_anomaly')
        self.assertEqual(plan.writes, [])

    def test_locked_priority_store_drops_to_partner(self):
        plan = plan_balance(rows([12, 12, 4, 6], market_demo=(0, 0, 0, False)), date(2026, 11, 2))
        self.assertEqual(plan.status, 'ok')
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_GROCERY_DEMO, 14)])
        self.assertTrue(any('locked' in n for n in plan.notes))

    def test_missing_both_stores(self):
        rs = [ColumnRow(store_id=s, fo=f, adjustable=True) for s, f in zip(BURGER_JOINT, [12, 12, 4, 6])]
        plan = plan_balance(rs, date(2026, 11, 2))
        self.assertEqual(plan.status, 'no_eligible_store')

    def test_grand_totals_override_is_authoritative(self):
        # Only 3 of 4 Burger Joint rows visible (paged out) but Grand Totals says 34
        plan = plan_balance(rows([12, 12, 4, 0]), date(2026, 11, 2), total_fo_override=34)
        self.assertEqual(plan.total_fo, 34)
        self.assertEqual(plan.shortfall, 14)
        self.assertTrue(any('Grand Totals' in n for n in plan.notes))
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_MARKET_DEMO, 7), (STORE_GROCERY_DEMO, 7)])

    def test_grand_totals_matching_rows_adds_no_note(self):
        plan = plan_balance(rows([12, 12, 4, 6]), date(2026, 11, 2), total_fo_override=34)
        self.assertFalse(any('Grand Totals' in n for n in plan.notes))

    def test_sunday_zero_is_nothing_to_do(self):
        plan = plan_balance(rows([0, 0, 0, 0]), date(2026, 11, 1))
        self.assertEqual(plan.status, 'nothing_to_do')


class GrandTotalsAlignmentTests(unittest.TestCase):
    def test_count_fallback_drops_week_total_slots(self):
        """Without header geometry the Grand Totals row (14 dates + 2 unclassed week
        totals = 16 day columns) must be aligned by dropping the week-total sequence
        slots, never by a 1:1 index mapping (the 2026-11-05..07 drift)."""
        from Application_env.ai_orchestrator.customers_grid_tools import CustomersGridScraper
        from datetime import date, timedelta
        s = CustomersGridScraper.__new__(CustomersGridScraper)
        d0 = date(2026, 11, 1)
        headers, seq = [], 0
        for i in range(14):
            if i in (7,):
                seq += 1                      # Week 45 totals slot
            headers.append({'date': d0 + timedelta(days=i), 'seq': seq, 'x': None, 'w': None})
            seq += 1
        totals_pos = {7, 15}
        cols = [f'c{i}' for i in range(16)]
        aligned = s._align_grand_cols(cols, headers, totals_pos)
        assert aligned == [f'c{i}' for i in range(16) if i not in (7, 15)]
        assert s._align_grand_cols(cols[:14], headers, totals_pos) == cols[:14]
        assert s._align_grand_cols(cols[:15], headers, totals_pos) is None


class BagelFillerTests(unittest.TestCase):
    """500109/500110 (TF 12): absorb the Market Demo MLP's half-tray remainders on
    Mon/Tue/Thu/Fri. Since 2027-01-01: Mon/Thu -> GROCERY DEMO only, Tue/Fri -> three-way
    Pantry Demo / GROCERY DEMO / Value Foods Demo (odd pieces in that order); nothing on Wed/Sat/Sun. Market Demo itself is never touched."""

    def test_registration(self):
        for sku in ('500109', '500110'):
            self.assertEqual(PRODUCT_TRAY_FACTORS[sku], 12)
            self.assertEqual(PRODUCT_FILLER_EXCLUDE[sku], (STORE_MARKET_DEMO,))
            self.assertEqual(filler_stores_for(sku), (STORE_GROCERY_DEMO, STORE_PANTRY_DEMO, STORE_VALUE_FOODS_DEMO))
        self.assertEqual(filler_stores_for('500201'), (STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_PANTRY_DEMO))
        self.assertEqual(filler_stores_for(None), (STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_PANTRY_DEMO))

    def test_weekday_table(self):
        tue_fri = [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO]   # odd pieces: Pantry Demo, GROCERY DEMO, Value Foods Demo last
        self.assertEqual(eligible_stores(date(2026, 11, 2), '500109'), [STORE_GROCERY_DEMO])    # Mon
        self.assertEqual(eligible_stores(date(2026, 11, 3), '500109'), tue_fri)        # Tue
        self.assertEqual(eligible_stores(date(2026, 11, 4), '500109'), [])             # Wed
        self.assertEqual(eligible_stores(date(2026, 11, 5), '500110'), [STORE_GROCERY_DEMO])    # Thu
        self.assertEqual(eligible_stores(date(2026, 11, 6), '500110'), tue_fri)        # Fri
        self.assertEqual(eligible_stores(date(2026, 11, 7), '500110'), [])             # Sat: not balanced
        self.assertEqual(eligible_stores(date(2026, 11, 3)), [STORE_GROCERY_DEMO, STORE_PANTRY_DEMO])  # default table is separate

    def test_expected_target_bagels_lock_4_days_out(self):
        # bagels: column locks at noon 4 days before delivery (Beelink journal 2026-11-06)
        self.assertEqual(expected_target_date(date(2026, 11, 11), 3, '500109'), date(2026, 11, 16))  # Wed -> Sun(x) -> Mon
        self.assertEqual(expected_target_date(date(2026, 11, 12), 3, '500109'), date(2026, 11, 16))  # Thu -> Mon (last chance)
        self.assertEqual(expected_target_date(date(2026, 11, 13), 3, '500109'), date(2026, 11, 17))  # Fri -> Tue (Mon locked Thu noon)
        self.assertEqual(expected_target_date(date(2026, 11, 14), 3, '500109'), date(2026, 11, 19))  # Sat -> Wed(x) -> Thu
        self.assertEqual(expected_target_date(date(2026, 11, 16), 3, '500109'), date(2026, 11, 20))  # Mon -> Fri
        self.assertEqual(expected_target_date(date(2026, 11, 17), 3, '500110'), date(2026, 11, 23))  # Tue -> Sat(x) -> Mon
        # non-bagels keep the 3-day front
        self.assertEqual(expected_target_date(date(2026, 11, 11), 3), date(2026, 11, 14))            # Wed -> Sat
        self.assertEqual(expected_target_date(date(2026, 11, 13), 3, '500201'), date(2026, 11, 16))  # Fri -> Mon

    def test_tuesday_splits_grocery_demo_pantry_demo_value_foods_demo_evenly(self):
        # Market Demo 18 alone = 18 -> shortfall 6 -> 2 + 2 + 2
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), value_foods_demo=(0, 0, 0, True)),
                            date(2026, 11, 3), tray_factor=12, sku='500109')
        self.assertEqual(plan.status, 'ok'); self.assertEqual(plan.action, 'add')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 2, STORE_PANTRY_DEMO: 2, STORE_VALUE_FOODS_DEMO: 2})
        self.assertNotIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})

    def test_monday_and_thursday_go_to_grocery_demo_only(self):
        for day in (date(2026, 11, 2), date(2026, 11, 5)):
            plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 6, 6, True), value_foods_demo=(0, 0, 0, True)),
                                day, tray_factor=12, sku='500110')
            self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 6})

    def test_odd_remainder_goes_to_first_priority(self):
        # total 19 -> shortfall 5 -> Pantry Demo 2, GROCERY DEMO 2, Value Foods Demo 1 on a Tuesday
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), grocery_demo=(0, 1, 1, True), value_foods_demo=(0, 0, 0, True)),
                            date(2026, 11, 3), tray_factor=12, sku='500109')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 2, STORE_PANTRY_DEMO: 2, STORE_VALUE_FOODS_DEMO: 1})

    def test_uneven_three_way_split_favours_pantry_demo_then_grocery_demo_value_foods_demo_last(self):
        def fri(market_demo_adj):
            plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, market_demo_adj, market_demo_adj, True), value_foods_demo=(0, 0, 0, True)),
                                date(2026, 11, 6), tray_factor=12, sku='500110')
            return {w.store_id: w.delta for w in plan.writes}
        self.assertEqual(fri(6), {STORE_PANTRY_DEMO: 2, STORE_GROCERY_DEMO: 2, STORE_VALUE_FOODS_DEMO: 2})    # 6 -> even
        self.assertEqual(fri(8), {STORE_PANTRY_DEMO: 2, STORE_GROCERY_DEMO: 1, STORE_VALUE_FOODS_DEMO: 1})    # 4 -> Pantry Demo gets the extra
        self.assertEqual(fri(7), {STORE_PANTRY_DEMO: 2, STORE_GROCERY_DEMO: 2, STORE_VALUE_FOODS_DEMO: 1})    # 5 -> Value Foods Demo gets least
        self.assertEqual(fri(10), {STORE_PANTRY_DEMO: 1, STORE_GROCERY_DEMO: 1})                    # 2 -> Value Foods Demo gets none
        self.assertEqual(fri(11), {STORE_PANTRY_DEMO: 1})                                  # 1 -> Pantry Demo only

    def test_subtract_rule_never_drains_market_demo(self):
        # total 29 -> shortfall 7 > 6 -> remove 5 from GROCERY DEMO/Pantry Demo only, even though Market Demo holds 18
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), grocery_demo=(0, 6, 6, True), pantry_demo=(0, 5, 5, True)),
                            date(2026, 11, 2), tray_factor=12, sku='500110')
        self.assertEqual(plan.action, 'subtract')
        self.assertNotIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})
        self.assertEqual(sum(w.delta for w in plan.writes), -5)

    def test_saturday_not_balanced_for_bagels(self):
        plan = plan_balance(rows([0, 0, 0, 0], pantry_demo=(0, 7, 7, True)), date(2026, 11, 7), tray_factor=12, sku='500109')
        self.assertEqual(plan.status, 'no_eligible_store'); self.assertEqual(plan.writes, [])
        plan = plan_balance(rows([0, 0, 0, 0], pantry_demo=(0, 7, 7, True)), date(2026, 11, 7), tray_factor=9)  # tortilla default: Sat ok
        self.assertEqual(plan.status, 'ok')

    def test_non_bagel_products_still_use_market_demo(self):
        plan = plan_balance(rows([0, 0, 4, 0], market_demo=(24, 0, 24, True)), date(2026, 11, 2))   # Monday
        self.assertEqual(plan.status, 'ok')
        self.assertIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})


if __name__ == '__main__':
    unittest.main(verbosity=2)



if __name__ == '__main__':
    unittest.main(verbosity=2)


class TrayFactor9Tests(unittest.TestCase):
    """500202 / 500203 carry TF 9."""

    def test_table(self):
        self.assertEqual(PRODUCT_TRAY_FACTORS['500201'], 24)
        self.assertEqual(PRODUCT_TRAY_FACTORS['500202'], 9)
        self.assertEqual(PRODUCT_TRAY_FACTORS['500203'], 9)
        self.assertEqual(DEFAULT_PRODUCTS, ['500201', '500202', '500203'])

    def test_shortfall_tf9(self):
        self.assertEqual(compute_shortfall(31, 9), 5)
        self.assertEqual(compute_shortfall(18, 9), 0)
        self.assertEqual(compute_shortfall(1, 9), 8)

    def test_thu_tf9_odd_split_goes_to_market_demo(self):
        plan = plan_balance(rows([4, 3, 2, 1]), date(2026, 11, 5), tray_factor=9)   # total 10 -> need 8
        self.assertEqual(plan.shortfall, 8)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_MARKET_DEMO, 4), (STORE_GROCERY_DEMO, 4)])
        plan = plan_balance(rows([4, 3, 2, 0]), date(2026, 11, 5), tray_factor=9)   # total 9 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([4, 3, 2, 2]), date(2026, 11, 5), tray_factor=9)   # total 11 -> need 7
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_MARKET_DEMO, 4), (STORE_GROCERY_DEMO, 3)])

    def test_tue_tf9_with_grand_total(self):
        plan = plan_balance(rows([0, 0, 0, 0]), date(2026, 11, 3), tray_factor=9, total_fo_override=20)
        self.assertEqual(plan.shortfall, 7)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_GROCERY_DEMO, 4), (STORE_PANTRY_DEMO, 3)])
        self.assertEqual(plan.trays_after, 3)


class SubtractRuleTests(unittest.TestCase):
    """Shortfall > half a tray -> remove the excess from existing grocery filler."""

    def test_threshold(self):
        self.assertEqual(subtract_threshold(24), 12)
        self.assertEqual(subtract_threshold(9), 4)

    def test_live_case_49_removes_1_from_grocery_demo(self):
        # 2026-10-25 23:55 run: Pantry Demo 12 / GROCERY DEMO 5 filler, Burger Joint 24, Market Demo 8 -> 49 -> shortfall 23
        plan = plan_balance(rows([1, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 5, 5, True),
                                 pantry_demo=(0, 12, 12, True)), date(2026, 10, 29))
        self.assertEqual(plan.total_fo, 49)
        self.assertEqual((plan.shortfall, plan.excess, plan.action), (23, 1, 'subtract'))
        self.assertEqual([(w.store_id, w.delta, w.new_adj) for w in plan.writes], [(STORE_GROCERY_DEMO, -1, 4)])
        self.assertEqual(plan.trays_after, 2)

    def test_exactly_half_tray_still_adds(self):
        plan = plan_balance(rows([12, 0, 0, 0], pantry_demo=(0, 12, 12, True)), date(2026, 10, 29))  # 24 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([12, 0, 0, 0], pantry_demo=(0, 24, 24, True)), date(2026, 10, 29))  # 36 -> shortfall 12
        self.assertEqual((plan.shortfall, plan.action), (12, 'add'))

    def test_even_removal_remainder_from_lowest_priority(self):
        # Thu, excess 5 split over Market Demo + GROCERY DEMO -> GROCERY DEMO (lowest priority) takes the odd piece
        plan = plan_balance(rows([4, 0, 0, 0], market_demo=(0, 10, 10, True), grocery_demo=(0, 10, 10, True)),
                            date(2026, 10, 29))   # 24 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([9, 0, 0, 0], market_demo=(0, 10, 10, True), grocery_demo=(0, 10, 10, True)),
                            date(2026, 10, 29))   # 29 -> shortfall 19, excess 5
        self.assertEqual(plan.action, 'subtract')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_MARKET_DEMO: -2, STORE_GROCERY_DEMO: -3})

    def test_cap_then_spill_to_pantry_demo_on_thursday(self):
        # Thursday fillers are Market Demo + GROCERY DEMO; Pantry Demo (not delivering) only gives up filler as a spill-over.
        def thu(burger_joint, pantry_demo_adj=8):
            return plan_balance(rows(burger_joint, market_demo=(0, 3, 3, True), grocery_demo=(0, 2, 2, True),
                                     pantry_demo=(0, pantry_demo_adj, pantry_demo_adj, True)), date(2026, 10, 29))
        self.assertEqual(thu([0, 12, 6, 5]).total_fo, 36)                  # shortfall 12 = half a tray -> add
        self.assertEqual(thu([0, 12, 6, 5]).action, 'add')
        self.assertEqual(thu([0, 12, 6, 5], pantry_demo_adj=14).action, 'add')    # 42 -> shortfall 6
        self.assertEqual(thu([3, 12, 6, 5]).action, 'add')                 # 39 -> shortfall 9
        # 30 pieces: Burger Joint 17 + 3 + 2 + 8 -> shortfall 18, excess 6; Market Demo 3 + GROCERY DEMO 2 = 5 removable -> spill 1
        plan = thu([0, 6, 6, 5])
        self.assertEqual((plan.total_fo, plan.shortfall, plan.excess, plan.action), (30, 18, 6, 'subtract'))
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_MARKET_DEMO: -3, STORE_GROCERY_DEMO: -2, STORE_PANTRY_DEMO: -1})
        self.assertTrue(any('spilled to Pantry Demo' in n for n in plan.notes))

    def test_not_enough_filler_falls_back_to_add(self):
        plan = plan_balance(rows([12, 12, 4, 6], pantry_demo=(0, 1, 1, True)), date(2026, 11, 2))  # 35 -> shortfall 13
        self.assertEqual((plan.shortfall, plan.excess, plan.action), (13, 11, 'add'))
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_MARKET_DEMO: 7, STORE_GROCERY_DEMO: 6})
        self.assertTrue(any('adding instead' in n for n in plan.notes))

    def test_never_cuts_so_or_negative_adj(self):
        # Market Demo Tue S.O. 24 is base demand, not filler; Eastfield ADJ -12 is not removable
        rs = rows([0, 0, 4, 0], market_demo=(24, 0, 24, True))
        rs[1] = ColumnRow(store_id='70012022', so=12, adj=-12, fo=0, adjustable=True)
        plan = plan_balance(rs, date(2026, 11, 3))   # 28 -> shortfall 20, excess 4, nothing removable
        self.assertEqual(plan.action, 'add')

    def test_tf9_shortfall_5_subtracts_4(self):
        plan = plan_balance(rows([3, 2, 2, 0], market_demo=(6, 0, 6, True), pantry_demo=(0, 3, 3, True), grocery_demo=(0, 2, 2, True)),
                            date(2026, 10, 29), tray_factor=9)   # 18 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([3, 2, 2, 0], market_demo=(6, 0, 6, True), pantry_demo=(0, 4, 4, True), grocery_demo=(0, 2, 2, True)),
                            date(2026, 10, 29), tray_factor=9)   # 19 -> shortfall 8, excess 1
        self.assertEqual((plan.action, {w.store_id: w.delta for w in plan.writes}), ('subtract', {STORE_GROCERY_DEMO: -1}))

    def test_expected_target_date_skips_locked_wed_sun(self):
        # Week of 2026-11-01: Sun 1, Mon 2, Tue 3, Wed 4, Thu 5, Fri 6, Sat 7
        cases = {
            date(2026, 11, 1): date(2026, 11, 5),   # Sun -> today+3 = Wed (locked) -> Thu
            date(2026, 11, 2): date(2026, 11, 5),   # Mon -> Thu
            date(2026, 11, 3): date(2026, 11, 6),   # Tue -> Fri
            date(2026, 11, 4): date(2026, 11, 7),   # Wed -> Sat
            date(2026, 11, 5): date(2026, 11, 9),   # Thu -> today+3 = Sun (locked) -> Mon
            date(2026, 11, 6): date(2026, 11, 9),   # Fri -> Mon
            date(2026, 11, 7): date(2026, 11, 10),  # Sat -> Tue
        }
        for today, want in cases.items():
            self.assertEqual(expected_target_date(today, 3), want, today.strftime('%a %Y-%m-%d'))
        self.assertEqual(expected_target_date(date(2026, 11, 1), 2), date(2026, 11, 3))  # lead 2: Sun -> Tue

    def test_allocate_removal_direct(self):
        self.assertEqual(allocate_removal(0, [STORE_PANTRY_DEMO], [], {STORE_PANTRY_DEMO: 5}), {})
        self.assertEqual(allocate_removal(3, [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO], [], {STORE_PANTRY_DEMO: 1, STORE_GROCERY_DEMO: 1}), {})
        self.assertEqual(allocate_removal(4, [STORE_PANTRY_DEMO, STORE_GROCERY_DEMO], [STORE_MARKET_DEMO],
                                          {STORE_PANTRY_DEMO: 1, STORE_GROCERY_DEMO: 1, STORE_MARKET_DEMO: 5}),
                         {STORE_PANTRY_DEMO: 1, STORE_GROCERY_DEMO: 1, STORE_MARKET_DEMO: 2})


class OperatorPinTests(unittest.TestCase):
    """A pinned store is never written; the other day-eligible stores balance the total."""

    def test_monday_pinned_market_demo_falls_back_to_grocery_demo(self):
        # Mon default split is Market Demo + GROCERY DEMO (6 + 6); with Market Demo pinned GROCERY DEMO takes all 12
        plan = plan_balance(rows([12, 0, 0, 0]), date(2026, 11, 2), pinned_stores=[STORE_MARKET_DEMO])
        self.assertEqual(plan.status, 'ok')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 12})
        self.assertTrue(any('pinned' in n for n in plan.notes))

    def test_pinned_market_demo_pieces_still_count_in_the_total(self):
        # Market Demo pinned at 10 + Burger Joint 4 = 14 -> shortfall 10, all on GROCERY DEMO
        plan = plan_balance(rows([0, 0, 4, 0], market_demo=(0, 10, 10, True)), date(2026, 11, 5),
                            pinned_stores=[STORE_MARKET_DEMO])
        self.assertEqual(plan.total_fo, 14)
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 10})

    def test_subtract_rule_never_drains_a_pinned_store(self):
        # Mon, total 29 -> shortfall 19 > 12 -> remove 5. Market Demo holds 20 filler but is pinned.
        rs = rows([0, 0, 4, 0], market_demo=(0, 20, 20, True), grocery_demo=(0, 5, 5, True))
        plan = plan_balance(rs, date(2026, 11, 2), pinned_stores=[STORE_MARKET_DEMO])
        self.assertEqual(plan.action, 'subtract')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: -5})
        # Tue (Market Demo is only a spill-over store): unpinned it gives up 1, pinned it gives up nothing
        rs = rows([0, 0, 0, 0], market_demo=(0, 25, 25, True), grocery_demo=(0, 2, 2, True), pantry_demo=(0, 2, 2, True))   # 29
        free = plan_balance(rs, date(2026, 11, 3))
        self.assertEqual({w.store_id: w.delta for w in free.writes}, {STORE_GROCERY_DEMO: -2, STORE_PANTRY_DEMO: -2, STORE_MARKET_DEMO: -1})
        plan = plan_balance(rs, date(2026, 11, 3), pinned_stores=[STORE_MARKET_DEMO])
        self.assertNotIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})
        self.assertEqual(plan.action, 'add')                       # only 4 removable without Market Demo
        self.assertEqual(sum(w.delta for w in plan.writes), 19)

    def test_tuesday_add_is_unaffected_by_a_market_demo_pin(self):
        base = plan_balance(rows([12, 12, 4, 6]), date(2026, 11, 3))
        pinned = plan_balance(rows([12, 12, 4, 6]), date(2026, 11, 3), pinned_stores=[STORE_MARKET_DEMO])
        self.assertEqual([(w.store_id, w.delta) for w in base.writes], [(STORE_GROCERY_DEMO, 7), (STORE_PANTRY_DEMO, 7)])
        self.assertEqual([(w.store_id, w.delta) for w in base.writes],
                         [(w.store_id, w.delta) for w in pinned.writes])

    def test_fallback_store_locked_writes_nothing(self):
        plan = plan_balance(rows([12, 0, 0, 0], grocery_demo=(0, 0, 0, False)), date(2026, 11, 2),
                            pinned_stores=[STORE_MARKET_DEMO])
        self.assertEqual(plan.status, 'no_eligible_store'); self.assertEqual(plan.writes, [])

    def test_no_pins_is_the_unpinned_behaviour(self):
        plan = plan_balance(rows([12, 0, 0, 0]), date(2026, 11, 2), pinned_stores=[])
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_MARKET_DEMO: 6, STORE_GROCERY_DEMO: 6})
