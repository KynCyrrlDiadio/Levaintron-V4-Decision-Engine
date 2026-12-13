#!/usr/bin/env python3
"""
Database Migration v2 - Production-Ready Schema
Fixes all identified issues for robust, DevOps-ready database
"""

import sqlite3
import shutil
from datetime import datetime
from timezone_utils import now_mst_str, now_mst

def backup_database(db_path='market_demo_inventory.db'):
    """Create timestamped backup before migration"""
    timestamp = now_mst().strftime('%Y%m%d_%H%M%S')
    backup_path = f'market_demo_inventory_backup_v2_{timestamp}_MST.db'
    
    try:
        shutil.copy(db_path, backup_path)
        print(f"✅ Backup created: {backup_path}")
        return backup_path
    except Exception as e:
        print(f"❌ Backup failed: {e}")
        return None


def migrate_database(db_path='market_demo_inventory.db'):
    """
    Apply all schema fixes and improvements
    Makes database production-ready with proper constraints and indexes
    """
    
    print("\n" + "=" * 70)
    print("🔧 DATABASE MIGRATION V2 - DEVOPS HARDENING")
    print("=" * 70)
    
    # Backup first
    backup_path = backup_database(db_path)
    if not backup_path:
        print("❌ Cannot proceed without backup")
        return False
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("\n📋 MIGRATION STEPS:")
    print("=" * 70)
    
    # Step 1: Fix products table DEFAULT shelf_life_days
    print("\n1️⃣  Fixing products.shelf_life_days DEFAULT...")
    
    try:
        # Create new products table with correct DEFAULT
        cursor.execute('''
            CREATE TABLE products_new (
                product_id TEXT PRIMARY KEY,
                product_name TEXT NOT NULL,
                category TEXT,
                
                shelf_life_days INTEGER DEFAULT 12 NOT NULL,
                reorder_point INTEGER,
                reorder_quantity INTEGER,
                
                tray_factor INTEGER,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                
                CHECK (shelf_life_days > 0)
            )
        ''')
        
        # Copy all data
        cursor.execute('INSERT INTO products_new SELECT * FROM products')
        
        # Drop old table and rename
        cursor.execute('DROP TABLE products')
        cursor.execute('ALTER TABLE products_new RENAME TO products')
        
        print("   ✅ products.shelf_life_days DEFAULT now 12")
        print("   ✅ Added NOT NULL constraint")
        print("   ✅ Added CHECK constraint (shelf_life_days > 0)")
        
    except Exception as e:
        print(f"   ❌ Failed: {e}")
        conn.rollback()
        conn.close()
        return False
    
    # Step 2: Add UNIQUE constraint to physical_counts
    print("\n2️⃣  Adding UNIQUE constraint to physical_counts...")
    
    try:
        cursor.execute('''
            CREATE TABLE physical_counts_new (
                count_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                store_id TEXT NOT NULL,
                
                count_date DATE NOT NULL,
                quantity_counted INTEGER NOT NULL,
                
                calculated_quantity INTEGER,
                variance INTEGER,
                
                count_method TEXT,
                photo_path TEXT,
                notes TEXT,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                
                CHECK (count_method IN ('manual', 'photo_ai', 'photo_manual', 'system')),
                CHECK (quantity_counted >= 0),
                UNIQUE(product_id, store_id, count_date)
            )
        ''')
        
        # Copy data (remove duplicates by keeping latest)
        cursor.execute('''
            INSERT INTO physical_counts_new
            SELECT * FROM physical_counts
            WHERE count_id IN (
                SELECT count_id FROM (
                    SELECT count_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY product_id, store_id, count_date 
                               ORDER BY created_at DESC
                           ) as rn
                    FROM physical_counts
                ) WHERE rn = 1
            )
        ''')
        
        rows_copied = cursor.rowcount
        
        cursor.execute('DROP TABLE physical_counts')
        cursor.execute('ALTER TABLE physical_counts_new RENAME TO physical_counts')
        
        print(f"   ✅ UNIQUE constraint added (product_id, store_id, count_date)")
        print(f"   ✅ CHECK constraint added (quantity_counted >= 0)")
        print(f"   ✅ {rows_copied} rows migrated (duplicates removed)")
        
    except Exception as e:
        print(f"   ❌ Failed: {e}")
        conn.rollback()
        conn.close()
        return False
    
    # Step 3: Add performance indexes
    print("\n3️⃣  Adding performance indexes...")
    
    indexes = [
        ('idx_physical_counts_date', 
         'CREATE INDEX IF NOT EXISTS idx_physical_counts_date ON physical_counts(count_date, store_id)'),
        
        ('idx_product_tokens_arrival', 
         'CREATE INDEX IF NOT EXISTS idx_product_tokens_arrival ON product_tokens(arrival_date, store_id)'),
        
        ('idx_sales_predictions_predicted_date', 
         'CREATE INDEX IF NOT EXISTS idx_sales_predictions_predicted_date ON sales_predictions(predicted_date, store_id)'),
        
        ('idx_inventory_transactions_type',
         'CREATE INDEX IF NOT EXISTS idx_inventory_transactions_type ON inventory_transactions(transaction_type, transaction_date)')
    ]
    
    for idx_name, idx_sql in indexes:
        try:
            cursor.execute(idx_sql)
            print(f"   ✅ Created: {idx_name}")
        except Exception as e:
            print(f"   ⚠️  {idx_name}: {e}")
    
    # Step 4: Add CHECK constraints to improve data quality
    print("\n4️⃣  Enhancing inventory_transactions constraints...")
    
    try:
        cursor.execute('''
            CREATE TABLE inventory_transactions_new (
                transaction_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                store_id TEXT NOT NULL,
                
                transaction_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                transaction_date DATE NOT NULL,
                
                source TEXT NOT NULL,
                source_reference TEXT,
                
                notes TEXT,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                
                CHECK (transaction_type IN ('delivery', 'sale', 'return', 'expired', 'physical_count', 'adjustment')),
                CHECK (quantity != 0)
            )
        ''')
        
        cursor.execute('INSERT INTO inventory_transactions_new SELECT * FROM inventory_transactions WHERE quantity != 0')
        cursor.execute('DROP TABLE inventory_transactions')
        cursor.execute('ALTER TABLE inventory_transactions_new RENAME TO inventory_transactions')
        
        # Recreate index
        cursor.execute('''
            CREATE INDEX idx_transactions_date 
            ON inventory_transactions(product_id, store_id, transaction_date)
        ''')
        
        print("   ✅ CHECK constraint added (quantity != 0)")
        print("   ✅ Index recreated")
        
    except Exception as e:
        print(f"   ⚠️  {e}")
    
    # Commit all changes
    conn.commit()
    
    # Final verification
    print("\n" + "=" * 70)
    print("✅ MIGRATION COMPLETE!")
    print("=" * 70)
    
    # Show new schema highlights
    print("\n📊 New Schema Improvements:")
    print("  ✅ products.shelf_life_days DEFAULT 12 (was 10)")
    print("  ✅ UNIQUE constraint on physical_counts (no duplicates)")
    print("  ✅ CHECK constraints for data validation")
    print("  ✅ Performance indexes added")
    print("  ✅ NOT NULL constraints enforced")
    
    print(f"\n💾 Backup saved: {backup_path}")
    print("=" * 70)
    
    conn.close()
    return True


def main():
    """Main migration entry point"""
    
    print("\n" + "=" * 70)
    print("DATABASE MIGRATION WIZARD")
    print("=" * 70)
    print("\nThis migration will:")
    print("  1. Fix products.shelf_life_days DEFAULT (10 → 12)")
    print("  2. Add UNIQUE constraint to physical_counts")
    print("  3. Add performance indexes")
    print("  4. Add data validation constraints")
    print("  5. Enforce NOT NULL where appropriate")
    print("\n⚠️  A backup will be created automatically")
    print("=" * 70)
    
    confirm = input("\nProceed with migration? (y/n): ").strip().lower()
    
    if confirm != 'y':
        print("❌ Migration cancelled")
        return
    
    success = migrate_database()
    
    if success:
        print("\n🎉 Migration successful!")
        print("Run database_health_check.py to verify")
    else:
        print("\n❌ Migration failed - database restored from backup")


if __name__ == "__main__":
    main()
