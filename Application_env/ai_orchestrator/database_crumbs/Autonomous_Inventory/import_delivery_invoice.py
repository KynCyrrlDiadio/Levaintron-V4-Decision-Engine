#!/usr/bin/env python3
"""
Import Invoice - Delivery or Returns
Processes delivery invoices (adds tokens) and returns invoices (removes FIFO tokens)
"""

from config import get_database, STORE_ID
from timezone_utils import now_mst_str
import csv
import sys


def import_delivery_invoice(db, invoice_data, invoice_number=None, delivery_date=None):
    """
    Import a delivery invoice

    Args:
        db: InventoryDatabase instance
        invoice_data: List of (product_id, quantity) tuples
        invoice_number: Invoice reference
        delivery_date: Date of delivery (YYYY-MM-DD)
    """

    print("\n" + "=" * 70)
    print("📦 DELIVERY INVOICE IMPORT")
    print("=" * 70)
    print(f"Invoice Number: {invoice_number or 'N/A'}")
    print(f"Delivery Date: {delivery_date}")
    print(f"Products: {len(invoice_data)}")
    print("=" * 70)

    total_units = 0
    total_tokens = 0
    successful_products = 0
    failed_products = []

    for product_id, quantity in invoice_data:
        # Get product name for display
        db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
        row = db.cursor.fetchone()
        product_name = row['product_name'] if row else 'Unknown'

        print(f"\n📦 {product_name} ({product_id})")
        print(f"   Quantity: {quantity} units")

        # Record delivery
        txn_id, token_ids = db.record_delivery(
            product_id=product_id,
            store_id=STORE_ID,
            quantity=quantity,
            delivery_date=delivery_date,
            invoice_number=invoice_number
        )

        if txn_id:
            print(f"   ✅ Created {len(token_ids)} tokens")
            print(f"   Transaction ID: {txn_id}")
            total_units += quantity
            total_tokens += len(token_ids)
            successful_products += 1
        else:
            print(f"   ❌ Failed to create tokens")
            failed_products.append((product_id, product_name))

    # Summary
    print("\n" + "=" * 70)
    print("✅ DELIVERY IMPORT COMPLETE!")
    print("=" * 70)
    print(f"Products processed: {successful_products}/{len(invoice_data)}")
    print(f"Total units delivered: {total_units}")
    print(f"Total tokens created: {total_tokens}")

    if failed_products:
        print(f"\n⚠️  Failed products: {len(failed_products)}")
        for pid, pname in failed_products:
            print(f"   - {pname} ({pid})")

    print("=" * 70)


def import_returns_invoice(db, invoice_data, invoice_number=None, return_date=None, reason='expired'):
    """
    Import a returns invoice (removes oldest tokens - FIFO)

    Args:
        db: InventoryDatabase instance
        invoice_data: List of (product_id, quantity) tuples
        invoice_number: Invoice reference
        return_date: Date of return (YYYY-MM-DD)
        reason: 'expired', 'damaged', 'other'
    """

    print("\n" + "=" * 70)
    print("🔙 RETURNS INVOICE IMPORT")
    print("=" * 70)
    print(f"Invoice Number: {invoice_number or 'N/A'}")
    print(f"Return Date: {return_date}")
    print(f"Reason: {reason}")
    print(f"Products: {len(invoice_data)}")
    print("=" * 70)

    total_units = 0
    successful_products = 0
    failed_products = []

    for product_id, quantity in invoice_data:
        # Get product name for display
        db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
        row = db.cursor.fetchone()
        product_name = row['product_name'] if row else 'Unknown'

        # Check current stock before return
        db.cursor.execute('''
            SELECT COUNT(*) as count FROM product_tokens
            WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
        ''', (product_id, STORE_ID))
        current_stock = db.cursor.fetchone()['count']

        print(f"\n🔙 {product_name} ({product_id})")
        print(f"   Return Quantity: {quantity} units")
        print(f"   Current Stock: {current_stock} units")

        if quantity > current_stock:
            print(f"   ⚠️  WARNING: Returning more than in stock! (capping at {current_stock})")
            quantity = current_stock

        # Record returns (FIFO removal)
        txn_id = db.record_returns(
            product_id=product_id,
            store_id=STORE_ID,
            quantity=quantity,
            return_date=return_date,
            invoice_number=invoice_number,
            reason=reason
        )

        if txn_id:
            print(f"   ✅ Removed {quantity} oldest tokens")
            print(f"   Transaction ID: {txn_id}")
            print(f"   New Stock: {current_stock - quantity} units")
            total_units += quantity
            successful_products += 1
        else:
            print(f"   ❌ Failed to process return")
            failed_products.append((product_id, product_name))

    # Summary
    print("\n" + "=" * 70)
    print("✅ RETURNS IMPORT COMPLETE!")
    print("=" * 70)
    print(f"Products processed: {successful_products}/{len(invoice_data)}")
    print(f"Total units returned: {total_units}")

    if failed_products:
        print(f"\n⚠️  Failed products: {len(failed_products)}")
        for pid, pname in failed_products:
            print(f"   - {pname} ({pid})")

    print("=" * 70)


