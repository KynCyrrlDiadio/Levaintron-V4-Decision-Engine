#!/usr/bin/env python3
"""
Verify database integrity and show detailed stats
"""

from config import get_database
from collections import Counter


def verify_database():
    print("=" * 70)
    print("🔍 DATABASE VERIFICATION REPORT")
    print("=" * 70)

    db = get_database()

    # Check products table
    db.cursor.execute('SELECT COUNT(*) as count FROM products')
    product_count = db.cursor.fetchone()['count']
    print(f"\n📦 Products Table: {product_count} products")

    # Check stores table
    db.cursor.execute('SELECT * FROM stores')
    stores = db.cursor.fetchall()
    print(f"\n🏪 Stores Table: {len(stores)} stores")
    for store in stores:
        print(f"  - {store['store_name']} ({store['store_id']})")

    # Check physical counts
    db.cursor.execute('''
        SELECT COUNT(*) as total_entries,
               COUNT(DISTINCT product_id) as unique_products,
               COUNT(DISTINCT count_date) as count_dates,
               SUM(quantity_counted) as total_units
        FROM physical_counts
    ''')
    counts = db.cursor.fetchone()
    print(f"\n📊 Physical Counts Table:")
    print(f"  Total entries: {counts['total_entries']}")
    print(f"  Unique products: {counts['unique_products']}")
    print(f"  Count dates: {counts['count_dates']}")
    print(f"  Total units: {counts['total_units']}")

    # Check for duplicates
    db.cursor.execute('''
        SELECT product_id, count_date, COUNT(*) as dup_count
        FROM physical_counts
        GROUP BY product_id, count_date
        HAVING COUNT(*) > 1
    ''')
    duplicates = db.cursor.fetchall()

    if duplicates:
        print(f"\n⚠️  DUPLICATES FOUND: {len(duplicates)} product/date combinations")
        for dup in duplicates:
            db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (dup['product_id'],))
            product_name = db.cursor.fetchone()['product_name']
            print(f"  - {product_name} ({dup['product_id']}) on {dup['count_date']}: {dup['dup_count']} entries")
    else:
        print(f"\n✅ No duplicates found")

    # Check October 30 specific data
    print("\n" + "=" * 70)
    print("📅 OCTOBER 30, 2025 DATA")
    print("=" * 70)

    db.cursor.execute('''
        SELECT COUNT(*) as entries,
               COUNT(DISTINCT product_id) as products,
               SUM(quantity_counted) as units
        FROM physical_counts
        WHERE count_date = '2025-10-30' AND store_id = '70012004'
    ''')
    oct30 = db.cursor.fetchone()
    print(f"  Entries: {oct30['entries']}")
    print(f"  Unique products: {oct30['products']}")
    print(f"  Total units: {oct30['units']}")

    # Top 5 products by quantity
    db.cursor.execute('''
        SELECT p.product_name, pc.quantity_counted
        FROM physical_counts pc
        JOIN products p ON pc.product_id = p.product_id
        WHERE pc.count_date = '2025-10-30' AND pc.store_id = '70012004'
        ORDER BY pc.quantity_counted DESC
        LIMIT 5
    ''')
    top5 = db.cursor.fetchall()
    print(f"\n  Top 5 by quantity:")
    for item in top5:
        print(f"    - {item['product_name']}: {item['quantity_counted']} units")

    print("\n" + "=" * 70)

    db.close()


if __name__ == "__main__":
    verify_database()
