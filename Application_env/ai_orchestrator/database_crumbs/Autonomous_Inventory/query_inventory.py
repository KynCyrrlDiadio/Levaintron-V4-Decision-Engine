#!/usr/bin/env python3
"""
Custom Inventory Queries
Query your inventory data in different ways
"""

from timezone_utils import now_mst, now_mst_str
from config import get_database
import sys


def show_all_products_with_stock(db, store_id):
    """Show all products that have inventory"""
    print("\n" + "=" * 70)
    print("📦 ALL PRODUCTS WITH CURRENT STOCK")
    print("=" * 70)

    db.cursor.execute('''
        SELECT p.product_id, p.product_name, COUNT(pt.token_id) as stock
        FROM products p
        LEFT JOIN product_tokens pt ON p.product_id = pt.product_id 
            AND pt.store_id = %s AND pt.status = 'in_stock'
        GROUP BY p.product_id, p.product_name
        HAVING COUNT(pt.token_id) > 0
        ORDER BY p.product_name
    ''', (store_id,))

    products = db.cursor.fetchall()
    total = 0

    for i, row in enumerate(products, 1):
        print(f"{i}. {row['product_name']} ({row['product_id']}): {row['stock']} units")
        total += row['stock']

    print(f"\nTotal: {len(products)} products with {total} units in stock")


def show_zero_stock_products(db, store_id):
    """Show products with zero inventory"""
    print("\n" + "=" * 70)
    print("⚠️  PRODUCTS WITH ZERO STOCK")
    print("=" * 70)

    db.cursor.execute('''
        SELECT p.product_id, p.product_name
        FROM products p
        LEFT JOIN product_tokens pt ON p.product_id = pt.product_id 
            AND pt.store_id = %s AND pt.status = 'in_stock'
        WHERE pt.token_id IS NULL
        ORDER BY p.product_name
    ''', (store_id,))

    products = db.cursor.fetchall()

    for i, row in enumerate(products, 1):
        print(f"{i}. {row['product_name']} ({row['product_id']})")

    print(f"\nTotal: {len(products)} products with zero stock")


def show_physical_counts_summary(db, store_id):
    """Show summary of physical count data"""
    print("\n" + "=" * 70)
    print("📸 PHYSICAL COUNT SUMMARY (October 30, 2025)")
    print("=" * 70)

    db.cursor.execute('''
        SELECT pc.product_id, p.product_name, pc.quantity_counted, pc.count_date
        FROM physical_counts pc
        JOIN products p ON pc.product_id = p.product_id
        WHERE pc.store_id = %s AND pc.count_date = '2025-10-30'
        ORDER BY p.product_name
    ''', (store_id,))

    counts = db.cursor.fetchall()
    total = 0

    for i, row in enumerate(counts, 1):
        if row['quantity_counted'] > 0:
            print(f"{i}. {row['product_name']}: {row['quantity_counted']} units")
            total += row['quantity_counted']

    print(f"\nTotal: {len([c for c in counts if c['quantity_counted'] > 0])} products, {total} units counted")


def export_to_csv(db, store_id):
    """Export current inventory to CSV file"""
    import csv

    filename = f"market_demo_inventory_{now_mst().strftime('%Y%m%d_%H%M%S')}_MST.csv"

    db.cursor.execute('''
        SELECT p.product_id, p.product_name, p.tray_factor, 
               COUNT(pt.token_id) as current_stock,
               p.reorder_point, p.reorder_quantity
        FROM products p
        LEFT JOIN product_tokens pt ON p.product_id = pt.product_id 
            AND pt.store_id = %s AND pt.status = 'in_stock'
        GROUP BY p.product_id, p.product_name, p.tray_factor, p.reorder_point, p.reorder_quantity
        ORDER BY p.product_name
    ''', (store_id,))

    products = db.cursor.fetchall()

    with open(filename, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Product ID', 'Product Name', 'Tray Factor', 'Current Stock', 'Reorder Point', 'Reorder Qty'])

        for row in products:
            writer.writerow([
                row['product_id'],
                row['product_name'],
                row['tray_factor'],
                row['current_stock'],
                row['reorder_point'],
                row['reorder_quantity']
            ])

    print(f"\n✅ Exported to: {filename}")
    return filename


def main():
    """Main menu for inventory queries"""

    print("=" * 70)
    print("🔍 MARKET DEMO INVENTORY DATABASE QUERIES")
    print("=" * 70)

    db = get_database()
    store_id = '70012004'  # Market Demo

    if len(sys.argv) > 1:
        option = sys.argv[1]
    else:
        print("\nAvailable queries:")
        print("  1. All products with stock")
        print("  2. Products with zero stock")
        print("  3. Physical count summary (Oct 30)")
        print("  4. Export to CSV")
        print("  5. All of the above")

        option = input("\nSelect option (1-5): ").strip()

    if option in ['1', '5']:
        show_all_products_with_stock(db, store_id)

    if option in ['2', '5']:
        show_zero_stock_products(db, store_id)

    if option in ['3', '5']:
        show_physical_counts_summary(db, store_id)

    if option in ['4', '5']:
        export_to_csv(db, store_id)

    print("\n" + "=" * 70)

    db.close()


if __name__ == "__main__":
    main()
