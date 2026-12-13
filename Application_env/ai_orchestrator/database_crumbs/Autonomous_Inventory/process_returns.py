#!/usr/bin/env python3
"""
Process Returns - FIFO Token Removal
Marks oldest tokens as returned/damaged for immediate inventory update
"""

from config import get_database
from datetime import datetime


def process_returns():
    """Process returns by marking oldest tokens (FIFO)"""

    print("=" * 70)
    print("📦 PROCESS RETURNS - FIFO Token Removal")
    print("=" * 70)
    print("\nThis tool marks the OLDEST tokens as returned/damaged.")
    print("Tokens are removed from inventory immediately.")

    db = get_database()
    store_id = '70012004'  # Market Demo

    # Get product ID
    product_id = input("\nEnter Product ID: ").strip()

    if not product_id:
        print("❌ No product ID entered")
        db.close()
        return

    # Verify product exists
    db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
    product = db.cursor.fetchone()

    if not product:
        print(f"❌ Product {product_id} not found")
        db.close()
        return

    product_name = product['product_name']
    print(f"✅ Found: {product_name}")

    # Get current in_stock tokens for this product (ordered by arrival date - oldest first)
    db.cursor.execute('''
        SELECT token_id, arrival_date, expiration_date, batch_id
        FROM product_tokens
        WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
        ORDER BY arrival_date ASC, created_at ASC
    ''', (product_id, store_id))

    tokens = db.cursor.fetchall()

    if not tokens:
        print(f"\n❌ No in_stock tokens found for {product_name}")
        db.close()
        return

    print(f"\n📊 Current in_stock: {len(tokens)} tokens")
    print("\nOldest tokens (FIFO order):")
    for i, token in enumerate(tokens[:5], 1):
        print(f"  {i}. {token['token_id'][:20]}... | Arrived: {token['arrival_date']} | Expires: {token['expiration_date']}")
    if len(tokens) > 5:
        print(f"  ... and {len(tokens) - 5} more")

    # Get quantity to return
    try:
        quantity = int(input(f"\nQuantity to remove (max {len(tokens)}): ").strip())
    except ValueError:
        print("❌ Invalid quantity")
        db.close()
        return

    if quantity <= 0:
        print("❌ Quantity must be positive")
        db.close()
        return

    if quantity > len(tokens):
        print(f"❌ Cannot remove {quantity} tokens. Only {len(tokens)} in stock.")
        db.close()
        return

    # Get reason
    print("\nReason for removal:")
    print("  1. returned  - Sent back to vendor (expired/unsold)")
    print("  2. damaged   - Product was damaged")
    print("  3. recalled  - Manufacturer recall")
    print("  4. shrinkage - Theft/loss")

    reason_input = input("\nEnter reason (1-4 or text): ").strip().lower()

    reason_map = {
        '1': 'returned',
        '2': 'damaged',
        '3': 'recalled',
        '4': 'shrinkage',
        'returned': 'returned',
        'damaged': 'damaged',
        'recalled': 'recalled',
        'shrinkage': 'shrinkage'
    }

    #status = reason_map.get(reason_input, 'returned') we will use the reason_maps later in production..
    status = 'returned' # simplified approach for now..

    # Confirm
    print("\n" + "=" * 70)
    print("CONFIRM REMOVAL")
    print("=" * 70)
    print(f"Product: {product_name} ({product_id})")
    print(f"Quantity: {quantity} tokens (oldest first)")
    print(f"Reason: {status}")
    print(f"Remaining after: {len(tokens) - quantity} tokens")

    print("\nTokens to be removed (FIFO - oldest first):")
    for i, token in enumerate(tokens[:quantity], 1):
        print(f"  {i}. {token['token_id'][:25]}... | Arrived: {token['arrival_date']}")

    confirm = input("\nProcess this removal? (yes/no): ").strip().lower()

    if confirm != 'yes':
        print("❌ Removal cancelled")
        db.close()
        return

    # Process removal - mark oldest tokens
    print("\n" + "=" * 70)
    print("PROCESSING REMOVAL...")
    print("=" * 70)

    today = datetime.now().strftime('%Y-%m-%d')
    removed_count = 0

    for token in tokens[:quantity]:
        try:
            db.cursor.execute('''
                UPDATE product_tokens
                SET status = %s,
                    status_date = %s,
                    consumed_date = %s,
                    updated_at = CURRENT_TIMESTAMP,
                    notes = %s
                WHERE token_id = %s
            ''', (
                status,
                today,
                today,
                f"Manual removal: {status} on {today}",
                token['token_id']
            ))
            removed_count += 1
            print(f"  ✅ {token['token_id'][:25]}... → {status}")
        except Exception as e:
            print(f"  ❌ Error: {e}")
            db.conn.rollback()

    db.conn.commit()

    # Show results
    print("\n" + "=" * 70)
    print("✅ REMOVAL COMPLETE!")
    print("=" * 70)
    print(f"Product: {product_name}")
    print(f"Tokens removed: {removed_count}")
    print(f"Status: {status}")
    print(f"Remaining in_stock: {len(tokens) - removed_count}")

    # Record transaction for audit trail
    try:
        db.cursor.execute('''
            INSERT INTO inventory_transactions
            (transaction_id, product_id, store_id, transaction_type, quantity,
             transaction_date, source, source_reference, notes, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
        ''', (
            f"ret_{product_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            product_id,
            store_id,
            'return',
            -removed_count,
            today,
            'process_returns',
            f"{status}_{today}",
            f"FIFO removal: {removed_count} oldest tokens marked as {status}"
        ))
        db.conn.commit()
        print(f"\n📝 Transaction recorded for audit trail")
    except Exception as e:
        print(f"\n⚠️  Could not record transaction: {e}")

    print("=" * 70)
    db.close()


if __name__ == "__main__":
    process_returns()
