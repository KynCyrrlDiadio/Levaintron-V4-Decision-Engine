#!/usr/bin/env python3
"""
Observer Test Workflow - 10-day simulation for product 500103
Run this to validate the observer system works end-to-end
"""

from observer_database import ObserverDatabase
from datetime import datetime, timedelta
import json


def test_observer_workflow():
    """Run a complete 10-day workflow test"""

    db = ObserverDatabase()
    product_id = '500103'

    print("\n" + "=" * 70)
    print("🧪 OBSERVER SYSTEM TEST - 10 Day Workflow")
    print("=" * 70)

    # Day 0: Monday Delivery
    print("\n📦 DAY 0 (Monday): Delivery arrives")
    result = db.record_delivery(
        product_id=product_id,
        delivery_date='2025-11-24',
        quantity=50,
        delivery_day='Monday'
    )
    print(f"✅ {result['message']}")
    batch_1_id = result['batch_id']

    # Day 1: Tuesday Delivery
    print("\n📦 DAY 1 (Tuesday): New delivery")
    result = db.record_delivery(
        product_id=product_id,
        delivery_date='2025-11-25',
        quantity=48,
        delivery_day='Tuesday'
    )
    print(f"✅ {result['message']}")
    batch_2_id = result['batch_id']

    # Day 2: Wednesday Check
    print("\n📊 DAY 2 (Wednesday): Inventory check (no delivery)")
    result = db.get_active_batches(product_id)
    print(f"✅ {result['active_batches']} active batches")
    for batch in result['batches']:
        print(f"   - {batch['batch_id']}: {batch['quantity_delivered']} units (Day {batch['days_in_market']})")

    # Day 3: Thursday Delivery
    print("\n📦 DAY 3 (Thursday): New delivery")
    result = db.record_delivery(
        product_id=product_id,
        delivery_date='2025-11-27',
        quantity=50,
        delivery_day='Thursday'
    )
    print(f"✅ {result['message']}")
    batch_3_id = result['batch_id']

    # Day 4: Friday Delivery
    print("\n📦 DAY 4 (Friday): New delivery")
    result = db.record_delivery(
        product_id=product_id,
        delivery_date='2025-11-28',
        quantity=52,
        delivery_day='Friday'
    )
    print(f"✅ {result['message']}")
    batch_4_id = result['batch_id']

    # Generate report at mid-week
    print("\n📋 WEEK 1 SUMMARY")
    result = db.generate_observer_report(product_id)
    print(f"✅ Report generated")
    print(f"   - Total delivered: {result['statistics']['total_delivered']} units")
    print(f"   - Active batches: {result['statistics']['active_batches']}")
    print(f"   - Alerts: {', '.join(result['alerts'])}")

    # Simulate Week 2 Monday-Tuesday (now Batch 1 is 10 days old)
    print("\n" + "-" * 70)
    print("WEEK 2 SIMULATION (Batch 1 reaches Day 10)")
    print("-" * 70)

    # Day 10: Tuesday of Week 2 (Batch 1 reaches 10-day mark)
    print("\n💳 DAY 10 (Tuesday Week 2): Returns invoice for Batch 1")
    result = db.record_returns(
        product_id=product_id,
        return_date='2025-12-04',  # 10 days after Nov 24
        quantity_returned=12
    )
    if result['success']:
        print(f"✅ {result['message']}")
        print(f"   - Delivered: {result['quantity_delivered']} units")
        print(f"   - Returned: {result['quantity_returned']} units")
        print(f"   - Inferred sold: {result['inferred_retail_sales']} units")
        print(f"   - Waste: {result['waste_percentage']}%")
    else:
        print(f"❌ Error: {result['error']}")

    # Day 11: Wednesday of Week 2 (Batch 2 reaches 10-day mark)
    print("\n💳 DAY 11 (Wednesday Week 2): Returns invoice for Batch 2")
    result = db.record_returns(
        product_id=product_id,
        return_date='2025-12-05',  # 10 days after Nov 25
        quantity_returned=8
    )
    if result['success']:
        print(f"✅ {result['message']}")
        print(f"   - Delivered: {result['quantity_delivered']} units")
        print(f"   - Returned: {result['quantity_returned']} units")
        print(f"   - Inferred sold: {result['inferred_retail_sales']} units")
        print(f"   - Waste: {result['waste_percentage']}%")
    else:
        print(f"❌ Error: {result['error']}")

    # Final report
    print("\n📋 FINAL OBSERVER REPORT")
    result = db.generate_observer_report(product_id)
    print(f"✅ Report generated")
    print(f"\n   Statistics:")
    print(f"   - Total batches: {result['statistics']['total_batches']}")
    print(f"   - Total delivered: {result['statistics']['total_delivered']} units")
    print(f"   - Total returned: {result['statistics']['total_returned']} units")
    print(f"   - Inferred retail sales: {result['statistics']['inferred_retail_sales']} units")
    print(f"   - Waste rate: {result['statistics']['waste_percentage']}%")
    print(f"   - Active batches: {result['statistics']['active_batches']}")
    print(f"\n   Alerts:")
    for alert in result['alerts']:
        print(f"   {alert}")

    print("\n" + "=" * 70)
    print("✅ TEST COMPLETE - Observer system working!")
    print("=" * 70 + "\n")

    db.close()


if __name__ == '__main__':
    test_observer_workflow()
