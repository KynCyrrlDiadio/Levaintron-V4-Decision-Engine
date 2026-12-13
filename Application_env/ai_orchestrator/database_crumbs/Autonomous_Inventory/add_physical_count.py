#!/usr/bin/env python3
"""
Add Physical Count Data
Interactive script to input your physical inventory counts
"""

from datetime import datetime
from config import get_database


def add_physical_count_interactive():
    """Interactive script to add physical counts"""

    print("=" * 70)
    print("📸 PHYSICAL INVENTORY COUNT - DATA ENTRY")
    print("=" * 70)

    db = get_database()

    # Get available products
    db.cursor.execute('SELECT product_id, product_name FROM products ORDER BY product_name')
    products = db.cursor.fetchall()

    if not products:
        print("\n❌ No products found! Please run initialize_market_demo.py first.")
        return

    print("\n📦 Available Products:")
    for i, product in enumerate(products, 1):
        print(f"  {i}. {product['product_id']}: {product['product_name']}")

    print("\n" + "=" * 70)
    print("Enter your physical count data (from your shelf photo/manual count)")
    print("=" * 70)

    # Get count date
    print("\n📅 When did you count this inventory?")
    count_date_input = input("Enter date (YYYY-MM-DD) or press Enter for today: ").strip()

    if count_date_input:
        count_date = count_date_input
    else:
        count_date = datetime.now().strftime('%Y-%m-%d')

    print(f"\n✅ Count date: {count_date}")

    # Store ID (Market Demo)
    store_id = '70012004'

    # Collect counts for each product
    counts = []
    print("\n" + "=" * 70)
    print("Enter quantity for each product (or 0 to skip)")
    print("=" * 70)

    for product in products:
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
            counts.append({
                'product_id': product['product_id'],
                'product_name': product['product_name'],
                'quantity': qty
            })

    # Confirm and save
    if not counts:
        print("\n⚠️  No counts entered. Exiting.")
        return

    print("\n" + "=" * 70)
    print("📊 SUMMARY - Physical Count")
    print("=" * 70)
    print(f"Date: {count_date}")
    print(f"Store: MARKET DEMO ({store_id})")
    print(f"\nProducts:")
    total = 0
    for item in counts:
        print(f"  {item['product_name']}: {item['quantity']} units")
        total += item['quantity']
    print(f"\nTotal Units: {total}")
    print("=" * 70)

    confirm = input("\nSave this data? (yes/no): ").strip().lower()

    if confirm in ['yes', 'y']:
        print("\n💾 Saving physical counts...")

        for item in counts:
            count_id = db.insert_physical_count(
                product_id=item['product_id'],
                store_id=store_id,
                quantity=item['quantity'],
                count_date=count_date,
                count_method='manual',
                notes=f"Initial baseline count - {count_date}"
            )

            if count_id:
                print(f"  ✅ {item['product_name']}: {item['quantity']} units saved")
            else:
                print(f"  ❌ Error saving {item['product_name']}")

        print("\n" + "=" * 70)
        print("✅ PHYSICAL COUNT DATA SAVED!")
        print("=" * 70)
        print("\nNext steps:")
        print("1. Add sales predictions: python3 autonomous_inventory/add_sales_predictions.py")
        print("2. Record deliveries: python3 autonomous_inventory/record_delivery.py")
        print("3. View inventory: python3 autonomous_inventory/view_inventory.py")
        print("=" * 70)
    else:
        print("\n❌ Data not saved.")

    db.close()


if __name__ == "__main__":
    add_physical_count_interactive()
