#!/usr/bin/env python3
"""
Update Product Shelf Life - Set category-specific expiration periods
Different products have different shelf lives (bread: 12 days, chips: 60-120 days)
"""

from config import get_database
import sys


def print_header(title):
    """Print a formatted header"""
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def update_single_product(db, product_id, shelf_life_days):
    """Update shelf life for a single product"""
    
    # Get product info
    db.cursor.execute('''
        SELECT product_id, product_name, shelf_life
        FROM products
        WHERE product_id = %s
    ''', (product_id,))
    
    product = db.cursor.fetchone()
    
    if not product:
        print(f"\n❌ Product {product_id} not found")
        return False
    
    print(f"\nProduct: {product['product_name']}")
    print(f"Current shelf life: {product['shelf_life']} days")
    print(f"New shelf life: {shelf_life_days} days")
    
    confirm = input("\nUpdate shelf life? (yes/no): ").strip().lower()
    
    if confirm != 'yes':
        print("❌ Cancelled")
        return False
    
    # Update product
    db.cursor.execute('''
        UPDATE products
        SET shelf_life = %s
        WHERE product_id = %s
    ''', (shelf_life_days, product_id))
    
    db.conn.commit()
    
    print(f"\n✅ Updated shelf life: {product['shelf_life']} → {shelf_life_days} days")
    
    return True


def update_products_by_keyword(db, keyword, shelf_life_days):
    """Update shelf life for all products matching a keyword"""
    
    # Find matching products
    db.cursor.execute('''
        SELECT product_id, product_name, shelf_life
        FROM products
        WHERE LOWER(product_name) LIKE ?
    ''', (f'%{keyword.lower()}%',))
    
    products = db.cursor.fetchall()
    
    if not products:
        print(f"\n❌ No products found matching '{keyword}'")
        return False
    
    print(f"\n📋 Found {len(products)} products matching '{keyword}':")
    print("\nProduct ID   Current Shelf  Product Name")
    print("-" * 70)
    
    for p in products:
        product_name = (p['product_name'][:45] + '...') if len(p['product_name']) > 48 else p['product_name']
        print(f"{p['product_id']:<12} {p['shelf_life']:>13} days  {product_name}")
    
    print(f"\n⚠️  Update all {len(products)} products to {shelf_life_days} days shelf life?")
    confirm = input("Type 'yes' to confirm: ").strip().lower()
    
    if confirm != 'yes':
        print("❌ Cancelled")
        return False
    
    # Update all matching products
    db.cursor.execute('''
        UPDATE products
        SET shelf_life = %s
        WHERE LOWER(product_name) LIKE ?
    ''', (shelf_life_days, f'%{keyword.lower()}%'))
    
    db.conn.commit()
    
    print(f"\n✅ Updated {len(products)} products to {shelf_life_days} days shelf life")
    
    return True


def view_products_by_shelf_life(db):
    """View products grouped by shelf life"""
    
    db.cursor.execute('''
        SELECT shelf_life, COUNT(*) as count
        FROM products
        GROUP BY shelf_life
        ORDER BY shelf_life
    ''')
    
    groups = db.cursor.fetchall()
    
    print_header("PRODUCTS BY SHELF LIFE")
    
    print("\nShelf Life (days)  Product Count")
    print("-" * 40)
    
    for group in groups:
        print(f"{group['shelf_life']:>17}  {group['count']:>13}")
    
    print("\n" + "=" * 70)
    
    # Show details for each group
    for group in groups:
        print(f"\n📦 Products with {group['shelf_life']} days shelf life:")
        
        db.cursor.execute('''
            SELECT product_id, product_name
            FROM products
            WHERE shelf_life = %s
            ORDER BY product_name
            LIMIT 10
        ''', (group['shelf_life'],))
        
        products = db.cursor.fetchall()
        
        for p in products:
            product_name = (p['product_name'][:50] + '...') if len(p['product_name']) > 53 else p['product_name']
            print(f"  {p['product_id']:<12} {product_name}")
        
        if group['count'] > 10:
            print(f"  ... and {group['count'] - 10} more")


