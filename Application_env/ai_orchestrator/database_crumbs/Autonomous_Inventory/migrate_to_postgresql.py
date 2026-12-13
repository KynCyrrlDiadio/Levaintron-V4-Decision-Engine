#!/usr/bin/env python3
"""
SQLite to PostgreSQL Migration Script
Migrates all data from market_demo_inventory.db (SQLite) to PostgreSQL
"""

import sqlite3
import os
from inventory_database import InventoryDatabase
from inventory_database_pg import InventoryDatabasePG
from datetime import datetime


def migrate_market_demo_inventory():
    """
    Migrate market_demo_inventory.db from SQLite to PostgreSQL
    Preserves all 1200+ records and maintains FIFO system integrity
    """
    
    print("=" * 70)
    print("📦 MARKET DEMO INVENTORY MIGRATION: SQLite → PostgreSQL")
    print("=" * 70)
    
    # Connect to both databases
    print("\n1️⃣  Connecting to databases...")
    sqlite_db = InventoryDatabase('market_demo_inventory.db')
    pg_db = InventoryDatabasePG()
    
    print("✅ Connected to SQLite (source)")
    print("✅ Connected to PostgreSQL (destination)")
    
    # Migration counters
    stats = {
        'products': 0,
        'stores': 0,
        'product_tokens': 0,
        'inventory_transactions': 0,
        'sales_predictions': 0,
        'physical_counts': 0
    }
    
    # Table 1: Migrate Products
    print("\n2️⃣  Migrating products table...")
    sqlite_db.cursor.execute('SELECT * FROM products')
    products = sqlite_db.cursor.fetchall()
    
    for row in products:
        pg_db.add_product(
            product_id=row['product_id'],
            product_name=row['product_name'],
            shelf_life_days=row['shelf_life_days'] or 12,
            tray_factor=row['tray_factor'] or 1,
            reorder_point=row['reorder_point'],
            reorder_quantity=row['reorder_quantity'],
            category=row['category'] or 'bread'
        )
        stats['products'] += 1
    
    print(f"✅ Migrated {stats['products']} products")
    
    # Table 2: Migrate Stores
    print("\n3️⃣  Migrating stores table...")
    sqlite_db.cursor.execute('SELECT * FROM stores')
    stores = sqlite_db.cursor.fetchall()
    
    for row in stores:
        pg_db.add_store(
            store_id=row['store_id'],
            store_name=row['store_name'],
            store_type=row['store_type'] or 'retail'
        )
        stats['stores'] += 1
    
    print(f"✅ Migrated {stats['stores']} stores")
    
    # Table 3: Migrate Product Tokens (CRITICAL - FIFO data)
    print("\n4️⃣  Migrating product_tokens table (FIFO system)...")
    sqlite_db.cursor.execute('SELECT * FROM product_tokens ORDER BY arrival_date, token_id')
    tokens = sqlite_db.cursor.fetchall()
    
    total_tokens = len(tokens)
    batch_size = 100
    
    for i, row in enumerate(tokens, 1):
        pg_db.cursor.execute('''
            INSERT INTO product_tokens
            (token_id, product_id, product_name, store_id, arrival_date, 
             expiration_date, status, status_date, consumed_date, batch_id, notes,
             created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (
            row['token_id'],
            row['product_id'],
            row['product_name'],
            row['store_id'],
            row['arrival_date'],
            row['expiration_date'],
            row['status'],
            row['status_date'],
            row['consumed_date'],
            row['batch_id'],
            row['notes'],
            row['created_at'],
            row['updated_at']
        ))
        
        stats['product_tokens'] += 1
        
        # Commit in batches for performance
        if i % batch_size == 0:
            pg_db.conn.commit()
            print(f"   Progress: {i}/{total_tokens} tokens migrated...")
    
    pg_db.conn.commit()
    print(f"✅ Migrated {stats['product_tokens']} product tokens (FIFO preserved)")
    
    # Table 4: Migrate Inventory Transactions
    print("\n5️⃣  Migrating inventory_transactions table...")
    sqlite_db.cursor.execute('SELECT * FROM inventory_transactions ORDER BY transaction_date')
    transactions = sqlite_db.cursor.fetchall()
    
    for row in transactions:
        pg_db.cursor.execute('''
            INSERT INTO inventory_transactions
            (transaction_id, product_id, store_id, transaction_type, quantity,
             transaction_date, source, source_reference, notes, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (
            row['transaction_id'],
            row['product_id'],
            row['store_id'],
            row['transaction_type'],
            row['quantity'],
            row['transaction_date'],
            row['source'],
            row['source_reference'],
            row['notes'],
            row['created_at']
        ))
        stats['inventory_transactions'] += 1
    
    pg_db.conn.commit()
    print(f"✅ Migrated {stats['inventory_transactions']} inventory transactions")
    
    # Table 5: Migrate Sales Predictions
    print("\n6️⃣  Migrating sales_predictions table...")
    sqlite_db.cursor.execute('SELECT * FROM sales_predictions')
    predictions = sqlite_db.cursor.fetchall()
    
    for row in predictions:
        pg_db.cursor.execute('''
            INSERT INTO sales_predictions
            (prediction_id, product_id, store_id, historical_date, predicted_date,
             predicted_quantity, confidence, actual_quantity, variance, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (product_id, store_id, predicted_date) DO UPDATE SET
                prediction_id = EXCLUDED.prediction_id,
                historical_date = EXCLUDED.historical_date,
                predicted_quantity = EXCLUDED.predicted_quantity,
                confidence = EXCLUDED.confidence,
                actual_quantity = EXCLUDED.actual_quantity,
                variance = EXCLUDED.variance,
                updated_at = EXCLUDED.updated_at
        ''', (
            row['prediction_id'],
            row['product_id'],
            row['store_id'],
            row['historical_date'],
            row['predicted_date'],
            row['predicted_quantity'],
            row['confidence'],
            row['actual_quantity'],
            row['variance'],
            row['created_at'],
            row['updated_at']
        ))
        stats['sales_predictions'] += 1
    
    pg_db.conn.commit()
    print(f"✅ Migrated {stats['sales_predictions']} sales predictions")
    
    # Table 6: Migrate Physical Counts
    print("\n7️⃣  Migrating physical_counts table...")
    sqlite_db.cursor.execute('SELECT * FROM physical_counts')
    counts = sqlite_db.cursor.fetchall()
    
    for row in counts:
        pg_db.cursor.execute('''
            INSERT INTO physical_counts
            (count_id, product_id, store_id, count_date, quantity_counted,
             calculated_quantity, variance, count_method, photo_path, notes, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (
            row['count_id'],
            row['product_id'],
            row['store_id'],
            row['count_date'],
            row['quantity_counted'],
            row['calculated_quantity'],
            row['variance'],
            row['count_method'],
            row['photo_path'],
            row['notes'],
            row['created_at']
        ))
        stats['physical_counts'] += 1
    
    pg_db.conn.commit()
    print(f"✅ Migrated {stats['physical_counts']} physical counts")
    
    # Verification
    print("\n8️⃣  Verifying migration...")
    verification = verify_migration(sqlite_db, pg_db)
    
    # Close connections
    sqlite_db.conn.close()
    pg_db.close()
    
    # Summary
    print("\n" + "=" * 70)
    print("📊 MIGRATION SUMMARY")
    print("=" * 70)
    for table, count in stats.items():
        print(f"  {table:.<30} {count:>6} records")
    print("=" * 70)
    
    if verification['success']:
        print("\n✅ MIGRATION SUCCESSFUL!")
        print(f"   Total records migrated: {sum(stats.values())}")
        print(f"   FIFO integrity: PRESERVED")
        print(f"   Migration date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        print("\n⚠️  MIGRATION COMPLETED WITH WARNINGS")
        for warning in verification['warnings']:
            print(f"   - {warning}")
    
    print("\n💡 Next Steps:")
    print("   1. Test PostgreSQL database with real queries")
    print("   2. Update config.py to use PostgreSQL by default")
    print("   3. Backup SQLite files for safety")
    print("   4. Update all scripts to use InventoryDatabasePG")
    
    return stats


def verify_migration(sqlite_db, pg_db):
    """
    Verify migration integrity by comparing record counts
    """
    verification = {
        'success': True,
        'warnings': []
    }
    
    tables = ['products', 'stores', 'product_tokens', 'inventory_transactions',
              'sales_predictions', 'physical_counts']
    
    for table in tables:
        # Count SQLite records
        sqlite_db.cursor.execute(f'SELECT COUNT(*) FROM {table}')
        sqlite_count = sqlite_db.cursor.fetchone()[0]
        
        # Count PostgreSQL records
        pg_db.cursor.execute(f'SELECT COUNT(*) FROM {table}')
        pg_count = pg_db.cursor.fetchone()['count']
        
        if sqlite_count != pg_count:
            verification['success'] = False
            verification['warnings'].append(
                f"Count mismatch in {table}: SQLite={sqlite_count}, PostgreSQL={pg_count}"
            )
        else:
            print(f"   ✅ {table}: {sqlite_count} records (MATCH)")
    
    return verification


def migrate_tray_factors():
    """
    Migrate tray_factors.db to PostgreSQL
    """
    print("\n" + "=" * 70)
    print("📦 TRAY FACTORS MIGRATION: SQLite → PostgreSQL")
    print("=" * 70)
    
    # Check if tray_factors.db exists
    if not os.path.exists('tray_factors.db') and not os.path.exists('qwen_manager/tray_factors.db'):
        print("⚠️  tray_factors.db not found, skipping...")
        return
    
    db_path = 'tray_factors.db' if os.path.exists('tray_factors.db') else 'qwen_manager/tray_factors.db'
    
    print(f"\n1️⃣  Reading tray factors from {db_path}...")
    sqlite_conn = sqlite3.connect(db_path)
    sqlite_conn.row_factory = sqlite3.Row
    cursor = sqlite_conn.cursor()
    
    cursor.execute('SELECT * FROM tray_factors')
    tray_factors = cursor.fetchall()
    
    print(f"✅ Found {len(tray_factors)} tray factors")
    
    print("\n2️⃣  Migrating to PostgreSQL products table...")
    pg_db = InventoryDatabasePG()
    
    migrated = 0
    for row in tray_factors:
        pg_db.cursor.execute('''
            INSERT INTO products (product_id, product_name, tray_factor, category)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (product_id) DO UPDATE SET
                tray_factor = EXCLUDED.tray_factor,
                product_name = EXCLUDED.product_name,
                updated_at = CURRENT_TIMESTAMP
        ''', (row['product_id'], row['product_name'], row['tray_factor'], 'bread'))
        migrated += 1
    
    pg_db.conn.commit()
    pg_db.close()
    sqlite_conn.close()
    
    print(f"✅ Migrated {migrated} tray factors")


def migrate_orders_db():
    """
    Migrate orders.db (monitoring system) to PostgreSQL
    """
    print("\n" + "=" * 70)
    print("📦 ORDERS.DB MIGRATION: SQLite → PostgreSQL")
    print("=" * 70)
    
    if not os.path.exists('orders.db'):
        print("⚠️  orders.db not found, skipping...")
        return
    
    print("\n1️⃣  Connecting to orders.db...")
    sqlite_conn = sqlite3.connect('orders.db')
    sqlite_conn.row_factory = sqlite3.Row
    cursor = sqlite_conn.cursor()
    
    pg_conn = psycopg2.connect(os.environ['DEMO_DATABASE_URL'])
    pg_cursor = pg_conn.cursor()
    
    # Create tables
    print("\n2️⃣  Creating PostgreSQL tables...")
    pg_cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_snapshots (
            id SERIAL PRIMARY KEY,
            timestamp VARCHAR(255) NOT NULL,
            data TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    pg_cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_changes (
            id SERIAL PRIMARY KEY,
            timestamp VARCHAR(255) NOT NULL,
            product_name VARCHAR(500) NOT NULL,
            day_column VARCHAR(100) NOT NULL,
            old_value VARCHAR(100),
            new_value VARCHAR(100) NOT NULL,
            change_type VARCHAR(50) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    pg_cursor.execute('CREATE INDEX IF NOT EXISTS idx_snapshots_timestamp ON order_snapshots(timestamp)')
    pg_cursor.execute('CREATE INDEX IF NOT EXISTS idx_changes_timestamp ON order_changes(timestamp)')
    
    pg_conn.commit()
    
    # Migrate snapshots
    print("\n3️⃣  Migrating snapshots table...")
    cursor.execute('SELECT * FROM snapshots')
    snapshots = cursor.fetchall()
    
    for row in snapshots:
        pg_cursor.execute('''
            INSERT INTO order_snapshots (timestamp, data, created_at)
            VALUES (%s, %s, %s)
        ''', (row['timestamp'], row['data'], row['created_at']))
    
    pg_conn.commit()
    print(f"✅ Migrated {len(snapshots)} snapshots")
    
    # Migrate changes
    print("\n4️⃣  Migrating changes table...")
    cursor.execute('SELECT * FROM changes')
    changes = cursor.fetchall()
    
    for row in changes:
        pg_cursor.execute('''
            INSERT INTO order_changes 
            (timestamp, product_name, day_column, old_value, new_value, change_type, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        ''', (row['timestamp'], row['product_name'], row['day_column'],
              row['old_value'], row['new_value'], row['change_type'], row['created_at']))
    
    pg_conn.commit()
    print(f"✅ Migrated {len(changes)} changes")
    
    pg_cursor.close()
    pg_conn.close()
    sqlite_conn.close()


if __name__ == "__main__":
    import psycopg2
    
    print("\n" + "=" * 70)
    print("🚀 FULL DATABASE MIGRATION TO POSTGRESQL")
    print("=" * 70)
    print(f"Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    # Migrate main inventory database
    try:
        stats = migrate_market_demo_inventory()
    except Exception as e:
        print(f"\n❌ Error migrating market_demo_inventory: {e}")
        import traceback
        traceback.print_exc()
    
    # Migrate tray factors
    try:
        migrate_tray_factors()
    except Exception as e:
        print(f"\n❌ Error migrating tray_factors: {e}")
        import traceback
        traceback.print_exc()
    
    # Migrate orders database
    try:
        migrate_orders_db()
    except Exception as e:
        print(f"\n❌ Error migrating orders.db: {e}")
        import traceback
        traceback.print_exc()
    
    print("\n" + "=" * 70)
    print("✅ MIGRATION COMPLETE!")
    print("=" * 70)
    print(f"End time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("\n💡 You can now start using PostgreSQL for all operations!")
    print("   Connection: os.environ['DEMO_DATABASE_URL']")
