#!/usr/bin/env python3
"""
Token Generation System
Creates individual product tokens with expiration dates from physical counts
Handles returns/expired adjustments that occurred after the count
"""

from config import get_database
from datetime import datetime, timedelta
import uuid
from config import CURRENT_BASELINE_DATE, STORE_ID, SHELF_LIFE_DAYS
from timezone_utils import now_mst_str
from config import get_latest_baseline_id


def generate_tokens_from_physical_count(count_date=None, store_id=None,
                                        returns_date=None, shelf_life_days=None):
    """
    Generate individual product tokens from physical count baseline

    Args:
        count_date: Date of physical inventory count (defaults to config.CURRENT_BASELINE_DATE)
        store_id: Store identifier (defaults to config.STORE_ID)
        returns_date: Optional date when returns/expired items were processed
        shelf_life_days: Number of days until expiration (defaults to config.SHELF_LIFE_DAYS)
    """
    
    if count_date is None:
        count_date = CURRENT_BASELINE_DATE
    if store_id is None:
        store_id = STORE_ID
    if shelf_life_days is None:
        shelf_life_days = SHELF_LIFE_DAYS

    print("=" * 70)
    print("🏷️  TOKEN GENERATION SYSTEM")
    print("=" * 70)

    db = get_database()

    # Get the LATEST baseline_id
    latest_baseline = get_latest_baseline_id(db)

    if not latest_baseline:
        print("❌ No baseline found in database")
        return

    print(f"📅 Processing latest baseline: {latest_baseline}")

    # Query only products from THIS baseline
    # Step 1: Get physical counts from latest baseline
    db.cursor.execute('''
                      SELECT pc.product_id, p.product_name, pc.quantity_counted, p.shelf_life_days
                      FROM physical_counts pc
                               JOIN products p ON pc.product_id = p.product_id
                      WHERE pc.baseline_id = %s
                        AND pc.store_id = %s
                      ORDER BY p.product_name
                      ''', (latest_baseline, store_id))

    physical_counts = db.cursor.fetchall()

    if not physical_counts:
        print(f"\n❌ No physical counts found for {count_date}")
        db.close()
        return

    print(f"✅ Found {len(physical_counts)} products from physical count")

    # Step 2: Check for returns/expired after count date
    returns_adjustments = {}

    if returns_date:
        print(f"\n⚠️  Checking for returns/expired on: {returns_date}")

        db.cursor.execute('''
            SELECT product_id, quantity
            FROM inventory_transactions
            WHERE transaction_date = %s 
            AND store_id = %s
            AND transaction_type = 'return'
            AND source = 'returns_invoice'
        ''', (returns_date, store_id))

        returns = db.cursor.fetchall()

        for ret in returns:
            returns_adjustments[ret['product_id']] = ret['quantity']
            print(f"  Found return: Product {ret['product_id']} - {ret['quantity']} units expired")

    # Step 3: Generate tokens for each product
    print("\n" + "=" * 70)
    print("GENERATING TOKENS")
    print("=" * 70)

    total_tokens = 0
    total_adjusted = 0

    for count in physical_counts:
        product_id = count['product_id']
        product_name = count['product_name']
        quantity = count['quantity_counted']
        # Use user-provided shelf_life_days for ALL tokens from physical count
        shelf_life = shelf_life_days

        # Adjust for returns if applicable
        returned_qty = abs(returns_adjustments.get(product_id, 0))  # Always positive
        adjusted_quantity = quantity - returned_qty

        if adjusted_quantity < 0:
            print(f"\n⚠️  WARNING: {product_name}")
            print(f"   Physical count: {quantity}, Returns: {returned_qty}")
            print(f"   Adjusted to 0 (cannot have negative inventory)")
            adjusted_quantity = 0

        # Generate tokens for adjusted quantity
        if adjusted_quantity > 0:
            batch_id = f"batch_{count_date.replace('-', '')}_{uuid.uuid4().hex[:6]}"

            # Calculate expiration date (arrival date + shelf life)
            arrival_date = datetime.strptime(count_date, '%Y-%m-%d')
            expiration_date = arrival_date + timedelta(days=shelf_life)

            # If returns happened after count, those tokens already expired
            # So we generate tokens that will expire at the normal shelf life

            for i in range(adjusted_quantity):
                token_id = db.create_product_token(
                    product_id=product_id,
                    store_id=store_id,
                    arrival_date=count_date,
                    shelf_life_days=shelf_life,
                    batch_id=batch_id
                )
                total_tokens += 1

            status_msg = f"\n✅ {product_name} ({product_id})"
            status_msg += f"\n   Physical count: {quantity} units"

            if returned_qty > 0:
                status_msg += f"\n   Returns (expired): -{returned_qty} units"
                status_msg += f"\n   Net inventory: {adjusted_quantity} units"
                total_adjusted += 1
            else:
                status_msg += f"\n   Net inventory: {adjusted_quantity} units"

            status_msg += f"\n   Arrival: {count_date}"
            status_msg += f"\n   Expiration: {expiration_date.strftime('%Y-%m-%d')}"
            status_msg += f"\n   Generated: {adjusted_quantity} tokens"

            if total_tokens <= 10 or total_adjusted > 0:
                print(status_msg)

    # Summary
    print("\n" + "=" * 70)
    print("✅ TOKEN GENERATION COMPLETE!")
    print("=" * 70)
    print(f"Total products processed: {len(physical_counts)}")
    print(f"Products with returns adjustments: {total_adjusted}")
    print(f"Total tokens generated: {total_tokens}")

    # Verify token count
    db.cursor.execute('''
        SELECT COUNT(*) as count 
        FROM product_tokens 
        WHERE store_id = %s AND status = 'in_stock'
    ''', (store_id,))

    token_count = db.cursor.fetchone()['count']
    print(f"Tokens in database: {token_count}")

    print("\n" + "=" * 70)

    # CRITICAL: Commit tokens to database before closing
    db.conn.commit()
    db.close()


