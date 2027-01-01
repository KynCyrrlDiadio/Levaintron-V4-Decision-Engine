#!/usr/bin/env python3
"""Operator pins in the MLP decision chain — no DB, no model, no HUB.

The bridge is built without __init__ and its data sources are stubbed: the
"MLP" is a threshold rule (order 10 when the shelf is under 18) and the store
sells 3 a day, so every expected number below can be checked by hand.

    python -m unittest tests.test_order_pins_bridge
"""
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, '.')
from Application_env.ai_orchestrator.mlp_inventory_bridge import MLPInventoryBridge  # noqa: E402


def make_bridge(start_stock=20, daily_sales=3.0):
    b = object.__new__(MLPInventoryBridge)
    b.get_inferred_inventory = lambda pid: {'estimated_inventory': start_stock, 'expiring_soon': 0}
    b.get_forecast_for_date = lambda pid, d: {'expected_sales': daily_sales}

    def fake_decision(product_id, target_date=None, pipeline_incoming=0, current_stock=None):
        qty = 10 if current_stock < 18 else 0
        return {'product_id': product_id, 'delivery_date': target_date.strftime('%Y-%m-%d'),
                'mlp_raw_decision': qty, 'final_decision': qty, 'total_units': qty,
                'override_reason': None, 'tray_factor': 10, 'trays_needed': qty / 10,
                'reasoning': 'stub', 'inputs': {'current_stock': current_stock}}
    b.get_mlp_decision = fake_decision
    return b


def dates(*offsets):
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return [{'date': (today + timedelta(days=o)).strftime('%Y-%m-%d'), 'column_index': o} for o in offsets]


def run(bridge, offsets, pins=None):
    ds = dates(*offsets)
    pin_map = {ds[i]['date']: q for i, q in (pins or {}).items()}
    out = bridge.get_multi_date_decisions('500101', ds, pins=pin_map)
    return [(d['final_decision'], d['projected_stock_at_delivery'], d['pinned']) for d in out], out


class PinChainTests(unittest.TestCase):
    OFFS = (2, 3, 5, 6)

    def test_no_pins_matches_pins_none_and_empty(self):
        a, _ = run(make_bridge(), self.OFFS)
        b, _ = run(make_bridge(), self.OFFS, pins={})
        self.assertEqual(a, b)
        self.assertTrue(all(not pinned for _, _, pinned in a))

    def test_cancel_lowers_the_shelf_for_later_dates_only(self):
        base, _ = run(make_bridge(), self.OFFS)
        pinned, raw = run(make_bridge(), self.OFFS, pins={1: 0})
        self.assertEqual(pinned[0], base[0])                 # earlier date untouched
        self.assertEqual(pinned[1][0], 0)                    # the pin itself
        self.assertTrue(pinned[1][2])
        self.assertEqual(pinned[1][1], base[1][1])           # same shelf seen on the pinned date
        self.assertEqual(raw[1]['mlp_unpinned_decision'], base[1][0])
        self.assertEqual(pinned[2][1], base[2][1] - base[1][0])   # later shelf drops by the cancelled order

    def test_pinned_order_is_credited_to_later_dates(self):
        base, _ = run(make_bridge(start_stock=40), self.OFFS)    # plenty of stock: MLP holds everything
        self.assertEqual([q for q, _, _ in base], [0, 0, 0, 0])
        pinned, raw = run(make_bridge(start_stock=40), self.OFFS, pins={0: 20})
        self.assertEqual(pinned[0][0], 20)
        self.assertEqual(pinned[1][1], base[1][1] + 20)
        self.assertEqual(raw[0]['total_units'], 20)
        self.assertEqual(raw[0]['trays_needed'], 2.0)

    def test_two_consecutive_cancels(self):
        base, _ = run(make_bridge(), self.OFFS)
        pinned, _ = run(make_bridge(), self.OFFS, pins={0: 0, 1: 0})
        self.assertEqual([q for q, _, _ in pinned[:2]], [0, 0])
        self.assertLess(pinned[2][1], base[2][1])
        self.assertEqual(pinned[2][0], 10)                   # first free date re-decides from the lower shelf

    def test_raw_model_answer_and_reason_are_kept_for_the_log(self):
        _, raw = run(make_bridge(), self.OFFS, pins={0: 0})
        d = raw[0]
        self.assertEqual(d['mlp_raw_decision'], 10)
        self.assertIn('Operator pin', d['override_reason'])
        self.assertIn('MLP wanted 10', d['override_reason'])
        self.assertTrue(d['reasoning'].startswith('Operator pin'))

    def test_pin_on_a_date_that_is_not_adjustable_changes_nothing(self):
        base, _ = run(make_bridge(), self.OFFS)
        b = make_bridge()
        ds = dates(*self.OFFS)
        out = b.get_multi_date_decisions('500101', ds, pins={'2099-01-01': 0})
        self.assertEqual([(d['final_decision'], d['projected_stock_at_delivery'], d['pinned']) for d in out], base)


if __name__ == '__main__':
    unittest.main(verbosity=2)