def import_from_csv(csv_path, invoice_type, invoice_number=None, date=None, reason='expired'):
    """
    Import invoice from CSV file

    CSV Format:
        product_id,quantity
        510020,10
        510101,5
    """

    invoice_data = []

    try:
        with open(csv_path, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                product_id = row['product_id'].strip()
                quantity = int(row['quantity'])
                invoice_data.append((product_id, quantity))

        print(f"\n✅ Loaded {len(invoice_data)} products from CSV")

    except Exception as e:
        print(f"❌ Error reading CSV: {e}")
        return

    # Process invoice
    db = get_database()

    if invoice_type == 'delivery':
        import_delivery_invoice(db, invoice_data, invoice_number, date)
    elif invoice_type == 'returns':
        import_returns_invoice(db, invoice_data, invoice_number, date, reason)
    else:
        print(f"❌ Unknown invoice type: {invoice_type}")

    db.close()


def manual_entry_mode():
    """Interactive manual entry mode"""

    print("\n" + "=" * 70)
    print("📝 MANUAL INVOICE ENTRY")
    print("=" * 70)

    # Get invoice type
    print("\nInvoice Type:")
    print("1. Delivery (adds products)")
    print("2. Returns (removes products - FIFO)")

    invoice_type_choice = input("\nSelect type (1 or 2): ").strip()

    if invoice_type_choice == '1':
        invoice_type = 'delivery'
        print("\n📦 DELIVERY INVOICE")
    elif invoice_type_choice == '2':
        invoice_type = 'returns'
        print("\n🔙 RETURNS INVOICE")
    else:
        print("❌ Invalid choice")
        return

    # Get invoice details
    invoice_number = input("Invoice Number (optional): ").strip() or None
    date = input("Date (YYYY-MM-DD): ").strip()

    reason = 'expired'
    if invoice_type == 'returns':
        print("\nReturn Reason:")
        print("1. Expired")
        print("2. Damaged")
        print("3. Other")
        reason_choice = input("Select reason (1-3, default: 1): ").strip() or '1'
        reason = {'1': 'expired', '2': 'damaged', '3': 'other'}.get(reason_choice, 'expired')

    # Get products
    print("\n" + "=" * 70)
    print("PRODUCTS")
    print("=" * 70)
    print("Enter products one at a time (press Enter on blank product_id to finish)")

    invoice_data = []

    while True:
        print(f"\n--- Product #{len(invoice_data) + 1} ---")
        product_id = input("Product ID (or Enter to finish): ").strip()

        if not product_id:
            break

        quantity_str = input("Quantity: ").strip()
        try:
            quantity = int(quantity_str)
            if quantity <= 0:
                print("❌ Quantity must be positive")
                continue

            invoice_data.append((product_id, quantity))
            print(f"✅ Added: {product_id} - {quantity} units")
        except ValueError:
            print("❌ Invalid quantity")

    if not invoice_data:
        print("\n❌ No products entered")
        return

    # Confirm
    print("\n" + "=" * 70)
    print("CONFIRM IMPORT")
    print("=" * 70)
    print(f"Type: {'DELIVERY' if invoice_type == 'delivery' else 'RETURNS'}")
    print(f"Invoice #: {invoice_number or 'N/A'}")
    print(f"Date: {date}")
    if invoice_type == 'returns':
        print(f"Reason: {reason}")
    print(f"Products: {len(invoice_data)}")
    print(f"Total Units: {sum(q for _, q in invoice_data)}")

    confirm = input("\nProceed with import? (y/n): ").strip().lower()

    if confirm != 'y':
        print("❌ Import cancelled")
        return

    # Process invoice
    db = get_database()

    if invoice_type == 'delivery':
        import_delivery_invoice(db, invoice_data, invoice_number, date)
    elif invoice_type == 'returns':
        import_returns_invoice(db, invoice_data, invoice_number, date, reason)

    db.close()


def main():
    """Main entry point"""

    if len(sys.argv) > 1:
        # CSV mode
        csv_path = sys.argv[1]
        invoice_type = sys.argv[2] if len(sys.argv) > 2 else 'delivery'
        invoice_number = sys.argv[3] if len(sys.argv) > 3 else None
        date = sys.argv[4] if len(sys.argv) > 4 else None
        reason = sys.argv[5] if len(sys.argv) > 5 else 'expired'

        import_from_csv(csv_path, invoice_type, invoice_number, date, reason)
    else:
        # Manual entry mode
        manual_entry_mode()


if __name__ == "__main__":
    main()