def main():
    """Main entry point"""

    print("\n" + "=" * 70)
    print("TOKEN GENERATION WIZARD")
    print("=" * 70)

    print("\nThis will create individual product tokens from your latest physical inventory count.")
    print("Each token represents ONE product unit with an expiration date.")
    
    # Show current config
    print("\n" + "=" * 70)
    print("CURRENT CONFIGURATION (from config.py)")
    print("=" * 70)
    print(f"Baseline Date: {CURRENT_BASELINE_DATE}")
    print(f"Store ID: {STORE_ID}")
    print(f"Shelf Life: {SHELF_LIFE_DAYS} days ({SHELF_LIFE_DAYS / 7:.1f} weeks)")
    print("=" * 70)

    # Ask for shelf life override
    print("\n" + "=" * 70)
    print("SHELF LIFE CONFIGURATION")
    print("=" * 70)
    print("\nHow many days until products expire?")
    print("(This applies to all tokens from the physical count)")

    shelf_life_input = input(f"\nEnter number of days [default: {SHELF_LIFE_DAYS} days]: ").strip()

    if shelf_life_input:
        try:
            shelf_life_days = int(shelf_life_input)
            if shelf_life_days <= 0:
                print(f"❌ Shelf life must be positive. Using default: {SHELF_LIFE_DAYS} days")
                shelf_life_days = SHELF_LIFE_DAYS
        except ValueError:
            print(f"❌ Invalid number. Using default: {SHELF_LIFE_DAYS} days")
            shelf_life_days = SHELF_LIFE_DAYS
    else:
        shelf_life_days = SHELF_LIFE_DAYS

    print(f"✅ Shelf life set to: {shelf_life_days} days ({shelf_life_days / 7:.1f} weeks)")

    # Ask about returns
    print("\n" + "=" * 70)
    print("RETURNS/EXPIRED ADJUSTMENT")
    print("=" * 70)
    print("\nDid you have any returns/expired products AFTER your latest inventory count?")
    print("(These will be subtracted from the current latest inventory count baseline)")

    has_returns = input("\nProcess returns invoice? (y/n): ").strip().lower()

    if has_returns == 'y':
        returns_date = input(f"Enter returns date (YYYY-MM-DD) [default: {CURRENT_BASELINE_DATE}]: ").strip()
        if not returns_date:
            returns_date = CURRENT_BASELINE_DATE

        print(f"\n⚠️  Will process returns from {returns_date}")
        print("Make sure you've imported the returns invoice first!")

        confirm = input("\nContinue with token generation? (y/n): ").strip().lower()
        if confirm != 'y':
            print("❌ Token generation cancelled")
            return

        generate_tokens_from_physical_count(
            count_date=CURRENT_BASELINE_DATE,
            store_id=STORE_ID,
            returns_date=returns_date,
            shelf_life_days=shelf_life_days
        )
    else:
        print("\n✅ Processing without returns adjustments")

        confirm = input("\nContinue with token generation? (y/n): ").strip().lower()
        if confirm != 'y':
            print("❌ Token generation cancelled")
            return

        generate_tokens_from_physical_count(
            count_date=CURRENT_BASELINE_DATE,
            store_id=STORE_ID,
            returns_date=None,
            shelf_life_days=shelf_life_days
        )


if __name__ == "__main__":
    main()
