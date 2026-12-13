#!/usr/bin/env python3
"""
Clear Product Tokens - Reset to Physical Count Baseline
Removes all tokens and delivery/returns transactions
Preserves physical count data from config.CURRENT_BASELINE_DATE
"""

from config import get_database, CURRENT_BASELINE_DATE, BASELINE_DESCRIPTION, USE_POSTGRESQL
import shutil
from datetime import datetime
import os


def backup_database(db_path='market_demo_inventory.db'):
    """Create backup before clearing (SQLite only)"""

    if USE_POSTGRESQL:
        print("ℹ️  PostgreSQL database - no file backup needed (use pg_dump instead)")
        return True

    # Create backups directory if it doesn't exist
    os.makedirs('database_backups', exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = f'database_backups/market_demo_inventory_backup_{timestamp}.db'

    try:
        shutil.copy(db_path, backup_path)
        print(f"✅ Database backed up to: {backup_path}")
        return True
    except Exception as e:
        print(f"❌ Backup failed: {e}")
        return False


def clear_tokens():
    """Clear all product tokens and related transactions"""

    db = get_database()

    print("\n" + "=" * 70)
    print("🗑️  DATABASE CLEANUP")
    print("=" * 70)

    # Count current tokens
    try:
        db.cursor.execute('SELECT COUNT(*) as count FROM product_tokens')
        token_count = db.cursor.fetchone()['count']
    except:
        token_count = 0

    # Count transactions (may not exist in older schemas)
    try:
        db.cursor.execute('''
            SELECT COUNT(*) as count FROM inventory_transactions 
            WHERE source IN ('delivery_invoice', 'returns_invoice')
        ''')
        transaction_count = db.cursor.fetchone()['count']
    except:
        transaction_count = 0

    print(f"\nCurrent state:")
    print(f"  Product tokens: {token_count}")
    print(f"  Delivery/Returns transactions: {transaction_count}")

    if token_count == 0 and transaction_count == 0:
        print("\n✅ Database already clean - nothing to remove")
        db.close()
        return

    # Confirm deletion
    print("\n" + "=" * 70)
    print("⚠️  WARNING: This will delete:")
    print("  - All product tokens")
    print("  - All delivery/returns transactions")
    print("\n✅ This will preserve:")
    print(f"  - {CURRENT_BASELINE_DATE} physical count data")
    print("  - Product master data")
    print("=" * 70)

    confirm = input("\nProceed with cleanup? (y/n): ").strip().lower()

    if confirm != 'y':
        print("❌ Cleanup cancelled")
        db.close()
        return

    # Delete tokens
    try:
        db.cursor.execute('DELETE FROM product_tokens')
        tokens_deleted = db.cursor.rowcount
    except:
        tokens_deleted = 0

    # Delete delivery/returns transactions (table may not exist)
    try:
        db.cursor.execute('''
            DELETE FROM inventory_transactions 
            WHERE source IN ('delivery_invoice', 'returns_invoice')
        ''')
        transactions_deleted = db.cursor.rowcount
    except:
        transactions_deleted = 0

    db.conn.commit()

    print("\n" + "=" * 70)
    print("✅ CLEANUP COMPLETE!")
    print("=" * 70)
    print(f"Tokens deleted: {tokens_deleted}")
    print(f"Transactions deleted: {transactions_deleted}")

    # Verify cleanup
    try:
        db.cursor.execute('SELECT COUNT(*) as count FROM product_tokens')
        remaining_tokens = db.cursor.fetchone()['count']
    except:
        remaining_tokens = 0

    try:
        db.cursor.execute('SELECT COUNT(*) as count FROM physical_counts')
        physical_count = db.cursor.fetchone()['count']
    except:
        physical_count = 0

    print("\n" + "=" * 70)
    print("DATABASE STATUS:")
    print("=" * 70)
    print(f"Product tokens: {remaining_tokens}")
    print(f"Physical count records: {physical_count}")
    print(f"\n✅ Database reset to {CURRENT_BASELINE_DATE} baseline")
    print(f"   ({BASELINE_DESCRIPTION})")
    print("=" * 70)

    db.close()


def main():
    """Main entry point"""

    print("\n" + "=" * 70)
    print("🔄 DATABASE RESET TOOL")
    print("=" * 70)
    print(f"\nThis tool resets your database to the {CURRENT_BASELINE_DATE} physical count baseline.")
    print("Perfect for starting fresh with token generation.")

    print("\n" + "=" * 70)
    print("CURRENT BASELINE (from config.py)")
    print("=" * 70)
    print(f"Date: {CURRENT_BASELINE_DATE}")
    print(f"Info: {BASELINE_DESCRIPTION}")
    print("=" * 70)

    # Backup first
    print("\n📦 Creating backup...")
    if not backup_database():
        print("❌ Cannot proceed without backup")
        return

    # Clear tokens
    clear_tokens()

    print("\n" + "=" * 70)
    print("🚀 NEXT STEPS:")
    print("=" * 70)
    print("1. Run: python3 generate_tokens.py")
    print("   - Set shelf life: 12 days (default)")
    print("   - Process returns: Choose based on your needs")
    print("")
    print("2. Import deliveries: python3 parse_invoice.py")
    print("3. Import returns: python3 parse_invoice.py")
    print("4. Test AI agent: python3 autonomous_agent.py")
    print("=" * 70)


if __name__ == "__main__":
    main()