def search_products(db, keyword):
    """Search products by name"""
    
    db.cursor.execute('''
        SELECT product_id, product_name, shelf_life
        FROM products
        WHERE LOWER(product_name) LIKE ?
        ORDER BY product_name
    ''', (f'%{keyword.lower()}%',))
    
    products = db.cursor.fetchall()
    
    if not products:
        print(f"\n❌ No products found matching '{keyword}'")
        return
    
    print(f"\n📋 Found {len(products)} products matching '{keyword}':")
    print("\nProduct ID   Shelf Life  Product Name")
    print("-" * 70)
    
    for p in products:
        product_name = (p['product_name'][:50] + '...') if len(p['product_name']) > 53 else p['product_name']
        print(f"{p['product_id']:<12} {p['shelf_life']:>10} days  {product_name}")


def show_common_categories():
    """Show common product categories and suggested shelf lives"""
    
    print_header("COMMON SHELF LIFE CATEGORIES")
    
    print("\n🍞 BREAD & BAKERY: 12 days (1.7 weeks)")
    print("   Keywords: bread, bun, bagel, muffin, roll")
    
    print("\n🥖 TORTILLAS & WRAPS: 30 days (1 month)")
    print("   Keywords: tortilla, wrap, pita")
    
    print("\n🍪 COOKIES & PASTRIES: 60 days (2 months)")
    print("   Keywords: cookie, brownie, pastry")
    
    print("\n🥔 CHIPS & SNACKS: 90-120 days (3-4 months)")
    print("   Keywords: chips, crisps, snack")
    
    print("\n📦 SHELF-STABLE: 180+ days (6+ months)")
    print("   Keywords: crackers, pretzels")
    
    print("\nNote: These are suggested values. Check actual product packaging.")


def show_menu():
    """Display menu"""
    print("\n" + "=" * 70)
    print("📅 UPDATE PRODUCT SHELF LIFE")
    print("=" * 70)
    print("\nWhat would you like to do?")
    print("\n  [1] Update single product by ID")
    print("  [2] Update products by keyword (bulk)")
    print("  [3] View products grouped by shelf life")
    print("  [4] Search products by name")
    print("  [5] Show common shelf life categories")
    print("  [q] Quit")
    print("=" * 70)


def main():
    """Main interactive loop"""
    
    db = get_database()
    
    while True:
        show_menu()
        choice = input("\nEnter your choice: ").strip().lower()
        
        if choice == 'q':
            print("\n👋 Exiting\n")
            db.close()
            break
        
        elif choice == '1':
            print("\n" + "=" * 70)
            product_id = input("Enter product ID: ").strip()
            if not product_id:
                print("❌ Product ID required")
                continue
            
            shelf_life = input("Enter new shelf life (days): ").strip()
            if not shelf_life.isdigit():
                print("❌ Invalid number")
                continue
            
            update_single_product(db, product_id, int(shelf_life))
        
        elif choice == '2':
            print("\n" + "=" * 70)
            keyword = input("Enter keyword (e.g., 'bread', 'chips'): ").strip()
            if not keyword:
                print("❌ Keyword required")
                continue
            
            shelf_life = input("Enter new shelf life (days): ").strip()
            if not shelf_life.isdigit():
                print("❌ Invalid number")
                continue
            
            update_products_by_keyword(db, keyword, int(shelf_life))
        
        elif choice == '3':
            view_products_by_shelf_life(db)
        
        elif choice == '4':
            print("\n" + "=" * 70)
            keyword = input("Enter search keyword: ").strip()
            if keyword:
                search_products(db, keyword)
        
        elif choice == '5':
            show_common_categories()
        
        else:
            print("\n❌ Invalid choice")
        
        input("\nPress Enter to continue...")


if __name__ == '__main__':
    main()
