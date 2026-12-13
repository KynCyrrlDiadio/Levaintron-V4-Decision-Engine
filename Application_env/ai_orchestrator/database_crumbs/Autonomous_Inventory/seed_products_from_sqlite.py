#!/usr/bin/env python3
"""
Seed PostgreSQL Products from SQLite Database
Copies 156 products from market_demo_inventory.db (SQLite) to PostgreSQL
"""

import sqlite3
from config import get_database


def seed_products_from_sqlite():
    """Copy all products from SQLite market_demo_inventory.db to PostgreSQL"""
    
    print("="*70)
    print("📦 SEEDING POSTGRESQL FROM SQLITE DATABASE")
    print("="*70)
    
    # Connect to SQLite database
    sqlite_path = 'market_demo_inventory.db'
    print(f"\n📂 Reading from: {sqlite_path}")
    
    try:
        sqlite_conn = sqlite3.connect(sqlite_path)
        sqlite_cursor = sqlite_conn.cursor()
        
        # Get all products from SQLite
        sqlite_cursor.execute('''
            SELECT product_id, product_name, category, shelf_life_days, 
                   tray_factor, reorder_point, reorder_quantity
            FROM products
            ORDER BY product_name
        ''')
        
        products = sqlite_cursor.fetchall()
        total_products = len(products)
        
        print(f"✅ Found {total_products} products in SQLite database")
        print("="*70)
        
    except Exception as e:
        print(f"❌ Error reading SQLite: {e}")
        return False
    
    # Connect to PostgreSQL
    try:
        pg_db = get_database()
        print("✅ Connected to PostgreSQL")
    except Exception as e:
        print(f"❌ Error connecting to PostgreSQL: {e}")
        sqlite_conn.close()
        return False
    
    # Seed each product
    print("\n📥 Seeding products into PostgreSQL...")
    added = 0
    updated = 0
    errors = 0
    
    for row in products:
        product_id, product_name, category, shelf_life_days, tray_factor, reorder_point, reorder_quantity = row
        
        try:
            # Check if product exists
            pg_db.cursor.execute(
                'SELECT product_id FROM products WHERE product_id = %s',
                (product_id,)
            )
            existing = pg_db.cursor.fetchone()
            
            if existing:
                # Update existing product
                pg_db.cursor.execute('''
                    UPDATE products
                    SET product_name = %s,
                        category = %s,
                        shelf_life_days = %s,
                        tray_factor = %s,
                        reorder_point = %s,
                        reorder_quantity = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE product_id = %s
                ''', (product_name, category or 'bread', shelf_life_days or 12, 
                      tray_factor or 1, reorder_point, reorder_quantity, product_id))
                updated += 1
                status = "✏️  UPDATED"
            else:
                # Insert new product
                success = pg_db.add_product(
                    product_id=product_id,
                    product_name=product_name,
                    shelf_life_days=shelf_life_days or 12,
                    tray_factor=tray_factor or 1,
                    reorder_point=reorder_point,
                    reorder_quantity=reorder_quantity,
                    category=category or 'bread'
                )
                if success:
                    added += 1
                    status = "✨ ADDED"
                else:
                    errors += 1
                    status = "❌ ERROR"
            
            # Show progress for first 5, then every 20th
            if added + updated <= 5 or (added + updated) % 20 == 0:
                print(f"{status} {product_id:8s} {product_name[:40]:40s} (tray={tray_factor or 1:2d})")
            
        except Exception as e:
            print(f"❌ ERROR {product_id}: {e}")
            errors += 1
    
    # Commit transaction
    try:
        pg_db.conn.commit()
        print("="*70)
        print(f"✅ SEEDING COMPLETE!")
        print(f"="*70)
        print(f"   • Added: {added} new products")
        print(f"   • Updated: {updated} existing products")
        print(f"   • Errors: {errors}")
        print(f"   • Total: {added + updated}/{total_products} successful")
        print("="*70)
        print("\n🎯 Products now available for autonomous agent:")
        print("   • query_product()")
        print("   • search_products()")
        print("   • calculate_order()")
        print("   • scrape_committed_orders()")
        print("="*70)
        
    except Exception as e:
        print(f"❌ Error committing: {e}")
        pg_db.conn.rollback()
        return False
    
    finally:
        sqlite_conn.close()
        pg_db.close()
    
    return errors == 0


if __name__ == '__main__':
    import sys
    success = seed_products_from_sqlite()
    sys.exit(0 if success else 1)
