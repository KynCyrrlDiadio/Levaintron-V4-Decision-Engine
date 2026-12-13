#!/usr/bin/env python3
"""
Automated Invoice Parser
Extracts product data from Bread Store Demo PDF invoices
Supports both Sales and Returns/Stale invoices
"""

import pdfplumber
import re
from datetime import datetime
from config import get_database
import uuid
import os
from pathlib import Path


def parse_bread_store_demo_invoice(pdf_path):
    """
    Parse Bread Store Demo invoice PDF (supports multi-page)

    Returns:
        dict with: invoice_number, date, type (sales/returns), products[]
    """

    with pdfplumber.open(pdf_path) as pdf:
        # Extract text from ALL pages
        full_text = ""
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"

        print(f"📄 Parsed {len(pdf.pages)} page(s)")

    # Parse invoice metadata (from first occurrence)
    invoice_match = re.search(r'INVOICE #:\s+(\d+)', full_text)
    date_match = re.search(r'Date and Time of Visit:\s+(\d{2}/\d{2}/\d{4})', full_text)

    invoice_number = invoice_match.group(1) if invoice_match else 'Unknown'
    date_str = date_match.group(1) if date_match else None

    # Convert date format: 10/31/2025 -> 2025-10-31
    if date_str:
        date_obj = datetime.strptime(date_str, '%m/%d/%Y')
        invoice_date = date_obj.strftime('%Y-%m-%d')
    else:
        invoice_date = datetime.now().strftime('%Y-%m-%d')

    # Detect invoice type (Sales or Stale/Returns)
    invoice_type = 'returns' if 'Stale' in full_text else 'sales'

    # Parse products from ALL pages
    products = []

    # Pattern: Product_ID  Qty Description...
    # Example: 500103      25 MOCK UP BREAD 100PCT WW 675G
    product_pattern = r'(\d{6})\s+(\d+)\s+([A-Z].*?)(?=\d{12}|\s+\$)'

    matches = re.findall(product_pattern, full_text)

    for match in matches:
        product_id = match[0]
        quantity = int(match[1])
        description = match[2].strip()

        products.append({
            'product_id': product_id,
            'quantity': quantity,
            'description': description
        })

    return {
        'invoice_number': invoice_number,
        'date': invoice_date,
        'type': invoice_type,
        'products': products,
        'total_units': sum(p['quantity'] for p in products)
    }


def display_invoice_summary(invoice_data):
    """Display parsed invoice for user verification"""

    print("\n" + "=" * 70)
    print("📄 INVOICE PARSED SUCCESSFULLY")
    print("=" * 70)
    print(f"Invoice Number: {invoice_data['invoice_number']}")
    print(f"Date: {invoice_data['date']}")
    print(f"Type: {invoice_data['type'].upper()}")
    print(f"Total Products: {len(invoice_data['products'])}")
    print(f"Total Units: {invoice_data['total_units']}")

    print("\n" + "=" * 70)
    print("PRODUCTS EXTRACTED:")
    print("=" * 70)
    print(f"{'Product ID':<12} {'Qty':<6} {'Description':<50}")
    print("-" * 70)

    for prod in invoice_data['products']:
        desc = prod['description'][:47] + '...' if len(prod['description']) > 50 else prod['description']
        print(f"{prod['product_id']:<12} {prod['quantity']:<6} {desc:<50}")

    print("=" * 70)


def check_invoice_duplicate(invoice_number, db_path='market_demo_inventory.db'):
    """
    Check if invoice has already been imported

    Returns:
        True if duplicate found, False if new
    """

    db = get_database()

    try:
        db.cursor.execute('''
            SELECT COUNT(*) as count FROM inventory_transactions
            WHERE source_reference = %s
        ''', (invoice_number,))

        result = db.cursor.fetchone()
        db.close()

        return result['count'] > 0
    except:
        # Table doesn't exist in older schemas
        # Can't check for duplicates, assume it's new
        db.close()
        return False


