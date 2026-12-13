#!/usr/bin/env python3
"""
Initialize Market Demo Autonomous Inventory System
Sets up database and imports your physical count data
"""

from config import get_database
from datetime import datetime, timedelta


def setup_market_demo_inventory():
    """Initialize Market Demo inventory database with your physical count"""

    print("=" * 70)
    print("🏪 MARKET DEMO AUTONOMOUS INVENTORY SYSTEM - INITIALIZATION")
    print("=" * 70)

    # Initialize database
    db = get_database()

    # Step 1: Add Market Demo store
    print("\n📍 Step 1: Adding Market Demo store...")
    db.add_store(
        store_id='70012004',
        store_name='MARKET DEMO',
        store_type='grocery'
    )
    print("✅ Market Demo store added")

    # Step 2: Add bread products
    print("\n🍞 Step 2: Adding bread products...")

    # Example products (you'll add your actual products here)
    products = [
        {
            'product_id': '500103',
            'product_name': 'Sandwich Bread White',
            'shelf_life_days': 10,  # ~1.5 weeks = 10 days
            'tray_factor': 12,
            'reorder_point': 24,  # Reorder when stock falls below 24 units
            'reorder_quantity': 48  # Order 4 trays (48 units)
        },
        {
            'product_id': '510077',
            'product_name': 'Bagels 6pk',
            'shelf_life_days': 10,
            'tray_factor': 8,
            'reorder_point': 16,
            'reorder_quantity': 32
        },
        {
            'product_id': '500109',
            'product_name': 'English Muffins',
            'shelf_life_days': 10,
            'tray_factor': 10,
            'reorder_point': 20,
            'reorder_quantity': 40
        }
    ]

    for product in products:
        db.add_product(**product)
        print(f"  ✅ Added: {product['product_name']}")

    print(f"\n✅ {len(products)} products added")

    print("\n" + "=" * 70)
    print("✅ DATABASE INITIALIZED SUCCESSFULLY!")
    print("=" * 70)
    print("\nNext steps:")
    print("1. Run: python3 autonomous_inventory/add_physical_count.py")
    print("2. Enter your physical count data from yesterday")
    print("3. Import sales predictions from Market Demo historical data")
    print("4. System will calculate autonomous ordering decisions!")
    print("=" * 70)

    db.close()


if __name__ == "__main__":
    setup_market_demo_inventory()
