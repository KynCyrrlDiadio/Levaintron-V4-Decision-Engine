#!/usr/bin/env python3
"""
Edit Token Expiry Dates - Manual override tool for individual tokens
Allows fine-tuning expiration dates for specific product categories
"""

from config import get_database
from datetime import datetime, timedelta
import sys


def print_header(title):
    """Print a formatted header"""
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def view_token(db, token_id):
    """Display token details"""
    
    db.cursor.execute('''
        SELECT 
            t.token_id,
            t.product_id,
            p.product_name,
            t.arrival_date,
            t.expiration_date,
            t.status,
            t.consumed_date,
            p.shelf_life
        FROM product_tokens t
        LEFT JOIN products p ON t.product_id = p.product_id
        WHERE t.token_id = %s
    ''', (token_id,))
    
    token = db.cursor.fetchone()
    
    if not token:
        print(f"\n❌ Token '{token_id}' not found")
        return None
    
    print(f"\nToken ID:        {token['token_id']}")
    print(f"Product ID:      {token['product_id']}")
    print(f"Product Name:    {token['product_name']}")
    print(f"Arrival Date:    {token['arrival_date']}")
    print(f"Expiration Date: {token['expiration_date']}")
    print(f"Status:          {token['status']}")
    print(f"Consumed Date:   {token['consumed_date'] or 'N/A'}")
    print(f"Default Shelf:   {token['shelf_life']} days")
    
    return token


def edit_single_token(db, token_id, new_expiry_date):
    """Edit expiration date for a single token"""
    
    # Check if token exists
    token = view_token(db, token_id)
    if not token:
        return False
    
    # Validate date format
    try:
        datetime.strptime(new_expiry_date, '%Y-%m-%d')
    except ValueError:
        print(f"\n❌ Invalid date format. Use YYYY-MM-DD")
        return False
    
    # Confirm change
    print(f"\n⚠️  Change expiration from {token['expiration_date']} to {new_expiry_date}?")
    confirm = input("Type 'yes' to confirm: ").strip().lower()
    
    if confirm != 'yes':
        print("❌ Cancelled")
        return False
    
    # Update token
    db.cursor.execute('''
        UPDATE product_tokens
        SET expiration_date = %s
        WHERE token_id = %s
    ''', (new_expiry_date, token_id))
    
    db.conn.commit()
    
    print(f"\n✅ Token expiration updated: {token['expiration_date']} → {new_expiry_date}")
    
    return True


def edit_tokens_by_product(db, product_id, new_expiry_date):
    """Edit expiration date for ALL tokens of a specific product"""
    
    # Get product info
    db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
    product = db.cursor.fetchone()
    
    if not product:
        print(f"\n❌ Product {product_id} not found")
        return False
    
    # Get token count
    db.cursor.execute('''
        SELECT COUNT(*) as count
        FROM product_tokens
        WHERE product_id = %s AND status = 'in_stock'
    ''', (product_id,))
    
    count = db.cursor.fetchone()['count']
    
    if count == 0:
        print(f"\n❌ No in_stock tokens found for product {product_id}")
        return False
    
    # Validate date
    try:
        datetime.strptime(new_expiry_date, '%Y-%m-%d')
    except ValueError:
        print(f"\n❌ Invalid date format. Use YYYY-MM-DD")
        return False
    
    # Confirm change
    print(f"\n⚠️  Update {count} in_stock tokens for '{product['product_name']}'")
    print(f"    New expiration date: {new_expiry_date}")
    confirm = input("\nType 'yes' to confirm: ").strip().lower()
    
    if confirm != 'yes':
        print("❌ Cancelled")
        return False
    
    # Update all in_stock tokens
    db.cursor.execute('''
        UPDATE product_tokens
        SET expiration_date = %s
        WHERE product_id = %s AND status = 'in_stock'
    ''', (new_expiry_date, product_id))
    
    db.conn.commit()
    
    print(f"\n✅ Updated {count} tokens for product {product_id}")
    
    return True