def import_sales_invoice(invoice_data, db_path='market_demo_inventory.db'):
    """Import sales invoice as delivery"""

    db = get_database()
    store_id = '70012004'  # Market Demo

    delivery_date = invoice_data['date']
    invoice_ref = invoice_data['invoice_number']

    # Check for duplicate
    if check_invoice_duplicate(invoice_ref, db_path):
        print("\n" + "=" * 70)
        print("⚠️  DUPLICATE INVOICE DETECTED!")
        print("=" * 70)
        print(f"Invoice #{invoice_ref} has already been imported.")
        print("\nThis invoice exists in your database.")

        confirm = input("\nImport anyway? (y/n): ").strip().lower()

        if confirm != 'y':
            print("❌ Import cancelled - duplicate prevented")
            db.close()
            return

        print("\n⚠️  Proceeding with duplicate import...")

    print("\n" + "=" * 70)
    print("IMPORTING SALES INVOICE (DELIVERY)...")
    print("=" * 70)

    batch_id = f"delivery_{invoice_ref}_{uuid.uuid4().hex[:6]}"
    total_tokens = 0
    products_imported = 0

    for prod in invoice_data['products']:
        product_id = prod['product_id']
        quantity = prod['quantity']

        # Check if product exists in database
        db.cursor.execute('SELECT product_name, shelf_life_days FROM products WHERE product_id = %s',
                          (product_id,))
        prod_row = db.cursor.fetchone()

        if not prod_row:
            print(f"⚠️  Product {product_id} not in database - skipping")
            continue

        shelf_life = prod_row['shelf_life_days'] or 12

        # Record transaction
        db._add_transaction(
            product_id=product_id,
            store_id=store_id,
            transaction_type='delivery',
            quantity=quantity,
            transaction_date=delivery_date,
            source='delivery_invoice',
            source_reference=invoice_ref,
            notes=f"Delivery: {quantity} units - {prod['description']}"
        )

        # Generate tokens
        for i in range(quantity):
            token_id = db.create_product_token(
                product_id=product_id,
                store_id=store_id,
                arrival_date=delivery_date,
                shelf_life_days=shelf_life,
                batch_id=batch_id
            )
            total_tokens += 1

        products_imported += 1
        print(f"✅ {prod_row['product_name']}: {quantity} units, {quantity} tokens")

    db.conn.commit()
    db.close()

    print("\n" + "=" * 70)
    print("✅ SALES INVOICE IMPORTED!")
    print("=" * 70)
    print(f"Products imported: {products_imported}/{len(invoice_data['products'])}")
    print(f"Total tokens generated: {total_tokens}")
    print("=" * 70)


def import_returns_invoice(invoice_data, db_path='market_demo_inventory.db'):
    """Import returns/stale invoice"""

    db = get_database()
    store_id = '70012004'  # Market Demo

    return_date = invoice_data['date']
    invoice_ref = invoice_data['invoice_number']

    # Check for duplicate
    if check_invoice_duplicate(invoice_ref, db_path):
        print("\n" + "=" * 70)
        print("⚠️  DUPLICATE INVOICE DETECTED!")
        print("=" * 70)
        print(f"Invoice #{invoice_ref} has already been imported.")
        print("\nThis invoice exists in your database.")

        confirm = input("\nImport anyway? (y/n): ").strip().lower()

        if confirm != 'y':
            print("❌ Import cancelled - duplicate prevented")
            db.close()
            return

        print("\n⚠️  Proceeding with duplicate import...")

    print("\n" + "=" * 70)
    print("IMPORTING RETURNS INVOICE (FIFO REMOVAL)...")
    print("=" * 70)

    products_processed = 0
    total_units_returned = 0

    for prod in invoice_data['products']:
        product_id = prod['product_id']
        quantity = prod['quantity']

        # Check if product exists
        db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s',
                          (product_id,))
        prod_row = db.cursor.fetchone()

        if not prod_row:
            print(f"⚠️  Product {product_id} not in database - skipping")
            continue

        # Find oldest tokens (FIFO)
        db.cursor.execute('''
            SELECT token_id FROM product_tokens
            WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
            ORDER BY expiration_date ASC, arrival_date ASC
            LIMIT ?
        ''', (product_id, store_id, quantity))

        tokens = db.cursor.fetchall()

        if len(tokens) < quantity:
            print(f"⚠️  {prod_row['product_name']}: Only {len(tokens)} tokens available, need {quantity}")

        # Mark tokens as returned
        for token in tokens:
            db.cursor.execute('''
                UPDATE product_tokens
                SET status = 'returned', 
                    status_date = %s,
                    consumed_date = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE token_id = %s
            ''', (return_date, return_date, token['token_id']))

        # Record transaction
        db._add_transaction(
            product_id=product_id,
            store_id=store_id,
            transaction_type='return',
            quantity=-quantity,  # Negative for returns
            transaction_date=return_date,
            source='returns_invoice',
            source_reference=invoice_ref,
            notes=f"Stale/Expired: {quantity} units - {prod['description']}"
        )

        products_processed += 1
        total_units_returned += len(tokens)
        print(f"✅ {prod_row['product_name']}: {len(tokens)} tokens marked as returned")

    db.conn.commit()
    db.close()

    print("\n" + "=" * 70)
    print("✅ RETURNS INVOICE IMPORTED!")
    print("=" * 70)
    print(f"Products processed: {products_processed}/{len(invoice_data['products'])}")
    print(f"Total units returned: {total_units_returned}")
    print("=" * 70)


