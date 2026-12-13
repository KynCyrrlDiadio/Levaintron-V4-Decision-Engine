#!/usr/bin/env python3
"""
Add Missing Products to Existing Physical Count
Append products you forgot to add during initial count
"""

from config import get_database
from datetime import datetime
import uuid


def add_missing_products():
    """Add products you forgot during physical count"""

    print("=" * 70)
    print("📝 ADD MISSING PRODUCTS TO EXISTING COUNT")
    print("=" * 70)

    db = get_database()

    # Get count date
    print("\n📅 What date was your physical count?")
    count_date_input = input("Enter date (YYYY-MM-DD) or press Enter for today: ").strip()

    if count_date_input:
        count_date = count_date_input
    else:
        count_date = datetime.now().strftime('%Y-%m-%d')

    print(f"\n✅ Count date: {count_date}")

    # Get all products
    db.cursor.execute('SELECT product_id, product_name FROM products ORDER BY product_name')
    all_products = db.cursor.fetchall()

    # Get products that already have counts for this date
    db.cursor.execute('''
        SELECT DISTINCT product_id 
        FROM physical_counts 
        WHERE count_date = %s
    ''', (count_date,))
    existing_counts = {row['product_id'] for row in db.cursor.fetchall()}

    # Find products without counts
    missing_products = [p for p in all_products if p['product_id'] not in existing_counts]

    if not missing_products:
        print(f"\n✅ All products already have counts for {count_date}")
        print("No missing products to add!")
        return

    print(f"\n📦 Missing Products ({len(missing_products)} products):")
    for i, product in enumerate(missing_products, 1):
        print(f"  {i}. {product['product_id']}: {product['product_name']}")

    print("\n" + "=" * 70)
    print("Enter quantity for each missing product (or 0 to skip)")
    print("=" * 70)

    # Store ID (Market Demo)
    store_id = '70012004'

    # Collect counts
    counts_added = 0

    for product in missing_products:
        while True:
            try:
                qty_input = input(f"\n{product['product_name']} ({product['product_id']}): ").strip()

                if qty_input == '':
                    qty = 0
                    break

                qty = int(qty_input)
                if qty >= 0:
                    break
                else:
                    print("  ❌ Please enter a positive number")
            except ValueError:
                print("  ❌ Please enter a valid number")

        if qty > 0:
            # Add to physical_counts table
            count_id = str(uuid.uuid4())
            db.cursor.execute('''
                INSERT INTO physical_counts (count_id, store_id, product_id, count_date, quantity_counted, count_method)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (count_id, store_id, product['product_id'], count_date, qty, 'manual'))

            counts_added += 1
            print(f"  ✅ Added {qty} units")

    # Commit changes
    db.conn.commit()

    print("\n" + "=" * 70)
    print(f"✅ SUCCESSFULLY ADDED {counts_added} PRODUCTS")
    print("=" * 70)

    # Show summary
    print(f"\n📊 Physical Count Summary for {count_date}:")
    db.cursor.execute('''
        SELECT COUNT(*) as total_products, SUM(quantity_counted) as total_units
        FROM physical_counts
        WHERE count_date = %s
    ''', (count_date,))
    summary = db.cursor.fetchone()

    print(f"  Total products: {summary['total_products']}")
    print(f"  Total units: {summary['total_units']}")

    db.close()

    print("\n✅ Done! You can now run generate_tokens.py to create tokens from this baseline.")


if __name__ == '__main__':
    add_missing_products()
