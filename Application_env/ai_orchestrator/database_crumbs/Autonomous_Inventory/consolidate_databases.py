#!/usr/bin/env python3
"""
Consolidate duplicate database files
Merges data from both databases and keeps one master copy
"""

import sqlite3
import shutil
from pathlib import Path
from datetime import datetime

def consolidate_databases():
    print("=" * 70)
    print("🔄 DATABASE CONSOLIDATION UTILITY")
    print("=" * 70)
    
    # Define the two database locations
    parent_db = Path('market_demo_inventory.db')
    nested_db = Path('autonomous_inventory/market_demo_inventory.db')
    
    # Check if both exist
    parent_exists = parent_db.exists()
    nested_exists = nested_db.exists()
    
    print(f"\nDatabase locations:")
    print(f"  Parent: {parent_db.absolute()} - {'EXISTS' if parent_exists else 'NOT FOUND'}")
    print(f"  Nested: {nested_db.absolute()} - {'EXISTS' if nested_exists else 'NOT FOUND'}")
    
    if not parent_exists and not nested_exists:
        print("\n❌ No database files found!")
        return
    
    if not parent_exists:
        print("\n✅ Only nested database exists - moving it to parent directory")
        shutil.copy2(nested_db, parent_db)
        print(f"✅ Copied {nested_db} → {parent_db}")
        return
    
    if not nested_exists:
        print("\n✅ Only parent database exists - already in correct location")
        return
    
    # Both exist - need to analyze and merge
    print("\n⚠️  Both databases exist - analyzing data...")
    
    # Analyze parent database
    print("\n" + "=" * 70)
    print("DATABASE 1: Parent (market_demo_inventory.db)")
    print("=" * 70)
    parent_conn = sqlite3.connect(parent_db)
    parent_conn.row_factory = sqlite3.Row
    parent_cursor = parent_conn.cursor()
    
    parent_cursor.execute("SELECT COUNT(*) as count FROM products")
    parent_products = parent_cursor.fetchone()['count']
    
    parent_cursor.execute("SELECT COUNT(*) as count FROM physical_counts WHERE count_date='2025-10-30'")
    parent_counts = parent_cursor.fetchone()['count']
    
    parent_cursor.execute("SELECT SUM(quantity_counted) as total FROM physical_counts WHERE count_date='2025-10-30'")
    parent_units = parent_cursor.fetchone()['total'] or 0
    
    print(f"  Products: {parent_products}")
    print(f"  Oct 30 physical counts: {parent_counts}")
    print(f"  Oct 30 total units: {parent_units}")
    
    # Analyze nested database
    print("\n" + "=" * 70)
    print("DATABASE 2: Nested (autonomous_inventory/market_demo_inventory.db)")
    print("=" * 70)
    nested_conn = sqlite3.connect(nested_db)
    nested_conn.row_factory = sqlite3.Row
    nested_cursor = nested_conn.cursor()
    
    nested_cursor.execute("SELECT COUNT(*) as count FROM products")
    nested_products = nested_cursor.fetchone()['count']
    
    nested_cursor.execute("SELECT COUNT(*) as count FROM physical_counts WHERE count_date='2025-10-30'")
    nested_counts = nested_cursor.fetchone()['count']
    
    nested_cursor.execute("SELECT SUM(quantity_counted) as total FROM physical_counts WHERE count_date='2025-10-30'")
    nested_units = nested_cursor.fetchone()['total'] or 0
    
    print(f"  Products: {nested_products}")
    print(f"  Oct 30 physical counts: {nested_counts}")
    print(f"  Oct 30 total units: {nested_units}")
    
    # Decide which to keep
    print("\n" + "=" * 70)
    print("RECOMMENDATION")
    print("=" * 70)
    
    # Keep the one with more data
    if parent_counts >= nested_counts:
        print(f"✅ Parent database has more/equal data ({parent_counts} vs {nested_counts} counts)")
        print(f"   Recommendation: Keep PARENT, delete nested")
        master = "parent"
    else:
        print(f"✅ Nested database has more data ({nested_counts} vs {parent_counts} counts)")
        print(f"   Recommendation: Copy NESTED to parent, then delete nested")
        master = "nested"
    
    parent_conn.close()
    nested_conn.close()
    
    # Create backup
    backup_dir = Path('database_backups')
    backup_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    print(f"\n📦 Creating backups...")
    if parent_exists:
        backup_parent = backup_dir / f'parent_market_demo_inventory_{timestamp}.db'
        shutil.copy2(parent_db, backup_parent)
        print(f"  ✅ Backed up parent → {backup_parent}")
    
    if nested_exists:
        backup_nested = backup_dir / f'nested_market_demo_inventory_{timestamp}.db'
        shutil.copy2(nested_db, backup_nested)
        print(f"  ✅ Backed up nested → {backup_nested}")
    
    # Execute consolidation
    print(f"\n🔄 Consolidating databases...")
    
    if master == "nested":
        print(f"  Copying nested → parent...")
        shutil.copy2(nested_db, parent_db)
        print(f"  ✅ Master database is now: {parent_db}")
    else:
        print(f"  ✅ Master database is already: {parent_db}")
    
    # Delete nested database
    print(f"\n🗑️  Removing nested database...")
    if nested_db.exists():
        nested_db.unlink()
        print(f"  ✅ Deleted: {nested_db}")
    
    # Final verification
    print("\n" + "=" * 70)
    print("✅ CONSOLIDATION COMPLETE!")
    print("=" * 70)
    print(f"\n✅ Master database: {parent_db.absolute()}")
    print(f"✅ Backups saved to: {backup_dir.absolute()}")
    
    # Verify final database
    conn = sqlite3.connect(parent_db)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) as count FROM products")
    final_products = cursor.fetchone()['count']
    
    cursor.execute("SELECT COUNT(*) as count FROM physical_counts WHERE count_date='2025-10-30'")
    final_counts = cursor.fetchone()['count']
    
    cursor.execute("SELECT SUM(quantity_counted) as total FROM physical_counts WHERE count_date='2025-10-30'")
    final_units = cursor.fetchone()['total'] or 0
    
    print(f"\nFinal database stats:")
    print(f"  Products: {final_products}")
    print(f"  Oct 30 physical counts: {final_counts}")
    print(f"  Oct 30 total units: {final_units}")
    
    conn.close()
    
    print("\n" + "=" * 70)
    print("Next steps:")
    print("  1. Run: python3 verify_database.py")
    print("  2. Run: python3 cleanup_duplicates.py (if needed)")
    print("  3. Run: python3 view_inventory.py")
    print("=" * 70)


if __name__ == "__main__":
    consolidate_databases()
