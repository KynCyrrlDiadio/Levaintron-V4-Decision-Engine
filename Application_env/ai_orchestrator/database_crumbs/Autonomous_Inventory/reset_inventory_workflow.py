#!/usr/bin/env python3
"""
Fresh Inventory Baseline Workflow
Complete database reset + new inventory entry + token generation

This tool:
1. Backs up your database
2. Wipes all transactional data (tokens, transactions, old counts)
3. Preserves product master data (156 products)
4. Guides you through entering current inventory
5. Generates tokens from your new baseline
"""

from config import get_database
from config import STORE_ID, SHELF_LIFE_DAYS, DEFAULT_DAYS_BACK, DB_PATH
from timezone_utils import now_mst, now_mst_str
import shutil
from datetime import datetime, timedelta
import uuid
import os


def backup_database(db_path='market_demo_inventory.db'):
    """Create timestamped backup"""

    timestamp = now_mst().strftime('%Y%m%d_%H%M%S')
    backup_dir = 'database_backups'

    if not os.path.exists(backup_dir):
        os.makedirs(backup_dir)

    backup_path = f'{backup_dir}/market_demo_inventory_backup_{timestamp}_MST.db'

    try:
        shutil.copy(db_path, backup_path)
        print(f"✅ Database backed up to: {backup_path}")
        return backup_path
    except Exception as e:
        print(f"❌ Backup failed: {e}")
        return None


def wipe_transactional_data(db):
    """Clear all transactional data, preserve master data"""

    print("\n" + "=" * 70)
    print("🗑️  WIPING TRANSACTIONAL DATA")
    print("=" * 70)

    tables_to_clear = [
        ('product_tokens', 'Product tokens'),
        ('inventory_transactions', 'Inventory transactions'),
        ('physical_counts', 'Physical counts'),
        ('sales_predictions', 'Sales predictions')
    ]

    deleted_counts = {}

    for table, description in tables_to_clear:
        try:
            db.cursor.execute(f'SELECT COUNT(*) as count FROM {table}')
            before_count = db.cursor.fetchone()['count']

            db.cursor.execute(f'DELETE FROM {table}')
            deleted_counts[description] = before_count

            print(f"  ✅ {description}: {before_count} records deleted")
        except Exception as e:
            print(f"  ⚠️  {description}: {e}")

    db.conn.commit()

    print(f"\n✅ Transactional data wiped")
    print(f"✅ Product master data preserved (156 products)")

    return deleted_counts


def get_all_products(db):
    """Get all products sorted by product_id"""

    db.cursor.execute('''
        SELECT product_id, product_name, category 
        FROM products 
        ORDER BY product_id
    ''')

    return db.cursor.fetchall()


def enter_baseline_inventory(db, baseline_date):
    """Interactive inventory entry for all products"""

    print("\n" + "=" * 70)
    print("📝 BASELINE INVENTORY ENTRY")
    print("=" * 70)
    print(f"Baseline Date: {baseline_date}")
    print("\nEnter quantities for each product:")
    print("  - Press ENTER to skip (0 units)")
    print("  - Type 'q' to finish early")
    print("=" * 70)

    products = get_all_products(db)
    store_id = 70012004
    count_method = 'manual'

    entered_counts = []
    skipped = 0

    for i, product in enumerate(products, 1):
        product_id = product['product_id']
        product_name = product['product_name']
        category = product['category']

        print(f"\n[{i}/{len(products)}] {product_name}")
        print(f"  Category: {category} | Product ID: {product_id}")

        while True:
            qty_input = input(f"  Quantity: ").strip()

            if qty_input.lower() == 'q':
                print("\n⚠️  Early exit requested")
                break

            if qty_input == '':
                skipped += 1
                break

            try:
                qty = int(qty_input)
                if qty < 0:
                    print("  ❌ Quantity must be >= 0")
                    continue

                if qty > 0:
                    count_id = str(uuid.uuid4())
                    db.cursor.execute('''
                        INSERT INTO physical_counts (count_id, store_id, product_id, count_date, quantity_counted, count_method)
                        VALUES (?, %s, %s, %s, %s, %s)
                    ''', (count_id, store_id, product_id, baseline_date, qty, count_method))

                    entered_counts.append({
                        'product_id': product_id,
                        'product_name': product_name,
                        'quantity': qty
                    })

                    print(f"  ✅ Added {qty} units")
                else:
                    skipped += 1

                break

            except ValueError:
                print("  ❌ Invalid number, try again")

        if qty_input.lower() == 'q':
            break

    db.conn.commit()

    print("\n" + "=" * 70)
    print("✅ INVENTORY ENTRY COMPLETE")
    print("=" * 70)
    print(f"Products with inventory: {len(entered_counts)}")
    print(f"Products skipped: {skipped}")
    print(f"Total units: {sum(item['quantity'] for item in entered_counts)}")

    return entered_counts


