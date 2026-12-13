#!/usr/bin/env python3
"""
Baseline Service - Manages weekly/daily/on-demand baselines with product tracking
Stores to PostgreSQL: store_baselines, baseline_products, store_products, tracked_stores
"""

import sys, json, os, argparse, time
from datetime import datetime, date
import psycopg2
from psycopg2.extras import RealDictCursor, Json

from product_fo_scraper import (
    scrape_single_store, 
    scrape_all_stores, 
    get_hub_week_number, 
    ROUTE_3040_STORES
)


def get_db_connection():
    """Get PostgreSQL connection from environment"""
    database_url = os.environ.get('DEMO_DATABASE_URL')
    if not database_url:
        raise Exception("DEMO_DATABASE_URL not set")
    return psycopg2.connect(database_url)


def is_monday():
    """Check if today is Monday"""
    return date.today().weekday() == 0


def get_enabled_stores(conn):
    """Get list of stores enabled for monitoring"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    cursor.execute("""
        SELECT store_id, store_name, route_id, monitoring_interval_minutes
        FROM tracked_stores 
        WHERE is_enabled = true
        ORDER BY store_name
    """)
    return cursor.fetchall()


def enable_store(conn, store_id, store_name, route_id="7001"):
    """Add or enable a store for monitoring"""
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO tracked_stores (store_id, store_name, route_id, is_enabled)
        VALUES (%s, %s, %s, true)
        ON CONFLICT (store_id) DO UPDATE SET is_enabled = true, updated_at = now()
        RETURNING id
    """, (store_id, store_name, route_id))
    conn.commit()
    return cursor.fetchone()[0]


def disable_store(conn, store_id):
    """Disable a store from monitoring"""
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE tracked_stores SET is_enabled = false, updated_at = now()
        WHERE store_id = %s
    """, (store_id,))
    conn.commit()


def get_latest_baseline(conn, store_id, baseline_type=None):
    """Get the most recent baseline for a store"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    if baseline_type:
        cursor.execute("""
            SELECT * FROM store_baselines 
            WHERE store_id = %s AND baseline_type = %s
            ORDER BY created_at DESC LIMIT 1
        """, (store_id, baseline_type))
    else:
        cursor.execute("""
            SELECT * FROM store_baselines 
            WHERE store_id = %s
            ORDER BY created_at DESC LIMIT 1
        """, (store_id,))
    
    return cursor.fetchone()


