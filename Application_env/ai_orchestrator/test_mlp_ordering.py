#!/usr/bin/env python3
"""
Test Command for MLP-Powered Ordering Pipeline

Run from the Application_env directory:
    cd ~/Levaintron-V4-Decision-Engine/Application_env
    python -m ai_orchestrator.test_mlp_ordering --check
    python -m ai_orchestrator.test_mlp_ordering --dry-run --product 500103

Or run directly from inside ai_orchestrator:
    cd ~/Levaintron-V4-Decision-Engine/Application_env/ai_orchestrator
    python test_mlp_ordering.py --check
    python test_mlp_ordering.py --dry-run --product 500103

Modes:
    --check         Quick health check (DB + MLP model load)
    --dry-run       MLP + tray conversion WITHOUT placing orders (safe)
    --full          Full pipeline including LIVE Selenium ordering
    --mlp-only      Test MLP recommendation only (no Selenium)
    --selenium-only Test Selenium HUB ordering only (LIVE - asks confirmation)
    --batch         Batch MLP scan for all products

Examples:
    python test_mlp_ordering.py --check
    python test_mlp_ordering.py --dry-run --product 500103
    python test_mlp_ordering.py --full --product 500103
    python test_mlp_ordering.py --mlp-only --product 500103
    python test_mlp_ordering.py --selenium-only -p 500103 -t 2 -d 4
    python test_mlp_ordering.py --batch
"""

import sys
import os
import json
import argparse
import traceback
from datetime import datetime, timedelta
from pathlib import Path

# Fix Python path so imports work whether run from:
#   Application_env/           ->  python -m ai_orchestrator.test_mlp_ordering
#   Application_env/ai_orchestrator/  ->  python test_mlp_ordering.py
_this_dir = Path(__file__).resolve().parent
_parent_dir = _this_dir.parent

# Add Application_env to sys.path so "from ai_orchestrator.xxx import yyy" works
if str(_parent_dir) not in sys.path:
    sys.path.insert(0, str(_parent_dir))

# Also ensure ai_orchestrator is recognized as a package
# by verifying __init__.py exists
_init_file = _this_dir / '__init__.py'
if not _init_file.exists():
    print(f"WARNING: {_init_file} not found. Creating empty __init__.py")
    _init_file.touch()

DIVIDER = "=" * 70
SECTION = "-" * 50


def print_header(title):
    print(f"\n{DIVIDER}")
    print(f"  {title}")
    print(DIVIDER)


def print_step(step_num, title):
    print(f"\n{SECTION}")
    print(f"  STEP {step_num}: {title}")
    print(SECTION)


def print_result(result, indent=2):
    prefix = " " * indent
    if isinstance(result, dict):
        for key, value in result.items():
            if key == 'pipeline_log':
                print(f"{prefix}{key}: [detailed log omitted - use --verbose to see]")
            elif isinstance(value, dict):
                print(f"{prefix}{key}:")
                print_result(value, indent + 2)
            elif isinstance(value, list) and len(value) > 5:
                print(f"{prefix}{key}: [{len(value)} items]")
            else:
                print(f"{prefix}{key}: {value}")
    else:
        print(f"{prefix}{result}")


