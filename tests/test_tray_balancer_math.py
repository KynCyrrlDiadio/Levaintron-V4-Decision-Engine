#!/usr/bin/env python3
"""Unit tests for tray_balancer_math — numbers taken from the live HUB
Customers grid screenshot of 2026-10-25 (route 7001, SKU 500201, TF 24)."""
import sys
import unittest
from datetime import date

sys.path.insert(0, '.')
from Application_env.ai_orchestrator.tray_balancer_math import (  # noqa: E402
    ColumnRow, compute_shortfall, eligible_stores, split_shortfall, plan_balance,
    STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_COOP, PRODUCT_TRAY_FACTORS, DEFAULT_PRODUCTS,
    subtract_threshold, allocate_removal, expected_target_date,
    filler_stores_for, PRODUCT_FILLER_EXCLUDE, STORE_VALUE_FOODS_DEMO, PRODUCT_LEAD_DAYS, lead_days_for,
)

BURGER_JOINT = ['70012021', '70012022', '70012023', '70012024']


def rows(burger_joint_fo, market_demo=(0, 0, 0, True), grocery_demo=(0, 0, 0, True), coop=(0, 0, 0, True), value_foods_demo=None):
    out = [ColumnRow(store_id=s, fo=f, adjustable=True) for s, f in zip(BURGER_JOINT, burger_joint_fo)]
    for sid, (so, adj, fo, adjus) in ((STORE_MARKET_DEMO, market_demo), (STORE_GROCERY_DEMO, grocery_demo), (STORE_COOP, coop)):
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
        self.assertEqual(eligible_stores(date(2026, 11, 2)), [STORE_COOP, STORE_GROCERY_DEMO])    # Mon
        self.assertEqual(eligible_stores(date(2026, 11, 3)), [STORE_MARKET_DEMO, STORE_GROCERY_DEMO])  # Tue
        self.assertEqual(eligible_stores(date(2026, 11, 4)), [])                         # Wed
        self.assertEqual(eligible_stores(date(2026, 11, 5)), [STORE_COOP, STORE_GROCERY_DEMO])    # Thu
        self.assertEqual(eligible_stores(date(2026, 11, 6)), [STORE_MARKET_DEMO, STORE_GROCERY_DEMO])  # Fri
        self.assertEqual(eligible_stores(date(2026, 11, 7)), [STORE_COOP])               # Sat
        self.assertEqual(eligible_stores(date(2026, 11, 8)), [])                         # Sun


class SplitTests(unittest.TestCase):
    def test_even_and_odd(self):
        self.assertEqual(split_shortfall(14, [STORE_COOP, STORE_GROCERY_DEMO]), {STORE_COOP: 7, STORE_GROCERY_DEMO: 7})
        self.assertEqual(split_shortfall(1, [STORE_COOP, STORE_GROCERY_DEMO]), {STORE_COOP: 1, STORE_GROCERY_DEMO: 0})
        self.assertEqual(split_shortfall(23, [STORE_MARKET_DEMO, STORE_GROCERY_DEMO]), {STORE_MARKET_DEMO: 12, STORE_GROCERY_DEMO: 11})
        self.assertEqual(split_shortfall(13, [STORE_COOP]), {STORE_COOP: 13})
        self.assertEqual(split_shortfall(5, []), {})


