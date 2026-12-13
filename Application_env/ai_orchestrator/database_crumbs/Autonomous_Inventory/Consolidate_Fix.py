#!/usr/bin/env python3
"""
MASTER CLEANUP SCRIPT
Consolidates databases, removes duplicates, and verifies everything
RUN THIS FROM: Market_Demo_autonomous_inventory directory
"""

import sqlite3
import shutil
from pathlib import Path
from datetime import datetime
from collections import Counter

print("""
╔═══════════════════════════════════════════════════════════════════╗
║                 MARKET DEMO DATABASE MASTER CLEANUP                     ║
║                                                                    ║
║  This will:                                                        ║
║    1. Find and consolidate duplicate database files               ║
║    2. Remove duplicate physical count entries                     ║
║    3. Verify data integrity                                       ║
║    4. Create backups before any changes                           ║
╚═══════════════════════════════════════════════════════════════════╝
""")

# STEP 1: Find databases
print("\n" + "=" * 70)
print("STEP 1: LOCATE DATABASE FILES")
print("=" * 70)

parent_db = Path('market_demo_inventory.db')
nested_db = Path('autonomous_inventory/market_demo_inventory.db')

print(f"\nSearching for database files...")
print(f"  Parent: {parent_db} - {'✅ FOUND' if parent_db.exists() else '❌ NOT FOUND'}")
print(f"  Nested: {nested_db} - {'✅ FOUND' if nested_db.exists() else '❌ NOT FOUND'}")

if not parent_db.exists() and not nested_db.exists():
    print("\n❌ ERROR: No database files found!")
    print("Make sure you're in the Market_Demo_autonomous_inventory directory")
    exit(1)

# STEP 2: Create backups
print("\n" + "=" * 70)
print("STEP 2: CREATE BACKUPS")
print("=" * 70)

backup_dir = Path('database_backups')
backup_dir.mkdir(exist_ok=True)
timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

if parent_db.exists():
    backup_parent = backup_dir / f'parent_backup_{timestamp}.db'
    shutil.copy2(parent_db, backup_parent)
    print(f"✅ Backed up: {backup_parent}")

if nested_db.exists():
    backup_nested = backup_dir / f'nested_backup_{timestamp}.db'
    shutil.copy2(nested_db, backup_nested)
    print(f"✅ Backed up: {backup_nested}")

# STEP 3: Analyze both databases
print("\n" + "=" * 70)
print("STEP 3: ANALYZE DATABASES")
print("=" * 70)

def analyze_db(db_path, name):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) as count FROM products")
    products = cursor.fetchone()['count']
    
    cursor.execute("SELECT COUNT(DISTINCT product_id) as unique_products, COUNT(*) as total_entries, SUM(quantity_counted) as total_units FROM physical_counts WHERE count_date='2025-10-30'")
    counts = cursor.fetchone()
    
    print(f"\n{name}:")
    print(f"  Total products: {products}")
    print(f"  Oct 30 unique products: {counts['unique_products']}")
    print(f"  Oct 30 total entries: {counts['total_entries']}")
    print(f"  Oct 30 total units: {counts['total_units'] or 0}")
    
    # Check for duplicates
    cursor.execute('''
        SELECT product_id, COUNT(*) as dup_count
        FROM physical_counts
        WHERE count_date = '2025-10-30'
        GROUP BY product_id
        HAVING COUNT(*) > 1
    ''')
    duplicates = cursor.fetchall()
    
    if duplicates:
        print(f"  ⚠️  Duplicates: {len(duplicates)} products with duplicate entries")
    else:
        print(f"  ✅ No duplicates")
    
    conn.close()
    return counts['total_entries'], counts['total_units'] or 0

if parent_db.exists():
    parent_entries, parent_units = analyze_db(parent_db, "PARENT DATABASE")
else:
    parent_entries, parent_units = 0, 0

if nested_db.exists():
    nested_entries, nested_units = analyze_db(nested_db, "NESTED DATABASE")
else:
    nested_entries, nested_units = 0, 0

