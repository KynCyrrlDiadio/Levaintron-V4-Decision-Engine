#!/usr/bin/env python3
"""
Import Returns Invoice
Process expired/returned products that reduce inventory
"""

from config import get_database
from datetime import datetime


def import_returns_invoice():
    """Import returns/expired products from invoice"""

    print("=" * 70)
    print("📋 RETURNS INVOICE IMPORT")
    print("=" * 70)

    db = get_database()
    store_id = '70012004'  # Market Demo

    print("\nReturns invoices track expired/damaged products removed from inventory.")
    print("These will be subtracted from your physical count during token generation.")

    # Get return date
    print("\n📅 Return/Expiry Date")
    return_date = input("Enter date (YYYY-MM-DD) [default: 2025-10-31]: ").strip()
    if not return_date:
        return_date = '2025-10-31'

    print(f"\n✅ Processing returns for: {return_date}")

    # Get available products
    db.cursor.execute('SELECT product_id, product_name FROM products ORDER BY product_name')
    products = {row['product_id']: row['product_name'] for row in db.cursor.fetchall()}

    print("\n" + "=" * 70)
    print("ENTER RETURNED/EXPIRED PRODUCTS")
    print("=" * 70)
    print("Format: Product_ID Quantity")
    print("Example: 500103 5")
    print("Type 'done' when finished")
    print("=" * 70)

    returns = []

    while True:
        entry = input("\nProduct ID & Quantity (or 'done'): ").strip()

        if entry.lower() == 'done':
            break

        try:
            parts = entry.split()
            if len(parts) != 2:
                print("❌ Invalid format. Use: Product_ID Quantity")
                continue

            product_id = parts[0]
            quantity = int(parts[1])

            if product_id not in products:
                print(f"❌ Product {product_id} not found")
                continue

            if quantity <= 0:
                print("❌ Quantity must be positive")
                continue

            returns.append({
                'product_id': product_id,
                'product_name': products[product_id],
                'quantity': quantity
            })

            print(f"✅ Added: {products[product_id]} - {quantity} units expired")

        except ValueError:
            print("❌ Invalid quantity. Must be a number.")

    if not returns:
        print("\n❌ No returns entered")
        db.close()
        return

    # Confirm
    print("\n" + "=" * 70)
    print("RETURNS SUMMARY")
    print("=" * 70)
    print(f"Date: {return_date}")
    print(f"Store: MARKET DEMO ({store_id})")
    print(f"Total products: {len(returns)}")

    total_units = sum(r['quantity'] for r in returns)
    print(f"Total units expired: {total_units}")

    print("\nProducts:")
    for ret in returns:
        print(f"  - {ret['product_name']}: {ret['quantity']} units")

    confirm = input("\nImport these returns? (y/n): ").strip().lower()

    if confirm != 'y':
        print("❌ Import cancelled")
        db.close()
        return

    # Import returns as transactions
    print("\n" + "=" * 70)
    print("IMPORTING RETURNS...")
    print("=" * 70)

    for ret in returns:
        # Record as negative transaction (return)
        transaction_id = db._add_transaction(
            product_id=ret['product_id'],
            store_id=store_id,
            transaction_type='return',
            quantity=-ret['quantity'],  # Negative for returns
            transaction_date=return_date,
            source='returns_invoice',
            source_reference=f"returns_{return_date}",
            notes=f"Expired/returned products - {ret['quantity']} units"
        )

        print(f"✅ Imported: {ret['product_name']} - {ret['quantity']} units")

    db.conn.commit()

    print("\n" + "=" * 70)
    print("✅ RETURNS IMPORT COMPLETE!")
    print("=" * 70)
    print(f"Imported {len(returns)} products, {total_units} total units")
    print(f"\n💡 Next step: Run python3 generate_tokens.py")
    print("   The token generator will automatically subtract these returns")
    print("   from your Oct 30 physical count.")
    print("=" * 70)

    db.close()


if __name__ == "__main__":
    import_returns_invoice()
