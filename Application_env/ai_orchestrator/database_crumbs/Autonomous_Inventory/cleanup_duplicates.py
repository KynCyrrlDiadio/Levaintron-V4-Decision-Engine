#!/usr/bin/env python3
"""
Clean up duplicate physical counts in Market Demo inventory database
Run this on your local Fedora machine to remove duplicates
"""

from config import get_database
from collections import Counter

def cleanup_duplicates():
    print("=" * 70)
    print("🧹 CLEANING UP DUPLICATE PHYSICAL COUNTS")
    print("=" * 70)
    
    db = get_database()
    
    # Find all physical counts for Oct 30
    db.cursor.execute('''
        SELECT count_id, product_id, quantity_counted, created_at
        FROM physical_counts
        WHERE count_date = '2025-10-30' AND store_id = '70012004'
        ORDER BY product_id, created_at
    ''')
    
    all_counts = db.cursor.fetchall()
    print(f"\nFound {len(all_counts)} total physical count entries for Oct 30")
    
    # Group by product_id
    by_product = {}
    for count in all_counts:
        pid = count['product_id']
        if pid not in by_product:
            by_product[pid] = []
        by_product[pid].append(count)
    
    # Find duplicates
    duplicates = {pid: counts for pid, counts in by_product.items() if len(counts) > 1}
    
    if not duplicates:
        print("\n✅ No duplicates found! Database is clean.")
        db.close()
        return
    
    print(f"\n⚠️  Found {len(duplicates)} products with duplicate entries:")
    
    deleted_count = 0
    for pid, counts in duplicates.items():
        # Get product name
        db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (pid,))
        product_name = db.cursor.fetchone()['product_name']
        
        print(f"\n  Product {pid} ({product_name}): {len(counts)} entries")
        
        # Keep only the FIRST entry (oldest), delete the rest
        keep = counts[0]
        delete = counts[1:]
        
        print(f"    ✅ Keeping: {keep['created_at']} - {keep['quantity_counted']} units")
        
        for dup in delete:
            db.cursor.execute('DELETE FROM physical_counts WHERE count_id = %s', (dup['count_id'],))
            print(f"    🗑️  Deleted: {dup['created_at']} - {dup['quantity_counted']} units")
            deleted_count += 1
    
    db.conn.commit()
    
    # Verify cleanup
    db.cursor.execute('''
        SELECT COUNT(DISTINCT product_id) as unique_products,
               COUNT(*) as total_entries,
               SUM(quantity_counted) as total_units
        FROM physical_counts
        WHERE count_date = '2025-10-30' AND store_id = '70012004'
    ''')
    stats = db.cursor.fetchone()
    
    print("\n" + "=" * 70)
    print("✅ CLEANUP COMPLETE!")
    print("=" * 70)
    print(f"Deleted {deleted_count} duplicate entries")
    print(f"\nCurrent database:")
    print(f"  Unique products: {stats['unique_products']}")
    print(f"  Total entries: {stats['total_entries']}")
    print(f"  Total units: {stats['total_units']}")
    print("\nRun: python3 view_inventory.py to verify")
    print("=" * 70)
    
    db.close()


if __name__ == "__main__":
    cleanup_duplicates()