class PlanWeek45Tests(unittest.TestCase):
    """Week 45 columns from the screenshot — none balanced yet."""

    def test_mon_nov2_34_needs_14_coop_grocery_demo(self):
        plan = plan_balance(rows([12, 12, 4, 6]), date(2026, 11, 2))
        self.assertEqual(plan.total_fo, 34)
        self.assertEqual(plan.shortfall, 14)
        self.assertEqual(plan.status, 'ok')
        self.assertEqual([(w.store_id, w.delta, w.new_adj) for w in plan.writes],
                         [(STORE_COOP, 7, 7), (STORE_GROCERY_DEMO, 7, 7)])
        self.assertEqual(plan.trays_after, 2)

    def test_tue_nov3_market_demo_so24_plus_burger_joint4_needs_20(self):
        plan = plan_balance(rows([0, 0, 4, 0], market_demo=(24, 0, 24, True)), date(2026, 11, 3))
        self.assertEqual(plan.total_fo, 28)
        self.assertEqual(plan.shortfall, 20)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes],
                         [(STORE_MARKET_DEMO, 10), (STORE_GROCERY_DEMO, 10)])

    def test_thu_nov5_23_needs_1_goes_to_coop(self):
        plan = plan_balance(rows([0, 12, 6, 5]), date(2026, 11, 5))
        self.assertEqual(plan.shortfall, 1)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_COOP, 1)])

    def test_fri_nov6_12_needs_12_market_demo_grocery_demo(self):
        plan = plan_balance(rows([12, 0, 0, 0]), date(2026, 11, 6))
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes],
                         [(STORE_MARKET_DEMO, 6), (STORE_GROCERY_DEMO, 6)])

    def test_sat_nov7_11_needs_13_coop_only(self):
        plan = plan_balance(rows([0, 0, 6, 5]), date(2026, 11, 7))
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_COOP, 13)])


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
                         [(STORE_COOP, 0, 6), (STORE_GROCERY_DEMO, 3, 8)])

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
        plan = plan_balance(rows([12, 12, 4, 6], coop=(0, 0, 0, False)), date(2026, 11, 2))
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
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_COOP, 7), (STORE_GROCERY_DEMO, 7)])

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
    Market Demo' delivery days. Mon/Thu -> Co-op + GROCERY DEMO, Tue/Fri -> GROCERY DEMO + Value Foods Demo,
    nothing on Wed/Sat/Sun. Market Demo itself is never touched."""

    def test_registration(self):
        for sku in ('500109', '500110'):
            self.assertEqual(PRODUCT_TRAY_FACTORS[sku], 12)
            self.assertEqual(PRODUCT_FILLER_EXCLUDE[sku], (STORE_MARKET_DEMO,))
            self.assertEqual(filler_stores_for(sku), (STORE_COOP, STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO))
        self.assertEqual(filler_stores_for('500201'), (STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_COOP))
        self.assertEqual(filler_stores_for(None), (STORE_MARKET_DEMO, STORE_GROCERY_DEMO, STORE_COOP))

    def test_weekday_table(self):
        self.assertEqual(eligible_stores(date(2026, 11, 2), '500109'), [STORE_COOP, STORE_GROCERY_DEMO])    # Mon
        self.assertEqual(eligible_stores(date(2026, 11, 3), '500109'), [STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO])  # Tue
        self.assertEqual(eligible_stores(date(2026, 11, 4), '500109'), [])                         # Wed
        self.assertEqual(eligible_stores(date(2026, 11, 5), '500110'), [STORE_COOP, STORE_GROCERY_DEMO])    # Thu
        self.assertEqual(eligible_stores(date(2026, 11, 6), '500110'), [STORE_GROCERY_DEMO, STORE_VALUE_FOODS_DEMO])  # Fri
        self.assertEqual(eligible_stores(date(2026, 11, 7), '500110'), [])                         # Sat: not balanced
        self.assertEqual(eligible_stores(date(2026, 11, 3)), [STORE_MARKET_DEMO, STORE_GROCERY_DEMO])            # default untouched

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

    def test_tuesday_splits_grocery_demo_and_value_foods_demo_evenly(self):
        # Market Demo 18 + GROCERY DEMO 6 + Value Foods Demo 0 = 24 -> nothing; Market Demo 18 alone = 18 -> shortfall 6 -> 3 + 3
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), value_foods_demo=(0, 0, 0, True)),
                            date(2026, 11, 3), tray_factor=12, sku='500109')
        self.assertEqual(plan.status, 'ok'); self.assertEqual(plan.action, 'add')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_GROCERY_DEMO: 3, STORE_VALUE_FOODS_DEMO: 3})
        self.assertNotIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})

    def test_monday_splits_coop_and_grocery_demo_evenly(self):
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 6, 6, True)), date(2026, 11, 2), tray_factor=12, sku='500110')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_COOP: 3, STORE_GROCERY_DEMO: 3})

    def test_odd_remainder_goes_to_first_priority(self):
        # total 19 -> shortfall 5 -> Co-op 3, GROCERY DEMO 2 on a Monday
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), grocery_demo=(0, 1, 1, True)),
                            date(2026, 11, 2), tray_factor=12, sku='500109')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_COOP: 3, STORE_GROCERY_DEMO: 2})

    def test_subtract_rule_never_drains_market_demo(self):
        # total 29 -> shortfall 7 > 6 -> remove 5 from GROCERY DEMO/Co-op only, even though Market Demo holds 18
        plan = plan_balance(rows([0, 0, 0, 0], market_demo=(0, 18, 18, True), grocery_demo=(0, 6, 6, True), coop=(0, 5, 5, True)),
                            date(2026, 11, 2), tray_factor=12, sku='500110')
        self.assertEqual(plan.action, 'subtract')
        self.assertNotIn(STORE_MARKET_DEMO, {w.store_id for w in plan.writes})
        self.assertEqual(sum(w.delta for w in plan.writes), -5)

    def test_saturday_not_balanced_for_bagels(self):
        plan = plan_balance(rows([0, 0, 0, 0], coop=(0, 7, 7, True)), date(2026, 11, 7), tray_factor=12, sku='500109')
        self.assertEqual(plan.status, 'no_eligible_store'); self.assertEqual(plan.writes, [])
        plan = plan_balance(rows([0, 0, 0, 0], coop=(0, 7, 7, True)), date(2026, 11, 7), tray_factor=9)  # tortilla default: Sat ok
        self.assertEqual(plan.status, 'ok')

    def test_non_bagel_products_unchanged(self):
        plan = plan_balance(rows([0, 0, 4, 0], market_demo=(24, 0, 24, True)), date(2026, 11, 3))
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

    def test_thu_tf9_odd_split_goes_to_coop(self):
        plan = plan_balance(rows([4, 3, 2, 1]), date(2026, 11, 5), tray_factor=9)   # total 10 -> need 8
        self.assertEqual(plan.shortfall, 8)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_COOP, 4), (STORE_GROCERY_DEMO, 4)])
        plan = plan_balance(rows([4, 3, 2, 0]), date(2026, 11, 5), tray_factor=9)   # total 9 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([4, 3, 2, 2]), date(2026, 11, 5), tray_factor=9)   # total 11 -> need 7
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_COOP, 4), (STORE_GROCERY_DEMO, 3)])

    def test_tue_tf9_with_grand_total(self):
        plan = plan_balance(rows([0, 0, 0, 0]), date(2026, 11, 3), tray_factor=9, total_fo_override=20)
        self.assertEqual(plan.shortfall, 7)
        self.assertEqual([(w.store_id, w.delta) for w in plan.writes], [(STORE_MARKET_DEMO, 4), (STORE_GROCERY_DEMO, 3)])
        self.assertEqual(plan.trays_after, 3)


class SubtractRuleTests(unittest.TestCase):
    """Shortfall > half a tray -> remove the excess from existing grocery filler."""

    def test_threshold(self):
        self.assertEqual(subtract_threshold(24), 12)
        self.assertEqual(subtract_threshold(9), 4)

    def test_live_case_49_removes_1_from_grocery_demo(self):
        # 2026-10-25 23:55 run: Co-op 12 / GROCERY DEMO 5 filler, Burger Joint 24, Market Demo 8 -> 49 -> shortfall 23
        plan = plan_balance(rows([1, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 5, 5, True),
                                 coop=(0, 12, 12, True)), date(2026, 10, 29))
        self.assertEqual(plan.total_fo, 49)
        self.assertEqual((plan.shortfall, plan.excess, plan.action), (23, 1, 'subtract'))
        self.assertEqual([(w.store_id, w.delta, w.new_adj) for w in plan.writes], [(STORE_GROCERY_DEMO, -1, 4)])
        self.assertEqual(plan.trays_after, 2)

    def test_exactly_half_tray_still_adds(self):
        plan = plan_balance(rows([12, 0, 0, 0], coop=(0, 12, 12, True)), date(2026, 10, 29))  # 24 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([12, 0, 0, 0], coop=(0, 24, 24, True)), date(2026, 10, 29))  # 36 -> shortfall 12
        self.assertEqual((plan.shortfall, plan.action), (12, 'add'))

    def test_even_removal_remainder_from_lowest_priority(self):
        # Thu, excess 5 with Co-op 3 / GROCERY DEMO 2 -> GROCERY DEMO (lowest) takes the odd piece: Co-op 2, GROCERY DEMO 3? capped at 2
        plan = plan_balance(rows([4, 0, 0, 0], coop=(0, 10, 10, True), grocery_demo=(0, 10, 10, True)),
                            date(2026, 10, 29))   # 24 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([9, 0, 0, 0], coop=(0, 10, 10, True), grocery_demo=(0, 10, 10, True)),
                            date(2026, 10, 29))   # 29 -> shortfall 19, excess 5
        self.assertEqual(plan.action, 'subtract')
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_COOP: -2, STORE_GROCERY_DEMO: -3})

    def test_cap_then_spill_to_market_demo_on_thursday(self):
        # excess 6: Co-op 3 + GROCERY DEMO 2 = 5 removable among eligible; Market Demo holds 8 filler -> spill 1
        plan = plan_balance(rows([0, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))   # 36 + ... = 23+13=36? recompute
        # total = 23 + 8 + 2 + 3 = 36 -> shortfall 12 -> add (boundary). Push total to 42: Market Demo 14.
        plan = plan_balance(rows([0, 12, 6, 5], market_demo=(0, 14, 14, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))   # 42 -> shortfall 6 -> add
        self.assertEqual(plan.action, 'add')
        plan = plan_balance(rows([0, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True), ), date(2026, 10, 29))
        self.assertEqual(plan.total_fo, 36)
        plan = plan_balance(rows([6, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))   # 42 -> shortfall 6 -> add
        self.assertEqual(plan.action, 'add')
        plan = plan_balance(rows([0, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))
        plan = plan_balance(rows([3, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))   # 39 -> shortfall 9 -> add
        self.assertEqual(plan.action, 'add')
        plan = plan_balance(rows([0, 12, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))
        # 30 pieces: Burger Joint 23 - make Burger Joint 17 so total = 17+8+2+3 = 30 -> shortfall 18, excess 6
        plan = plan_balance(rows([0, 6, 6, 5], market_demo=(0, 8, 8, True), grocery_demo=(0, 2, 2, True),
                                 coop=(0, 3, 3, True)), date(2026, 10, 29))
        self.assertEqual((plan.total_fo, plan.shortfall, plan.excess, plan.action), (30, 18, 6, 'subtract'))
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_COOP: -3, STORE_GROCERY_DEMO: -2, STORE_MARKET_DEMO: -1})
        self.assertTrue(any('spilled to Market Demo' in n for n in plan.notes))

    def test_not_enough_filler_falls_back_to_add(self):
        plan = plan_balance(rows([12, 12, 4, 6], coop=(0, 1, 1, True)), date(2026, 11, 2))  # 35 -> shortfall 13
        self.assertEqual((plan.shortfall, plan.excess, plan.action), (13, 11, 'add'))
        self.assertEqual({w.store_id: w.delta for w in plan.writes}, {STORE_COOP: 7, STORE_GROCERY_DEMO: 6})
        self.assertTrue(any('adding instead' in n for n in plan.notes))

    def test_never_cuts_so_or_negative_adj(self):
        # Market Demo Tue S.O. 24 is base demand, not filler; Eastfield ADJ -12 is not removable
        rs = rows([0, 0, 4, 0], market_demo=(24, 0, 24, True))
        rs[1] = ColumnRow(store_id='70012022', so=12, adj=-12, fo=0, adjustable=True)
        plan = plan_balance(rs, date(2026, 11, 3))   # 28 -> shortfall 20, excess 4, nothing removable
        self.assertEqual(plan.action, 'add')

    def test_tf9_shortfall_5_subtracts_4(self):
        plan = plan_balance(rows([3, 2, 2, 0], market_demo=(6, 0, 6, True), coop=(0, 3, 3, True), grocery_demo=(0, 2, 2, True)),
                            date(2026, 10, 29), tray_factor=9)   # 18 -> 0
        self.assertEqual(plan.status, 'nothing_to_do')
        plan = plan_balance(rows([3, 2, 2, 0], market_demo=(6, 0, 6, True), coop=(0, 4, 4, True), grocery_demo=(0, 2, 2, True)),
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
        self.assertEqual(allocate_removal(0, [STORE_COOP], [], {STORE_COOP: 5}), {})
        self.assertEqual(allocate_removal(3, [STORE_COOP, STORE_GROCERY_DEMO], [], {STORE_COOP: 1, STORE_GROCERY_DEMO: 1}), {})
        self.assertEqual(allocate_removal(4, [STORE_COOP, STORE_GROCERY_DEMO], [STORE_MARKET_DEMO],
                                          {STORE_COOP: 1, STORE_GROCERY_DEMO: 1, STORE_MARKET_DEMO: 5}),
                         {STORE_COOP: 1, STORE_GROCERY_DEMO: 1, STORE_MARKET_DEMO: 2})
