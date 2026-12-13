#!/usr/bin/env python3
"""
Edit Physical Count Helper
Quick tool to view and update individual product counts
"""
import uuid
from config import get_database, CURRENT_BASELINE_DATE, STORE_ID
import sys
from config import generate_baseline_id


def get_product_info(product_id, count_date=CURRENT_BASELINE_DATE, store_id=STORE_ID):
    """Get current count for a product"""

    db = get_database()
    cursor = db.cursor

    # Get product details with current count
    cursor.execute('''
        SELECT 
            p.product_id,
            p.product_name,
            p.tray_factor,
            pc.quantity_counted,
            pc.count_method,
            pc.count_date
        FROM products p
        LEFT JOIN physical_counts pc ON p.product_id = pc.product_id 
            AND pc.count_date = %s 
            AND pc.store_id = %s
        WHERE p.product_id = %s
    ''', (count_date, store_id, product_id))

    row = cursor.fetchone()
    db.close()

    return dict(row) if row else None


def update_product_count(product_id, new_quantity, count_date=CURRENT_BASELINE_DATE, store_id=STORE_ID):
    """Update the physical count for a product"""

    db = get_database()
    cursor = db.cursor

    # Check if count exists
    cursor.execute('''
        SELECT COUNT(*) as count 
        FROM physical_counts 
        WHERE product_id = %s AND count_date = %s AND store_id = %s
    ''', (product_id, count_date, store_id))

    exists = cursor.fetchone()['count'] > 0

    if exists:
        # Update existing count
        cursor.execute('''
            UPDATE physical_counts 
            SET quantity_counted = %s,
                count_method = 'manual'
            WHERE product_id = %s AND count_date = %s AND store_id = %s
        ''', (new_quantity, product_id, count_date, store_id))
    else:
        # Insert new count
        count_id = f"count_{uuid.uuid4().hex[:16]}"
        baseline_id = generate_baseline_id()
        cursor.execute('''
                       INSERT INTO physical_counts (count_id, product_id, store_id, count_date, quantity_counted,
                                                    count_method, baseline_id)
                       VALUES (%s, %s, %s, %s, %s, 'manual', %s)
                       ''', (count_id, product_id, store_id, count_date, new_quantity, baseline_id))

    db.conn.commit()
    db.close()

    return True


def main():
    """Main entry point"""

    print("\n" + "=" * 70)
    print("📝 EDIT PHYSICAL COUNT")
    print("=" * 70)
    print(f"Baseline Date: {CURRENT_BASELINE_DATE}")
    print(f"Store ID: {STORE_ID}")
    print("=" * 70)

    # Get product ID
    if len(sys.argv) > 1:
        product_id = sys.argv[1]
    else:
        product_id = input("\nEnter Product ID: ").strip()

    if not product_id:
        print("❌ No product ID provided")
        return

    # Get current info
    info = get_product_info(product_id)

    if not info:
        print(f"\n❌ Product {product_id} not found in database")
        return

    # Display current info
    print("\n" + "=" * 70)
    print("CURRENT PRODUCT INFO")
    print("=" * 70)
    print(f"Product ID: {info['product_id']}")
    print(f"Product Name: {info['product_name']}")
    print(f"Tray Factor: {info['tray_factor']}")
    print(f"Current Count: {info['quantity_counted'] if info['quantity_counted'] is not None else 'NOT COUNTED'}")
    print(f"Count Method: {info['count_method'] if info['count_method'] else 'N/A'}")
    print(f"Count Date: {info['count_date'] if info['count_date'] else 'N/A'}")
    print("=" * 70)

    # Get new quantity
    if len(sys.argv) > 2:
        new_qty_input = sys.argv[2]
    else:
        new_qty_input = input("\nEnter NEW quantity (or press Enter to cancel): ").strip()

    if not new_qty_input:
        print("❌ Cancelled")
        return

    try:
        new_qty = int(new_qty_input)
        if new_qty < 0:
            print("❌ Quantity cannot be negative")
            return
    except ValueError:
        print("❌ Invalid quantity - must be a number")
        return

    # Confirm
    old_qty = info['quantity_counted'] if info['quantity_counted'] is not None else 0
    print(f"\n⚠️  CONFIRM UPDATE:")
    print(f"  Product: {info['product_name']}")
    print(f"  OLD Count: {old_qty} units")
    print(f"  NEW Count: {new_qty} units")
    print(f"  Change: {new_qty - old_qty:+d} units")

    confirm = input("\nProceed? (y/n): ").strip().lower()

    if confirm != 'y':
        print("❌ Cancelled")
        return

    # Update
    update_product_count(product_id, new_qty)

    # Verify
    updated_info = get_product_info(product_id)

    print("\n" + "=" * 70)
    print("✅ UPDATE COMPLETE!")
    print("=" * 70)
    print(f"Product: {updated_info['product_name']}")
    print(f"New Count: {updated_info['quantity_counted']} units")
    print(f"Count Method: {updated_info['count_method']}")
    print("=" * 70)

    print("\n💡 TIP: You can also use command line:")
    print(f"   python3 edit_physical_count.py {product_id} {new_qty}")


if __name__ == "__main__":
    main()
