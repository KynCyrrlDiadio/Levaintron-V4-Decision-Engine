#!/usr/bin/env python3
"""
Fix shelf life in products table
Updates all products from 10 days to 12 days (1.7 weeks)
"""

from config import get_database

def fix_shelf_life():
    """Update all products to use 12-day shelf life"""
    
    db = get_database()
    
    # Check current values
    db.cursor.execute('SELECT DISTINCT shelf_life_days, COUNT(*) as count FROM products GROUP BY shelf_life_days')
    
    print("\n" + "=" * 70)
    print("CURRENT SHELF LIFE VALUES")
    print("=" * 70)
    for row in db.cursor.fetchall():
        print(f"Shelf life: {row['shelf_life_days']} days → {row['count']} products")
    
    # Update to 12 days
    print("\n" + "=" * 70)
    print("UPDATING SHELF LIFE TO 12 DAYS")
    print("=" * 70)
    
    db.cursor.execute('''
        UPDATE products 
        SET shelf_life_days = 12
        WHERE shelf_life_days != 12
    ''')
    
    updated = db.cursor.rowcount
    db.conn.commit()
    
    print(f"✅ Updated {updated} products to 12-day shelf life")
    
    # Verify
    db.cursor.execute('SELECT DISTINCT shelf_life_days, COUNT(*) as count FROM products GROUP BY shelf_life_days')
    
    print("\n" + "=" * 70)
    print("NEW SHELF LIFE VALUES")
    print("=" * 70)
    for row in db.cursor.fetchall():
        print(f"Shelf life: {row['shelf_life_days']} days → {row['count']} products")
    
    print("\n" + "=" * 70)
    print("✅ SHELF LIFE FIXED!")
    print("=" * 70)
    print("\nNext steps:")
    print("1. Run: python3 clear_tokens.py")
    print("2. Run: python3 generate_tokens.py (6 days, no returns)")
    print("3. Import invoices #1, #2, #3")
    print("4. Verify: python3 view_inventory.py")
    print("=" * 70 + "\n")
    
    db.close()


if __name__ == '__main__':
    fix_shelf_life()
