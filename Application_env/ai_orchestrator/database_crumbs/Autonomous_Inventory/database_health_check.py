#!/usr/bin/env python3
"""
Database Health Check & Schema Validation (PostgreSQL Version)
DevOps-style comprehensive database analysis
"""

from config import get_database, STORE_ID
from datetime import datetime

try:
    from timezone_utils import now_mst_str
except ImportError:
    def now_mst_str():
        return datetime.now().strftime('%Y-%m-%d %H:%M:%S MST')


def health_check():
    """
    Comprehensive database health check for PostgreSQL
    Returns issues found and recommendations
    """
    
    db = get_database()
    cursor = db.cursor
    
    print("\n" + "=" * 70)
    print("🏥 DATABASE HEALTH CHECK (PostgreSQL)")
    print("=" * 70)
    print(f"Database: levaintron_demo (PostgreSQL)")
    print(f"Timestamp: {now_mst_str()}")
    print("=" * 70)
    
    issues = []
    warnings = []
    recommendations = []
    
    # Check 1: Schema DEFAULT values
    print("\n📋 CHECK 1: Schema Defaults")
    print("-" * 70)
    
    cursor.execute("""
        SELECT column_default 
        FROM information_schema.columns 
        WHERE table_name = 'products' AND column_name = 'shelf_life_days'
    """)
    result = cursor.fetchone()
    default_val = result['column_default'] if result else None
    
    if default_val and '10' in str(default_val):
        issues.append("❌ products.shelf_life_days DEFAULT is 10 (should be 12)")
        print("  ❌ products.shelf_life_days DEFAULT 10 (should be 12)")
    else:
        print("  ✅ products.shelf_life_days DEFAULT correct")
    
    # Check 2: Actual data consistency
    print("\n📊 CHECK 2: Data Consistency")
    print("-" * 70)
    
    cursor.execute("SELECT DISTINCT shelf_life_days FROM products")
    shelf_lives = [row['shelf_life_days'] for row in cursor.fetchall()]
    
    if shelf_lives == [12]:
        print(f"  ✅ All products have shelf_life_days = 12")
    elif 10 in shelf_lives:
        issues.append(f"❌ Some products still have shelf_life_days = 10")
        print(f"  ❌ Found shelf_life_days values: {shelf_lives}")
    else:
        if shelf_lives:
            warnings.append(f"⚠️  Unusual shelf_life_days values: {shelf_lives}")
            print(f"  ⚠️  Found shelf_life_days values: {shelf_lives}")
        else:
            print("  ⚠️  No shelf_life_days data found")
    
    # Check 3: Duplicate physical counts
    print("\n🔍 CHECK 3: Data Integrity")
    print("-" * 70)
    
    cursor.execute('''
        SELECT product_id, store_id, count_date, COUNT(*) as count
        FROM physical_counts
        GROUP BY product_id, store_id, count_date
        HAVING COUNT(*) > 1
    ''')
    
    duplicates = cursor.fetchall()
    if duplicates:
        issues.append(f"❌ Found {len(duplicates)} duplicate physical counts")
        print(f"  ❌ Duplicate physical counts: {len(duplicates)}")
        for dup in list(duplicates)[:5]:
            print(f"     - Product {dup['product_id']} on {dup['count_date']}: {dup['count']} entries")
    else:
        print("  ✅ No duplicate physical counts")
    
    # Check 4: UNIQUE constraints
    print("\n🔐 CHECK 4: Schema Constraints")
    print("-" * 70)
    
    cursor.execute("""
        SELECT COUNT(*) as count
        FROM information_schema.table_constraints 
        WHERE table_name = 'physical_counts' AND constraint_type = 'UNIQUE'
    """)
    unique_count = cursor.fetchone()['count']
    
    if unique_count == 0:
        warnings.append("⚠️  physical_counts table missing UNIQUE constraint")
        print("  ⚠️  No UNIQUE constraint on (product_id, store_id, count_date)")
        recommendations.append("Add UNIQUE constraint to prevent duplicate counts")
    else:
        print("  ✅ UNIQUE constraints present")
    
    # Check 5: Foreign key enforcement (PostgreSQL always enforces)
    print("\n🔗 CHECK 5: Foreign Key Enforcement")
    print("-" * 70)
    print("  ✅ Foreign keys enforced (PostgreSQL default)")
    
    # Check 6: Index coverage
    print("\n⚡ CHECK 6: Index Coverage")
    print("-" * 70)
    
    cursor.execute("""
        SELECT indexname FROM pg_indexes WHERE tablename IN ('products', 'product_tokens', 'physical_counts')
    """)
    indexes = [row['indexname'] for row in cursor.fetchall()]
    
    expected_indexes = [
        'idx_product_tokens_status',
        'idx_product_tokens_expiration',
        'idx_transactions_date'
    ]
    
    for idx in expected_indexes:
        if idx in indexes:
            print(f"  ✅ {idx}")
        else:
            print(f"  ⚠️  Missing: {idx} (optional)")
    
    # Check 7: Token consistency
    print("\n🎫 CHECK 7: Token Integrity")
    print("-" * 70)
    
    cursor.execute("SELECT COUNT(*) as count FROM product_tokens")
    total_tokens = cursor.fetchone()['count']
    
    cursor.execute("SELECT status, COUNT(*) as count FROM product_tokens GROUP BY status")
    status_breakdown = {row['status']: row['count'] for row in cursor.fetchall()}
    
    print(f"  Total tokens: {total_tokens}")
    for status, count in status_breakdown.items():
        print(f"    {status}: {count}")
    
    # Check for tokens with invalid expiration dates (PostgreSQL date math)
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM product_tokens
        WHERE (expiration_date - arrival_date) != 12
    ''')
    
    invalid_shelf_life = cursor.fetchone()['count']
    if invalid_shelf_life > 0:
        warnings.append(f"⚠️  {invalid_shelf_life} tokens with shelf life != 12 days")
        print(f"  ⚠️  {invalid_shelf_life} tokens have shelf life != 12 days")
    else:
        print("  ✅ All tokens have correct 12-day shelf life")
    
    # Check 8: Orphaned records
    print("\n🔗 CHECK 8: Referential Integrity")
    print("-" * 70)
    
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM product_tokens pt
        LEFT JOIN products p ON pt.product_id = p.product_id
        WHERE p.product_id IS NULL
    ''')
    
    orphaned_tokens = cursor.fetchone()['count']
    if orphaned_tokens > 0:
        issues.append(f"❌ {orphaned_tokens} tokens reference non-existent products")
        print(f"  ❌ Orphaned tokens: {orphaned_tokens}")
    else:
        print("  ✅ No orphaned product tokens")
    
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM physical_counts pc
        LEFT JOIN products p ON pc.product_id = p.product_id
        WHERE p.product_id IS NULL
    ''')
    
    orphaned_counts = cursor.fetchone()['count']
    if orphaned_counts > 0:
        issues.append(f"❌ {orphaned_counts} physical counts reference non-existent products")
        print(f"  ❌ Orphaned physical counts: {orphaned_counts}")
    else:
        print("  ✅ No orphaned physical counts")
    
    # Summary
    print("\n" + "=" * 70)
    print("📊 HEALTH CHECK SUMMARY")
    print("=" * 70)
    
    print(f"\n❌ Issues Found: {len(issues)}")
    for issue in issues:
        print(f"  {issue}")
    
    print(f"\n⚠️  Warnings: {len(warnings)}")
    for warning in warnings:
        print(f"  {warning}")
    
    print(f"\n💡 Recommendations: {len(recommendations)}")
    for rec in recommendations:
        print(f"  {rec}")
    
    if not issues and not warnings:
        print("\n✅ DATABASE HEALTH: EXCELLENT")
        print("All checks passed! Database is production-ready.")
    elif not issues:
        print("\n✅ DATABASE HEALTH: GOOD")
        print("No critical issues, some optimizations recommended.")
    else:
        print("\n⚠️  DATABASE HEALTH: NEEDS ATTENTION")
        print("Critical issues found that should be fixed.")
    
    print("=" * 70)
    
    db.close()
    
    return {
        'issues': issues,
        'warnings': warnings,
        'recommendations': recommendations
    }


if __name__ == "__main__":
    health_check()
