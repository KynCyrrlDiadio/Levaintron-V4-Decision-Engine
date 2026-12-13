#!/usr/bin/env python3
"""
Database Path Diagnostic Tool
Tests if tray_factors.db can be found correctly
"""

import sys
from pathlib import Path

# Add Application_env directory to path
app_env_dir = Path(__file__).resolve().parent.parent.parent
if str(app_env_dir) not in sys.path:
    sys.path.insert(0, str(app_env_dir))

print("=" * 70)
print("DATABASE PATH DIAGNOSTIC TEST")
print("=" * 70)

# Test 1: Show current directory
print(f"\n✅ TEST 1: Current Directory")
print(f"   Working directory: {Path.cwd()}")
print(f"   This script location: {Path(__file__).resolve()}")

# Test 2: Calculate tray_factors.db path
print(f"\n✅ TEST 2: Calculate Database Path")
tray_factors_db_path = Path(__file__).parent.parent / 'tray_factors.db'
print(f"   Calculated path: {tray_factors_db_path}")
print(f"   Absolute path: {tray_factors_db_path.resolve()}")

# Test 3: Check if database exists
print(f"\n✅ TEST 3: Database Existence Check")
if tray_factors_db_path.exists():
    print(f"   ✅ DATABASE FOUND!")
    print(f"   Size: {tray_factors_db_path.stat().st_size / 1024:.2f} KB")
else:
    print(f"   ❌ DATABASE NOT FOUND!")
    print(f"   Expected location: {tray_factors_db_path.resolve()}")

# Test 4: Try to connect and query
print(f"\n✅ TEST 4: Database Connection Test")
if tray_factors_db_path.exists():
    try:
        import sqlite3

        conn = sqlite3.connect(str(tray_factors_db_path))
        cursor = conn.cursor()

        # Try to query the table
        cursor.execute('SELECT COUNT(*) FROM product_tray_factors')
        count = cursor.fetchone()[0]

        print(f"   ✅ CONNECTION SUCCESSFUL!")
        print(f"   Products in database: {count}")

        # Test a specific product query
        cursor.execute('''
            SELECT product_id, product_name, tray_factor
            FROM product_tray_factors
            WHERE product_id = "500107"
        ''')
        result = cursor.fetchone()

        if result:
            print(f"   ✅ TEST QUERY SUCCESSFUL!")
            print(f"   Product 500107: {result[1]}, Tray Factor: {result[2]}")
        else:
            print(f"   ⚠️  Product 500107 not found in database")

        conn.close()

    except Exception as e:
        print(f"   ❌ DATABASE ERROR: {e}")
else:
    print(f"   ⏭️  Skipping (database not found)")

# Test 5: Test DatabaseTools import
print(f"\n✅ TEST 5: DatabaseTools Import Test")
try:
    from qwen_manager import DatabaseTools

    db_tools = DatabaseTools()
    result = db_tools.query_product("500107")

    if result.get('found'):
        print(f"   ✅ DatabaseTools WORKING!")
        print(f"   Product: {result['product_name']}")
        print(f"   Tray Factor: {result['tray_factor']}")
    else:
        print(f"   ⚠️  Product not found via DatabaseTools")

except Exception as e:
    print(f"   ❌ IMPORT ERROR: {e}")

print(f"\n" + "=" * 70)
print("DIAGNOSTIC COMPLETE")
print("=" * 70)
print(f"\nIf all tests passed ✅, the autonomous agent should work!")
print(f"If any tests failed ❌, please share this output.\n")
