#!/usr/bin/env python3
"""
Import All Products from Tray Factors Database
Automatically loads all 156 products into autonomous inventory system
"""

import sqlite3
from config import get_database
from pathlib import Path


def import_all_products():
    """Import all products from tray_factors.db into autonomous inventory"""

    print("=" * 70)
    print("📦 IMPORTING ALL PRODUCTS FROM TRAY FACTORS DATABASE")
    print("=" * 70)

    # Check if tray_factors.db exists
    tray_db_path = Path('../tray_factors.db')
    if not tray_db_path.exists():
        tray_db_path = Path('../../tray_factors.db')
    if not tray_db_path.exists():
        tray_db_path = Path('./tray_factors.db')

    if not tray_db_path.exists():
        print("\n❌ Error: tray_factors.db not found!")
        print("Please run this script from the autonomous_inventory directory")
        return

    print(f"\n📂 Reading products from: {tray_db_path}")

    # Connect to tray factors database
    tray_db = sqlite3.connect(str(tray_db_path))
    tray_cursor = tray_db.cursor()

    # Get all products
    tray_cursor.execute("""
        SELECT product_id, product_name, tray_factor 
        FROM product_tray_factors 
        ORDER BY product_name
    """)
    products = tray_cursor.fetchall()

    print(f"✅ Found {len(products)} products in tray_factors.db")

    # Connect to autonomous inventory database
    inv_db = get_database()

    # Import each product
    print("\n📥 Importing products...")
    success_count = 0

    for product_id, product_name, tray_factor in products:
        # Calculate intelligent defaults based on tray factor
        reorder_point = tray_factor * 2  # Reorder when 2 trays left
        reorder_quantity = tray_factor * 2  # Order 2 trays

        success = inv_db.add_product(
            product_id=str(product_id),
            product_name=product_name,
            shelf_life_days=10,  # ~1.5 weeks for bread
            tray_factor=tray_factor,
            reorder_point=reorder_point,
            reorder_quantity=reorder_quantity,
            category='bread'
        )

        if success:
            success_count += 1
            if success_count <= 5 or success_count % 20 == 0:
                print(f"  ✅ [{success_count}/{len(products)}] {product_name}")

    print(f"\n{'=' * 70}")
    print(f"✅ IMPORT COMPLETE!")
    print(f"{'=' * 70}")
    print(f"Products imported: {success_count}/{len(products)}")
    print(f"Store: MARKET DEMO (70012004)")
    print(f"\nAll products now available for:")
    print("  - Physical count entry")
    print("  - Delivery tracking")
    print("  - Sales predictions")
    print("  - Autonomous ordering")
    print("=" * 70)

    tray_db.close()
    inv_db.close()


if __name__ == "__main__":
    import_all_products()