def get_active_baseline(conn, store_id):
    """Get the active baseline for comparison (daily > on_demand > weekly)"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    today = date.today().isoformat()
    
    cursor.execute("""
        SELECT * FROM store_baselines 
        WHERE store_id = %s AND baseline_date = %s AND baseline_type = 'daily'
        ORDER BY created_at DESC LIMIT 1
    """, (store_id, today))
    baseline = cursor.fetchone()
    if baseline:
        return baseline
    
    cursor.execute("""
        SELECT * FROM store_baselines 
        WHERE store_id = %s AND baseline_type = 'on_demand'
        ORDER BY created_at DESC LIMIT 1
    """, (store_id,))
    baseline = cursor.fetchone()
    if baseline:
        return baseline
    
    cursor.execute("""
        SELECT * FROM store_baselines 
        WHERE store_id = %s AND baseline_type = 'weekly'
        ORDER BY created_at DESC LIMIT 1
    """, (store_id,))
    return cursor.fetchone()


def upsert_store_product(conn, store_id, product_code, product_name, returns_pct):
    """Insert or update a product in the store's catalog"""
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO store_products (store_id, product_code, product_name, returns_pct)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (store_id, product_code) 
        DO UPDATE SET product_name = EXCLUDED.product_name, 
                      returns_pct = EXCLUDED.returns_pct,
                      last_seen_at = now()
        RETURNING id
    """, (store_id, product_code, product_name, returns_pct))
    conn.commit()
    return cursor.fetchone()[0]


def save_baseline(conn, scrape_result, baseline_type):
    """Save a baseline record with all products to PostgreSQL"""
    cursor = conn.cursor()
    
    store_id = scrape_result["store_id"]
    store_name = scrape_result["store_name"]
    grand_totals = scrape_result.get("grand_totals", {})
    products = scrape_result.get("products", [])
    column_headers = scrape_result.get("column_headers", [])
    
    cursor.execute("""
        INSERT INTO store_baselines 
        (store_id, store_name, route_id, baseline_type, baseline_date, hub_week_number,
         column_headers, grand_totals_fo, grand_totals_week1, grand_totals_week2, total_products)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (
        store_id,
        store_name,
        "7001",
        baseline_type,
        date.today().isoformat(),
        scrape_result.get("hub_week_number", get_hub_week_number()),
        Json(column_headers),
        Json(grand_totals.get("fo_values", [])),
        grand_totals.get("week1_total", 0),
        grand_totals.get("week2_total", 0),
        len(products)
    ))
    
    baseline_id = cursor.fetchone()[0]
    
    for product in products:
        product_code = product.get("product_code", "")
        product_name = product.get("product_name", "Unknown")
        returns_pct = product.get("returns_pct", "")
        
        cursor.execute("""
            INSERT INTO store_products (store_id, product_code, product_name, returns_pct)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT ON CONSTRAINT store_products_store_id_product_code_key
            DO UPDATE SET product_name = EXCLUDED.product_name, 
                          returns_pct = EXCLUDED.returns_pct,
                          last_seen_at = now()
        """, (store_id, product_code, product_name, returns_pct))
        
        fo_values = product.get("fo_values", [])
        so_values = product.get("so_values", [])
        adj_values = product.get("adj_values", [])
        status_values = product.get("status_values", [])
        
        cursor.execute("""
            INSERT INTO baseline_products 
            (baseline_id, store_id, product_code, product_name, returns_pct,
             fo_values, so_values, adj_values, status_values, week1_total, week2_total)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            baseline_id,
            store_id,
            product_code,
            product_name,
            returns_pct,
            Json(fo_values),
            Json(so_values),
            Json(adj_values),
            Json(status_values),
            product.get("week1_total", 0),
            product.get("week2_total", 0)
        ))
    
    cursor.execute("""
        UPDATE tracked_stores SET last_baseline_at = now(), updated_at = now()
        WHERE store_id = %s
    """, (store_id,))
    
    conn.commit()
    return baseline_id


def parse_json_field(value):
    """Parse JSON field from psycopg2 (handles memoryview, bytes, str, dict, list)"""
    if value is None:
        return []
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, memoryview):
        value = bytes(value).decode('utf-8')
    if isinstance(value, bytes):
        value = value.decode('utf-8')
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return []
    return []


def compare_grand_totals(current_fo, baseline_fo, current_headers, baseline_headers=None):
    """Compare grand totals using date headers as keys, not positions.

    If baseline_headers is provided and differs from current_headers,
    uses date-keyed comparison to avoid false diffs from pagination shifts.
    """
    changes = []

    # Fast path: headers match or no baseline headers
    if baseline_headers is None or current_headers == baseline_headers:
        headers = current_headers
        for i, (curr, base) in enumerate(zip(current_fo, baseline_fo)):
            if curr != base:
                header = headers[i] if i < len(headers) else f"col_{i}"
                delta = curr - base
                changes.append({
                    "column_index": i,
                    "column_header": header,
                    "field": "fo",
                    "baseline_value": base,
                    "snapshot_value": curr,
                    "delta": delta
                })
        return changes

    # Date-keyed comparison
    baseline_by_header = {}
    for i, val in enumerate(baseline_fo):
        if i < len(baseline_headers):
            baseline_by_header[baseline_headers[i]] = val

    current_by_header = {}
    for i, val in enumerate(current_fo):
        if i < len(current_headers):
            current_by_header[current_headers[i]] = val

    for header in current_by_header:
        if header in baseline_by_header:
            curr_val = current_by_header[header]
            base_val = baseline_by_header[header]
            if curr_val != base_val:
                delta = curr_val - base_val
                changes.append({
                    "column_index": current_headers.index(header) if header in current_headers else -1,
                    "column_header": header,
                    "field": "fo",
                    "baseline_value": base_val,
                    "snapshot_value": curr_val,
                    "delta": delta
                })

    return changes


def log_progress(msg, level="INFO"):
    """Print structured progress line to stderr for orchestrator log streaming"""
    timestamp = datetime.now().strftime('%H:%M:%S')
    print(f"[{timestamp}] [BASELINE] {msg}", file=sys.stderr, flush=True)


def generate_baseline(hash_token, baseline_type, store_ids=None, headless=True, extend_weeks=True):
    """Generate and save baseline(s) for specified or all enabled stores"""
    conn = get_db_connection()
    
    try:
        results = {
            "success": True,
            "baseline_type": baseline_type,
            "stores": [],
            "total_stores": 0,
            "successful": 0,
            "failed": 0
        }
        
        if store_ids:
            if isinstance(store_ids, str):
                store_ids = [store_ids]
            stores_to_scrape = [s for s in ROUTE_3040_STORES if s["store_id"] in store_ids]
        else:
            enabled = get_enabled_stores(conn)
            if enabled:
                enabled_ids = [s["store_id"] for s in enabled]
                stores_to_scrape = [s for s in ROUTE_3040_STORES if s["store_id"] in enabled_ids]
            else:
                stores_to_scrape = ROUTE_3040_STORES
        
        total = len(stores_to_scrape)
        results["total_stores"] = total
        
        log_progress("=" * 55)
        log_progress(f"{baseline_type.upper()} BASELINE - {total} stores queued")
        log_progress(f"Date: {date.today().isoformat()} | Extended: {extend_weeks}")
        log_progress("=" * 55)
        
        overall_start = time.time()
        
        for idx, store in enumerate(stores_to_scrape, 1):
            store_id = store["store_id"]
            store_name = store["store_name"]
            
            log_progress(f"Store {idx}/{total}: {store_name} ({store_id})")
            store_start = time.time()
            
            try:
                scrape_result = scrape_single_store(hash_token, store_id, headless=headless, extend_weeks=extend_weeks)
                
                store_elapsed = time.time() - store_start
                
                if scrape_result["success"]:
                    product_count = scrape_result.get("total_products", 0)
                    pages = scrape_result.get("pages_scraped", 0)
                    gt = scrape_result.get("grand_totals", {})
                    w1 = gt.get("week1_total", 0)
                    w2 = gt.get("week2_total", 0)
                    headers = scrape_result.get("column_headers", [])
                    daily_count = sum(1 for h in headers if "Week" not in h)
                    
                    log_progress(f"  Scraped: {product_count} products | {pages} pages | {daily_count} days | {store_elapsed:.1f}s")
                    log_progress(f"  Grand Totals: Week1 FO={w1} | Week2 FO={w2}")
                    
                    baseline_id = save_baseline(conn, scrape_result, baseline_type)
                    log_progress(f"  Saved baseline ID: {baseline_id}")
                    
                    results["stores"].append({
                        "store_id": store_id,
                        "store_name": store_name,
                        "success": True,
                        "baseline_id": baseline_id,
                        "total_products": product_count,
                        "grand_totals_week1": w1,
                        "grand_totals_week2": w2
                    })
                    results["successful"] += 1
                else:
                    error = scrape_result.get("error", "Unknown error")
                    log_progress(f"  FAILED: {error} ({store_elapsed:.1f}s)")
                    results["stores"].append({
                        "store_id": store_id,
                        "store_name": store_name,
                        "success": False,
                        "error": error
                    })
                    results["failed"] += 1
                    
            except Exception as e:
                store_elapsed = time.time() - store_start
                log_progress(f"  ERROR: {e} ({store_elapsed:.1f}s)")
                results["stores"].append({
                    "store_id": store_id,
                    "store_name": store_name,
                    "success": False,
                    "error": str(e)
                })
                results["failed"] += 1
        
        overall_elapsed = time.time() - overall_start
        log_progress("=" * 55)
        log_progress(f"BASELINE COMPLETE: {results['successful']}/{total} OK, {results['failed']} failed | {overall_elapsed:.1f}s total")
        log_progress("=" * 55)
        
        return results
        
    finally:
        conn.close()


def auto_baseline(hash_token, store_ids=None, headless=True, extend_weeks=True):
    """Automatic baseline: Weekly on Monday, Daily otherwise"""
    if is_monday():
        print("Monday detected - generating WEEKLY baseline", file=sys.stderr)
        return generate_baseline(hash_token, "weekly", store_ids, headless, extend_weeks=extend_weeks)
    else:
        print("Generating DAILY baseline", file=sys.stderr)
        return generate_baseline(hash_token, "daily", store_ids, headless, extend_weeks=extend_weeks)


def list_stores(conn):
    """List all stores with their tracking status"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    cursor.execute("""
        SELECT ts.store_id, ts.store_name, ts.is_enabled, ts.last_scraped_at, ts.last_baseline_at,
               (SELECT COUNT(*) FROM store_baselines sb WHERE sb.store_id = ts.store_id) as baseline_count,
               (SELECT COUNT(*) FROM store_snapshots ss WHERE ss.store_id = ts.store_id) as snapshot_count
        FROM tracked_stores ts
        ORDER BY ts.store_name
    """)
    tracked = {s["store_id"]: s for s in cursor.fetchall()}
    
    result = []
    for store in ROUTE_3040_STORES:
        store_id = store["store_id"]
        tracked_info = tracked.get(store_id)
        
        result.append({
            "store_id": store_id,
            "store_name": store["store_name"],
            "is_tracked": store_id in tracked,
            "is_enabled": tracked_info["is_enabled"] if tracked_info else False,
            "baseline_count": tracked_info["baseline_count"] if tracked_info else 0,
            "snapshot_count": tracked_info["snapshot_count"] if tracked_info else 0,
            "last_baseline_at": str(tracked_info["last_baseline_at"]) if tracked_info and tracked_info["last_baseline_at"] else None,
            "last_scraped_at": str(tracked_info["last_scraped_at"]) if tracked_info and tracked_info["last_scraped_at"] else None
        })
    
    return result


def enable_stores_bulk(conn, store_ids):
    """Enable multiple stores for monitoring"""
    enabled = []
    for store_id in store_ids:
        store = next((s for s in ROUTE_3040_STORES if s["store_id"] == store_id), None)
        if store:
            enable_store(conn, store_id, store["store_name"])
            enabled.append({"store_id": store_id, "store_name": store["store_name"]})
    return enabled


def main():
    parser = argparse.ArgumentParser(description='Baseline Service for Multi-Store Monitoring')
    parser.add_argument('--hash', help='Hub hash token (required for scraping)')
    parser.add_argument('--mode', required=True, 
                        choices=['baseline', 'auto', 'list-stores', 'enable-stores', 'disable-stores'],
                        help='Operation mode')
    parser.add_argument('--baseline-type', choices=['weekly', 'daily', 'on_demand'],
                        default='on_demand', help='Baseline type')
    parser.add_argument('--store-ids', help='Comma-separated store IDs')
    parser.add_argument('--all-stores', action='store_true', help='Target all 34 stores')
    parser.add_argument('--no-headless', action='store_true', help='Visible browser')
    
    args = parser.parse_args()
    headless = not args.no_headless
    store_ids = args.store_ids.split(',') if args.store_ids else None
    
    if args.mode == 'list-stores':
        conn = get_db_connection()
        try:
            result = list_stores(conn)
            print(json.dumps(result, indent=2))
        finally:
            conn.close()
        return
    
    if args.mode == 'enable-stores':
        if not store_ids and not args.all_stores:
            print("Error: --store-ids or --all-stores required", file=sys.stderr)
            sys.exit(1)
        
        conn = get_db_connection()
        try:
            if args.all_stores:
                store_ids = [s["store_id"] for s in ROUTE_3040_STORES]
            enabled = enable_stores_bulk(conn, store_ids)
            print(json.dumps({"enabled": enabled, "count": len(enabled)}))
        finally:
            conn.close()
        return
    
    if args.mode == 'disable-stores':
        if not store_ids:
            print("Error: --store-ids required", file=sys.stderr)
            sys.exit(1)
        
        conn = get_db_connection()
        try:
            for sid in store_ids:
                disable_store(conn, sid)
            print(json.dumps({"disabled": store_ids}))
        finally:
            conn.close()
        return
    
    if not args.hash:
        print("Error: --hash required for baseline/auto modes", file=sys.stderr)
        sys.exit(1)
    
    if args.mode == 'baseline':
        result = generate_baseline(args.hash, args.baseline_type, store_ids, headless)
        print(json.dumps(result, indent=2))
    elif args.mode == 'auto':
        result = auto_baseline(args.hash, store_ids, headless)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