def scan_invoice_directory(directory='attached_assets'):
    """
    Scan directory for PDF invoice files

    Returns:
        list of PDF file paths
    """

    if not os.path.exists(directory):
        return []

    pdf_files = []

    for file in os.listdir(directory):
        if file.endswith('.pdf'):
            pdf_files.append(os.path.join(directory, file))

    # Sort by filename for consistent ordering
    pdf_files.sort()

    return pdf_files


def display_invoice_menu(pdf_files):
    """
    Display menu of available invoice PDFs

    Returns:
        selected PDF path or None
    """

    if not pdf_files:
        print("❌ No PDF invoices found in attached_assets directory")
        return None

    print("\n" + "=" * 70)
    print("📂 AVAILABLE INVOICE FILES")
    print("=" * 70)

    for i, pdf_path in enumerate(pdf_files, 1):
        filename = os.path.basename(pdf_path)

        # Try to extract date from filename (second occurrence: _20251030_)
        date_matches = re.findall(r'(\d{8})', filename)

        if len(date_matches) >= 2:
            # Use second date match (actual date, not invoice number)
            date_str = date_matches[1]
            try:
                date_obj = datetime.strptime(date_str, '%Y%m%d')
                date_display = date_obj.strftime('%b %d, %Y')
            except:
                date_display = date_str
        else:
            date_display = ''

        print(f"  [{i}] {filename}")
        if date_display:
            print(f"      Date: {date_display}")

    print("=" * 70)

    # Get user selection
    while True:
        choice = input(f"\nSelect invoice (1-{len(pdf_files)}) or 'q' to quit: ").strip().lower()

        if choice == 'q':
            return None

        try:
            choice_num = int(choice)
            if 1 <= choice_num <= len(pdf_files):
                return pdf_files[choice_num - 1]
            else:
                print(f"❌ Invalid choice. Enter 1-{len(pdf_files)}")
        except ValueError:
            print(f"❌ Invalid input. Enter 1-{len(pdf_files)} or 'q'")


def main():
    """Main entry point"""

    print("\n" + "=" * 70)
    print("🤖 AUTOMATED INVOICE PARSER")
    print("=" * 70)
    print("\nSupports Bread Store Demo invoices:")
    print("  - Sales invoices (deliveries)")
    print("  - Returns/Stale invoices (expired products)")

    # Scan for invoice PDFs
    pdf_files = scan_invoice_directory('attached_assets')

    if pdf_files:
        # Show menu and get selection
        pdf_path = display_invoice_menu(pdf_files)

        if not pdf_path:
            print("❌ No invoice selected")
            return
    else:
        # Fallback to manual entry
        print("\n⚠️  No invoices found in attached_assets directory")
        pdf_path = input("\nEnter PDF invoice path manually: ").strip()

        if not pdf_path:
            print("❌ No path provided")
            return

    # Parse invoice
    print("\n📄 Parsing invoice...")

    try:
        invoice_data = parse_bread_store_demo_invoice(pdf_path)
    except Exception as e:
        print(f"❌ Error parsing invoice: {e}")
        import traceback
        traceback.print_exc()
        return

    # Display summary
    display_invoice_summary(invoice_data)

    # Verify with user
    print("\n" + "=" * 70)
    print("VERIFICATION")
    print("=" * 70)
    print("Please verify the extracted data above is correct.")

    confirm = input("\nIs this data correct? (y/n): ").strip().lower()

    if confirm != 'y':
        print("❌ Import cancelled")
        return

    # Import based on type
    if invoice_data['type'] == 'sales':
        import_sales_invoice(invoice_data)
    else:
        import_returns_invoice(invoice_data)

    print("\n✅ Invoice processed successfully!")


if __name__ == "__main__":
    main()