# STEP 4: Consolidate
print("\n" + "=" * 70)
print("STEP 4: CONSOLIDATE DATABASES")
print("=" * 70)

if not parent_db.exists():
    print("Moving nested database to parent location...")
    shutil.move(nested_db, parent_db)
    print(f"✅ Moved {nested_db} → {parent_db}")
elif nested_db.exists():
    # Both exist - keep the better one
    if nested_entries > parent_entries or nested_units > parent_units:
        print(f"Nested database has more data - replacing parent...")
        parent_db.unlink()
        shutil.copy2(nested_db, parent_db)
        print(f"✅ Copied nested → parent")
    else:
        print(f"Parent database has equal or more data - keeping it...")
    
    # Remove nested
    nested_db.unlink()
    print(f"✅ Removed nested database")
else:
    print("✅ Single database already exists in parent location")

# STEP 5: Remove duplicates
print("\n" + "=" * 70)
print("STEP 5: REMOVE DUPLICATE ENTRIES")
print("=" * 70)

conn = sqlite3.connect(parent_db)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

# Find duplicates
cursor.execute('''
    SELECT product_id, COUNT(*) as dup_count
    FROM physical_counts
    WHERE count_date = '2025-10-30'
    GROUP BY product_id
    HAVING COUNT(*) > 1
''')
duplicates = cursor.fetchall()

if duplicates:
    print(f"\n⚠️  Found {len(duplicates)} products with duplicate entries")
    
    deleted = 0
    for dup in duplicates:
        pid = dup['product_id']
        
        # Get all entries for this product
        cursor.execute('''
            SELECT count_id, created_at, quantity_counted
            FROM physical_counts
            WHERE product_id = %s AND count_date = '2025-10-30'
            ORDER BY created_at
        ''', (pid,))
        entries = cursor.fetchall()
        
        # Get product name
        cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (pid,))
        product_name = cursor.fetchone()['product_name']
        
        print(f"\n  Product {pid} ({product_name}): {len(entries)} entries")
        
        # Keep first, delete rest
        keep = entries[0]
        print(f"    ✅ Keeping: {keep['created_at']} - {keep['quantity_counted']} units")
        
        for entry in entries[1:]:
            cursor.execute('DELETE FROM physical_counts WHERE count_id = %s', (entry['count_id'],))
            print(f"    🗑️  Deleted: {entry['created_at']} - {entry['quantity_counted']} units")
            deleted += 1
    
    conn.commit()
    print(f"\n✅ Deleted {deleted} duplicate entries")
else:
    print("✅ No duplicates found - database is clean")

# STEP 6: Final verification
print("\n" + "=" * 70)
print("STEP 6: FINAL VERIFICATION")
print("=" * 70)

cursor.execute('''
    SELECT COUNT(DISTINCT product_id) as unique_products,
           COUNT(*) as total_entries,
           SUM(quantity_counted) as total_units
    FROM physical_counts
    WHERE count_date = '2025-10-30'
''')
final = cursor.fetchone()

print(f"\n✅ CONSOLIDATED DATABASE:")
print(f"  Location: {parent_db.absolute()}")
print(f"  Unique products: {final['unique_products']}")
print(f"  Total entries: {final['total_entries']}")
print(f"  Total units: {final['total_units']}")

# Show top 5 products
cursor.execute('''
    SELECT p.product_name, pc.quantity_counted
    FROM physical_counts pc
    JOIN products p ON pc.product_id = p.product_id
    WHERE pc.count_date = '2025-10-30'
    ORDER BY pc.quantity_counted DESC
    LIMIT 5
''')
top5 = cursor.fetchall()

print(f"\n  Top 5 products by quantity:")
for item in top5:
    print(f"    • {item['product_name']}: {item['quantity_counted']} units")

conn.close()

print("\n" + "=" * 70)
print("✅ ALL CLEANUP COMPLETE!")
print("=" * 70)
print(f"\n✅ Master database: {parent_db.absolute()}")
print(f"✅ Backups saved to: {backup_dir.absolute()}")
print(f"\nYou can now run: python3 view_inventory.py")
print("=" * 70)