def edit_tokens_by_batch(db, arrival_date, product_id, new_expiry_date):
    """Edit expiration date for all tokens from a specific arrival batch"""
    
    # Get product info
    db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
    product = db.cursor.fetchone()
    
    if not product:
        print(f"\n❌ Product {product_id} not found")
        return False
    
    # Get token count
    db.cursor.execute('''
        SELECT COUNT(*) as count
        FROM product_tokens
        WHERE product_id = %s AND arrival_date = %s AND status = 'in_stock'
    ''', (product_id, arrival_date))
    
    count = db.cursor.fetchone()['count']
    
    if count == 0:
        print(f"\n❌ No in_stock tokens found for product {product_id} arriving on {arrival_date}")
        return False
    
    # Validate date
    try:
        datetime.strptime(new_expiry_date, '%Y-%m-%d')
    except ValueError:
        print(f"\n❌ Invalid date format. Use YYYY-MM-DD")
        return False
    
    # Confirm change
    print(f"\n⚠️  Update {count} tokens for '{product['product_name']}'")
    print(f"    Arrival date: {arrival_date}")
    print(f"    New expiration: {new_expiry_date}")
    confirm = input("\nType 'yes' to confirm: ").strip().lower()
    
    if confirm != 'yes':
        print("❌ Cancelled")
        return False
    
    # Update tokens
    db.cursor.execute('''
        UPDATE product_tokens
        SET expiration_date = %s
        WHERE product_id = %s AND arrival_date = %s AND status = 'in_stock'
    ''', (new_expiry_date, product_id, arrival_date))
    
    db.conn.commit()
    
    print(f"\n✅ Updated {count} tokens from {arrival_date} batch")
    
    return True


def calculate_expiry_helper(arrival_date, shelf_life_days):
    """Helper to calculate expiration date"""
    
    arrival = datetime.strptime(arrival_date, '%Y-%m-%d')
    expiry = arrival + timedelta(days=shelf_life_days)
    
    return expiry.strftime('%Y-%m-%d')


def show_menu():
    """Display menu"""
    print("\n" + "=" * 70)
    print("✏️  EDIT TOKEN EXPIRY DATES")
    print("=" * 70)
    print("\nWhat would you like to do?")
    print("\n  [1] Edit single token by token ID")
    print("  [2] Edit ALL tokens for a product (by product ID)")
    print("  [3] Edit tokens from specific batch (arrival date + product)")
    print("  [4] Calculate expiry date (helper)")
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
            token_id = input("Enter token ID: ").strip()
            if not token_id:
                print("❌ Token ID required")
                continue
            
            new_expiry = input("Enter new expiry date (YYYY-MM-DD): ").strip()
            if not new_expiry:
                print("❌ Expiry date required")
                continue
            
            edit_single_token(db, token_id, new_expiry)
        
        elif choice == '2':
            print("\n" + "=" * 70)
            product_id = input("Enter product ID: ").strip()
            if not product_id:
                print("❌ Product ID required")
                continue
            
            new_expiry = input("Enter new expiry date for ALL in_stock tokens (YYYY-MM-DD): ").strip()
            if not new_expiry:
                print("❌ Expiry date required")
                continue
            
            edit_tokens_by_product(db, product_id, new_expiry)
        
        elif choice == '3':
            print("\n" + "=" * 70)
            product_id = input("Enter product ID: ").strip()
            if not product_id:
                print("❌ Product ID required")
                continue
            
            arrival_date = input("Enter arrival date (YYYY-MM-DD): ").strip()
            if not arrival_date:
                print("❌ Arrival date required")
                continue
            
            new_expiry = input("Enter new expiry date (YYYY-MM-DD): ").strip()
            if not new_expiry:
                print("❌ Expiry date required")
                continue
            
            edit_tokens_by_batch(db, arrival_date, product_id, new_expiry)
        
        elif choice == '4':
            print("\n" + "=" * 70)
            print("EXPIRY DATE CALCULATOR")
            print("=" * 70)
            
            arrival = input("\nEnter arrival date (YYYY-MM-DD): ").strip()
            shelf_days = input("Enter shelf life in days: ").strip()
            
            if arrival and shelf_days.isdigit():
                expiry = calculate_expiry_helper(arrival, int(shelf_days))
                print(f"\n✅ Expiry Date: {expiry}")
                print(f"   ({arrival} + {shelf_days} days = {expiry})")
            else:
                print("❌ Invalid input")
        
        else:
            print("\n❌ Invalid choice")
        
        input("\nPress Enter to continue...")


if __name__ == '__main__':
    main()