def test_mlp_only(product_id, verbose=False):
    """Test Stage 1: MLP recommendation only (no Selenium)"""
    print_header(f"MLP-ONLY TEST - Product: {product_id}")

    print_step(1, "Loading MLP Decision Engine")
    try:
        from ai_orchestrator.mlp_decision_tools import MLPDecisionEngine
        engine = MLPDecisionEngine()
        print(f"  Model loaded: {engine.model is not None}")
        print(f"  Device: {engine.device}")
        if engine.model:
            params = sum(p.numel() for p in engine.model.parameters())
            print(f"  Parameters: {params:,}")
    except Exception as e:
        print(f"  FAILED to load MLP: {e}")
        if verbose:
            traceback.print_exc()
        return False

    print_step(2, "Getting MLP Recommendation")
    try:
        result = engine.get_recommendation(product_id)
        print_result(result)

        if result.get('success'):
            print(f"\n  >>> MLP DECISION: Order {result['recommendation']} loaves")
            print(f"  >>> Confidence: {result['confidence']:.1%}")
            print(f"  >>> Method: {result['method']}")
            print(f"  >>> Tray Factor: {result.get('tray_factor', 'N/A')}")
            print(f"  >>> Trays Needed: {result.get('trays_needed', 'N/A')}")
            print(f"  >>> Total Units: {result.get('total_units', 'N/A')}")
            print(f"  >>> Current Stock: {result.get('current_stock', 'N/A')}")
            print(f"  >>> Sales Rate: {result.get('estimated_sales_rate', 'N/A')}/day")
            return True
        else:
            print(f"\n  >>> MLP FAILED: {result.get('error', 'Unknown error')}")
            return False

    except Exception as e:
        print(f"  FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False


def test_tray_conversion(product_id, mlp_loaves=None, verbose=False):
    """Test Stage 2: Tray factor lookup and conversion"""
    print_header(f"TRAY CONVERSION TEST - Product: {product_id}")

    print_step(1, "Database Lookup")
    try:
        from ai_orchestrator.agent_tools import DatabaseTools
        db_tools = DatabaseTools()
        product = db_tools.query_product(product_id)
        print_result(product)

        if not product.get('found'):
            print(f"\n  >>> Product {product_id} NOT FOUND in database")
            return None

        tray_factor = product.get('tray_factor', 1)
        print(f"\n  >>> Product: {product['product_name']}")
        print(f"  >>> Tray Factor: {tray_factor}")

    except Exception as e:
        print(f"  FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return None

    if mlp_loaves is None:
        print_step(2, "Getting MLP Recommendation for Conversion")
        try:
            from ai_orchestrator.mlp_decision_tools import MLPDecisionEngine
            engine = MLPDecisionEngine()
            result = engine.get_recommendation(product_id)
            if result.get('success'):
                mlp_loaves = result['recommendation']
                print(f"  MLP recommends: {mlp_loaves} loaves")
            else:
                mlp_loaves = 5
                print(f"  MLP failed, using test value: {mlp_loaves} loaves")
        except Exception as e:
            mlp_loaves = 5
            print(f"  MLP not available ({e}), using test value: {mlp_loaves} loaves")

    print_step(3, "Tray Conversion Math")
    if tray_factor > 0:
        num_trays_exact = mlp_loaves / tray_factor
        num_trays_rounded = max(1, round(num_trays_exact)) if num_trays_exact != int(num_trays_exact) else int(num_trays_exact)
    else:
        num_trays_exact = mlp_loaves
        num_trays_rounded = mlp_loaves

    total_units = int(num_trays_rounded * tray_factor) if tray_factor > 0 else mlp_loaves

    print(f"  MLP Loaves:        {mlp_loaves}")
    print(f"  Tray Factor:       {tray_factor}")
    print(f"  Exact Trays:       {num_trays_exact:.4f}")
    print(f"  Rounded Trays:     {num_trays_rounded} (nearest, min 1)")
    print(f"  Total Units:       {total_units}")
    print(f"  Rounding Applied:  {num_trays_exact != num_trays_rounded}")
    print(f"\n  >>> HUB will receive: {num_trays_rounded} trays")
    print(f"  >>> Which equals:     {total_units} units ({num_trays_rounded} x {tray_factor})")

    return {
        'tray_factor': tray_factor,
        'num_trays': num_trays_rounded,
        'total_units': total_units,
        'product_name': product['product_name']
    }


def test_selenium_only(product_id, num_trays=1, date_offset=4, verbose=False):
    """Test Stage 3: Selenium HUB ordering (LIVE - will actually place an order!)"""
    print_header(f"SELENIUM HUB TEST - Product: {product_id}")
    print(f"  WARNING: This will attempt to PLACE A REAL ORDER on HUB!")
    print(f"  Product:     {product_id}")
    print(f"  Trays:       {num_trays}")
    print(f"  Date Offset: {date_offset} days from today")

    target_date = (datetime.now() + timedelta(days=date_offset)).strftime('%Y-%m-%d (%A)')
    print(f"  Target Date: {target_date}")

    confirm = input("\n  Type 'YES' to proceed with LIVE order: ").strip()
    if confirm != 'YES':
        print("  Cancelled.")
        return False

    print_step(1, "Initializing OrderTools")
    try:
        from ai_orchestrator.agent_tools import DatabaseTools, OrderTools
        db_tools = DatabaseTools()
        order_tools = OrderTools(db_tools)
        print("  OrderTools initialized")
    except Exception as e:
        print(f"  FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False

    print_step(2, f"Placing Order via place_order_on_hub")
    try:
        result = order_tools.place_order_on_hub(
            product_id=product_id,
            num_trays=num_trays,
            date_offset=date_offset
        )
        print_result(result)

        if result.get('success'):
            print(f"\n  >>> ORDER PLACED SUCCESSFULLY")
            print(f"  >>> Product: {result.get('product_name', product_id)}")
            print(f"  >>> Trays: {result.get('trays_ordered', num_trays)}")
            print(f"  >>> Units: {result.get('units_ordered', 'N/A')}")
        else:
            print(f"\n  >>> ORDER FAILED: {result.get('error', 'Unknown error')}")

        return result.get('success', False)

    except Exception as e:
        print(f"  FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False
    finally:
        try:
            order_tools.release_sessions()
            print("  Browser sessions released")
        except:
            pass


def test_dry_run(product_id, verbose=False):
    """Dry Run: MLP + Tray Conversion + Date Scanning (NO actual order)"""
    print_header(f"DRY RUN TEST - Product: {product_id}")
    print("  This tests everything EXCEPT the actual Selenium order placement.")
    print("  No orders will be placed on HUB.\n")

    print_step(1, "MLP Recommendation")
    mlp_loaves = None
    mlp_result = None
    try:
        from ai_orchestrator.mlp_decision_tools import MLPDecisionEngine
        engine = MLPDecisionEngine()
        mlp_result = engine.get_recommendation(product_id)

        if mlp_result.get('success'):
            mlp_loaves = mlp_result['recommendation']
            print(f"  Product:      {mlp_result.get('product_name', 'Unknown')}")
            print(f"  Current Stock: {mlp_result.get('current_stock', 'N/A')}")
            print(f"  Sales Rate:   {mlp_result.get('estimated_sales_rate', 'N/A')}/day")
            print(f"  Days Inventory: {mlp_result.get('days_of_inventory', 'N/A')}")
            print(f"  Seasonal:     {mlp_result.get('seasonal_factor', 'N/A')}")
            print(f"  Decision:     {mlp_loaves} loaves")
            print(f"  Confidence:   {mlp_result['confidence']:.1%}")
            print(f"  Method:       {mlp_result['method']}")
            print(f"  Tray Factor:  {mlp_result.get('tray_factor', 'N/A')}")
            print(f"  Trays Needed: {mlp_result.get('trays_needed', 'N/A')}")
        else:
            print(f"  MLP Failed: {mlp_result.get('error')}")
            mlp_loaves = 5
            print(f"  Using fallback: {mlp_loaves} loaves")
    except Exception as e:
        print(f"  MLP Error: {e}")
        mlp_loaves = 5
        print(f"  Using fallback: {mlp_loaves} loaves")
        if verbose:
            traceback.print_exc()

    if mlp_loaves == 0:
        print(f"\n  >>> MLP says NO ORDER needed. Stock is adequate.")
        print(f"  >>> Dry run complete - nothing to order.")
        return True

    print_step(2, "Tray Factor Conversion")
    conversion = test_tray_conversion(product_id, mlp_loaves, verbose)
    if not conversion:
        print("  Tray conversion failed")
        return False

    print_step(3, "Date Scan Preview (no Selenium)")
    print("  Scanning dates that would be attempted:")
    today = datetime.now()
    for offset in range(0, 14):
        target = today + timedelta(days=offset)
        day_name = target.strftime('%A')
        date_str = target.strftime('%Y-%m-%d')
        locked = offset < 4
        status = "LOCKED (< 4 day lead time)" if locked else "WOULD ATTEMPT"
        print(f"    Day {offset:2d}: {date_str} ({day_name:9s}) - {status}")

    print_step(4, "Dry Run Summary")
    print(f"  Product:        {conversion['product_name']}")
    print(f"  MLP Decision:   {mlp_loaves} loaves")
    print(f"  Tray Factor:    {conversion['tray_factor']}")
    print(f"  Trays to Order: {conversion['num_trays']}")
    print(f"  Total Units:    {conversion['total_units']}")
    print(f"  First Attempt:  Day 0 ({today.strftime('%Y-%m-%d')})")
    print(f"  Max Attempts:   14 dates")
    if mlp_result:
        print(f"  Confidence:     {mlp_result.get('confidence', 0):.1%}")
        print(f"  Method:         {mlp_result.get('method', 'N/A')}")
    print(f"\n  >>> To place this order for real, run with --full")
    return True


def test_full_pipeline(product_id, verbose=False):
    """Full Pipeline: MLP → Tray Conversion → Selenium → HUB (LIVE ORDER)"""
    print_header(f"FULL PIPELINE TEST - Product: {product_id}")
    print("  WARNING: This will run the COMPLETE pipeline including LIVE ordering!")

    confirm = input("  Type 'YES' to proceed: ").strip()
    if confirm != 'YES':
        print("  Cancelled.")
        return False

    print_step(1, "Running mlp_auto_order()")
    try:
        from ai_orchestrator.mlp_powered_ordering import mlp_auto_order
        result = mlp_auto_order(product_id)

        print_result(result)

        if verbose and 'pipeline_log' in result:
            print(f"\n  PIPELINE LOG:")
            print(json.dumps(result['pipeline_log'], indent=4))

        if result.get('success'):
            print(f"\n  >>> PIPELINE RESULT: {result.get('action', 'unknown')}")
            print(f"  >>> Message: {result.get('message', '')}")
            if result.get('pipeline_duration_seconds'):
                print(f"  >>> Duration: {result['pipeline_duration_seconds']}s")
        else:
            print(f"\n  >>> PIPELINE FAILED: {result.get('error', 'Unknown')}")

        return result.get('success', False)

    except Exception as e:
        print(f"  FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False


def test_batch(product_ids=None, dry_run=True, verbose=False):
    """Batch test: Run MLP for multiple products"""
    print_header("BATCH TEST" + (" (DRY RUN)" if dry_run else " (LIVE)"))

    if product_ids:
        print(f"  Products: {', '.join(product_ids)}")
    else:
        print("  Products: All from database")

    if not dry_run:
        confirm = input("  This will place LIVE orders. Type 'YES' to proceed: ").strip()
        if confirm != 'YES':
            print("  Cancelled.")
            return False

    if dry_run:
        from ai_orchestrator.mlp_decision_tools import MLPDecisionEngine
        engine = MLPDecisionEngine()

        if product_ids is None:
            from ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
            db = get_database()
            db.cursor.execute('SELECT product_id, product_name FROM products ORDER BY product_id')
            rows = db.cursor.fetchall()
            product_ids = [row['product_id'] for row in rows]
            db.close()

        results = []
        for pid in product_ids:
            try:
                rec = engine.get_recommendation(pid)
                if rec.get('success'):
                    results.append({
                        'product_id': pid,
                        'product_name': rec.get('product_name', 'Unknown'),
                        'recommendation': rec['recommendation'],
                        'confidence': f"{rec['confidence']:.1%}",
                        'method': rec['method'],
                        'stock': rec.get('current_stock', 0),
                        'trays_needed': rec.get('trays_needed', 'N/A'),
                        'total_units': rec.get('total_units', 'N/A')
                    })
                else:
                    results.append({
                        'product_id': pid,
                        'error': rec.get('error', 'Failed')
                    })
            except Exception as e:
                results.append({'product_id': pid, 'error': str(e)})

        print(f"\n  {'ID':<12} {'Product':<30} {'Stock':>6} {'MLP':>5} {'Trays':>6} {'Units':>6} {'Conf':>8} {'Method'}")
        print(f"  {'-'*12} {'-'*30} {'-'*6} {'-'*5} {'-'*6} {'-'*6} {'-'*8} {'-'*10}")
        for r in results:
            if 'error' in r:
                print(f"  {r['product_id']:<12} ERROR: {r['error']}")
            else:
                print(f"  {r['product_id']:<12} {r['product_name']:<30} {r['stock']:>6} {r['recommendation']:>5} {str(r['trays_needed']):>6} {str(r['total_units']):>6} {r['confidence']:>8} {r['method']}")

        orders_needed = sum(1 for r in results if r.get('recommendation', 0) > 0)
        no_order = sum(1 for r in results if r.get('recommendation', 0) == 0)
        errors = sum(1 for r in results if 'error' in r)
        print(f"\n  Summary: {orders_needed} need ordering, {no_order} adequate stock, {errors} errors")

    else:
        from ai_orchestrator.mlp_powered_ordering import mlp_batch_order
        result = mlp_batch_order(product_ids)
        print_result(result)

    return True


def test_database_connection(verbose=False):
    """Quick database connectivity test"""
    print_header("DATABASE CONNECTION TEST")

    print_step(1, "Connecting to PostgreSQL")
    try:
        from ai_orchestrator.agent_tools import DatabaseTools
        db_tools = DatabaseTools()
        stats = db_tools.get_database_stats()
        print(f"  Total Products: {stats.get('total_products', 0)}")
        print(f"  Top Tray Factors: {stats.get('top_tray_factors', [])}")
        print(f"  >>> Database OK")
        return True
    except Exception as e:
        print(f"  >>> Database FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False


def test_mlp_model_load(verbose=False):
    """Quick MLP model load test"""
    print_header("MLP MODEL LOAD TEST")

    print_step(1, "Loading PyTorch MLP")
    try:
        from ai_orchestrator.mlp_decision_tools import MLPDecisionEngine
        engine = MLPDecisionEngine()

        if engine.model:
            params = sum(p.numel() for p in engine.model.parameters())
            print(f"  Model:      Loaded")
            print(f"  Device:     {engine.device}")
            print(f"  Parameters: {params:,}")
            print(f"  Classes:    {engine.ORDER_CLASSES}")
            print(f"  >>> MLP Model OK")
            return True
        else:
            print(f"  >>> MLP Model NOT LOADED (using rule-based fallback)")
            return False
    except Exception as e:
        print(f"  >>> MLP FAILED: {e}")
        if verbose:
            traceback.print_exc()
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Test MLP-Powered Ordering Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --dry-run --product 500103        Dry run for product 500103
  %(prog)s --full --product 500103           Full pipeline (LIVE order!)
  %(prog)s --mlp-only --product 500103       MLP recommendation only
  %(prog)s --selenium-only -p 500103 -t 2 -d 4  Selenium test: 2 trays, 4 days out
  %(prog)s --batch --dry-run                 Batch MLP scan all products
  %(prog)s --check                           Quick DB + MLP health check
        """
    )

    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument('--dry-run', action='store_true',
                           help='Test MLP + conversion without placing orders (safe)')
    mode_group.add_argument('--full', action='store_true',
                           help='Full pipeline including LIVE Selenium ordering')
    mode_group.add_argument('--mlp-only', action='store_true',
                           help='Test MLP recommendation only')
    mode_group.add_argument('--selenium-only', action='store_true',
                           help='Test Selenium HUB ordering only (LIVE)')
    mode_group.add_argument('--batch', action='store_true',
                           help='Batch test multiple products')
    mode_group.add_argument('--check', action='store_true',
                           help='Quick health check (DB + MLP model)')

    parser.add_argument('-p', '--product', default='500103',
                       help='Product ID to test (default: 500103)')
    parser.add_argument('-t', '--trays', type=int, default=1,
                       help='Number of trays for selenium-only mode (default: 1)')
    parser.add_argument('-d', '--date-offset', type=int, default=4,
                       help='Date offset for selenium-only mode (default: 4)')
    parser.add_argument('-v', '--verbose', action='store_true',
                       help='Show detailed output including tracebacks')
    parser.add_argument('--products', nargs='+',
                       help='Product IDs for batch mode (omit for all)')

    args = parser.parse_args()

    print(DIVIDER)
    print("  MLP-POWERED ORDERING - Test Suite")
    print(f"  Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(DIVIDER)

    success = False

    if args.check:
        db_ok = test_database_connection(args.verbose)
        mlp_ok = test_mlp_model_load(args.verbose)
        print_header("HEALTH CHECK SUMMARY")
        print(f"  Database:  {'PASS' if db_ok else 'FAIL'}")
        print(f"  MLP Model: {'PASS' if mlp_ok else 'FAIL'}")
        success = db_ok and mlp_ok

    elif args.mlp_only:
        success = test_mlp_only(args.product, args.verbose)

    elif args.dry_run:
        success = test_dry_run(args.product, args.verbose)

    elif args.selenium_only:
        success = test_selenium_only(args.product, args.trays, args.date_offset, args.verbose)

    elif args.full:
        success = test_full_pipeline(args.product, args.verbose)

    elif args.batch:
        success = test_batch(args.products, dry_run=True, verbose=args.verbose)

    print(f"\n{DIVIDER}")
    print(f"  RESULT: {'PASS' if success else 'FAIL'}")
    print(DIVIDER)

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