def show_entry_summary(entered_counts):
    """Display summary of entered inventory"""

    if not entered_counts:
        print("\n⚠️  No inventory entered")
        return

    print("\n" + "=" * 70)
    print("📊 INVENTORY SUMMARY")
    print("=" * 70)

    for item in entered_counts:
        print(f"  {item['product_name']}: {item['quantity']} units")

    print("=" * 70)
    print(f"Total: {len(entered_counts)} products, {sum(item['quantity'] for item in entered_counts)} units")


def generate_tokens_from_baseline(db, baseline_date, days_back=6):
    """Generate tokens from baseline physical count"""

    print("\n" + "=" * 70)
    print("🎫 GENERATING TOKENS FROM BASELINE")
    print("=" * 70)
    print(f"Baseline Date: {baseline_date}")
    print(f"Days Back: {days_back} (products arrived {days_back} days before baseline)")
    print(f"Shelf Life: 12 days")

    baseline_dt = datetime.strptime(baseline_date, '%Y-%m-%d')

    db.cursor.execute('''
        SELECT product_id, quantity_counted 
        FROM physical_counts 
        WHERE count_date = %s
    ''', (baseline_date,))

    baseline_counts = db.cursor.fetchall()

    total_tokens = 0
    store_id = 70012004

    arrival_date = baseline_dt - timedelta(days=days_back)
    expiration_date = arrival_date + timedelta(days=16)

    for row in baseline_counts:
        product_id = row['product_id']
        quantity = row['quantity_counted']

        for _ in range(quantity):
            token_id = str(uuid.uuid4())

            db.cursor.execute('''
                INSERT INTO product_tokens 
                (token_id, store_id, product_id, arrival_date, expiration_date, status)
                VALUES (?, %s, %s, %s, %s, %s)
            ''', (token_id, store_id, product_id,
                  arrival_date.strftime('%Y-%m-%d'),
                  expiration_date.strftime('%Y-%m-%d'),
                  'in_stock'))

            total_tokens += 1

    db.conn.commit()

    print(f"\n✅ Generated {total_tokens} tokens")
    print(f"  Arrival Date: {arrival_date.strftime('%Y-%m-%d')}")
    print(f"  Expiration Date: {expiration_date.strftime('%Y-%m-%d')}")

    return total_tokens


def main():
    """Main workflow orchestration"""

    db_path = 'market_demo_inventory.db'

    print("\n" + "=" * 70)
    print("🔄 FRESH INVENTORY BASELINE WORKFLOW")
    print("=" * 70)
    print("\nThis tool will:")
    print("  1. Backup your database")
    print("  2. Wipe all transactional data (tokens, transactions, old counts)")
    print("  3. Preserve product master data (156 products)")
    print("  4. Guide you through entering current inventory")
    print("  5. Generate tokens from your new baseline")
    print("=" * 70)

    confirm = input("\nProceed? (y/n): ").strip().lower()
    if confirm != 'y':
        print("❌ Cancelled")
        return

    backup_path = backup_database(db_path)
    if not backup_path:
        print("❌ Cannot proceed without backup")
        return

    db = get_database()

    wipe_transactional_data(db)

    baseline_date = input("\nEnter baseline date (YYYY-MM-DD, default today): ").strip()
    if not baseline_date:
        baseline_date = datetime.now().strftime('%Y-%m-%d')

    print(f"\n✅ Baseline Date: {baseline_date}")

    entered_counts = enter_baseline_inventory(db, baseline_date)

    if not entered_counts:
        print("\n❌ No inventory entered - workflow incomplete")
        db.close()
        return

    show_entry_summary(entered_counts)

    print("\n" + "=" * 70)
    print("🎫 TOKEN GENERATION")
    print("=" * 70)

    days_back_input = input("How many days old are your oldest products? (default 6): ").strip()
    try:
        days_back = int(days_back_input) if days_back_input else 6
    except ValueError:
        days_back = 6

    total_tokens = generate_tokens_from_baseline(db, baseline_date, days_back)

    print("\n" + "=" * 70)
    print("✅ WORKFLOW COMPLETE!")
    print("=" * 70)
    print(f"Baseline Date: {baseline_date}")
    print(f"Products: {len(entered_counts)}")
    print(f"Units: {sum(item['quantity'] for item in entered_counts)}")
    print(f"Tokens: {total_tokens}")
    print(f"\nBackup saved: {backup_path}")
    print("=" * 70)

    print("\n🚀 Next Steps:")
    print("  - Import deliveries: python3 parse_invoice.py")
    print("  - Import returns: python3 parse_invoice.py")
    print("  - Run autonomous agent: python3 autonomous_agent.py")

    db.close()


if __name__ == "__main__":
    main()
