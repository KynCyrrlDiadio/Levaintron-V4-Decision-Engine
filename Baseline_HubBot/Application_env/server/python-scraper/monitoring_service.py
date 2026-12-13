#!/usr/bin/env python3
"""
Monitoring Service - Hourly scrapes with baseline comparison and change detection
Compares to active baseline (daily > on_demand > weekly) and records diffs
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
          AND baseline_date >= (CURRENT_DATE - INTERVAL '7 days')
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


def get_baseline_products(conn, baseline_id):
    """Get all products from a baseline"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    cursor.execute("""
        SELECT * FROM baseline_products WHERE baseline_id = %s
    """, (baseline_id,))
    return {p["product_code"]: p for p in cursor.fetchall()}


def parse_json_field(value):
    """Parse JSON field from psycopg2"""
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


def compare_arrays(current, baseline, current_headers, baseline_headers=None):
    """Compare two arrays using date headers as keys, not positions.

    If baseline_headers is provided, matches columns by date header to avoid
    false diffs when the HUB grid has paginated to a different week view.
    Falls back to position-based comparison when headers match or are missing.
    """
    diffs = []
    current = current or []
    baseline = baseline or []

    # If no separate baseline headers, or headers match exactly, use position-based (fast path)
    if baseline_headers is None or current_headers == baseline_headers:
        headers = current_headers
        max_len = max(len(current), len(baseline))
        for i in range(max_len):
            curr_val = current[i] if i < len(current) else 0
            base_val = baseline[i] if i < len(baseline) else 0
            if curr_val != base_val:
                header = headers[i] if i < len(headers) else f"col_{i}"
                diffs.append({
                    "column_index": i,
                    "column_header": header,
                    "baseline_value": base_val,
                    "snapshot_value": curr_val,
                    "delta": curr_val - base_val
                })
        return diffs

    # Date-keyed comparison: match by header name across different page views
    baseline_by_header = {}
    for i, val in enumerate(baseline):
        if i < len(baseline_headers):
            baseline_by_header[baseline_headers[i]] = val

    current_by_header = {}
    for i, val in enumerate(current):
        if i < len(current_headers):
            current_by_header[current_headers[i]] = val

    # Compare only dates that exist in both snapshots
    all_headers = []
    seen = set()
    for h in current_headers:
        if h not in seen:
            all_headers.append(h)
            seen.add(h)
    for h in baseline_headers:
        if h not in seen:
            all_headers.append(h)
            seen.add(h)

    for header in all_headers:
        curr_val = current_by_header.get(header)
        base_val = baseline_by_header.get(header)

        # Skip headers that only exist in one snapshot (new/expired dates)
        if curr_val is None or base_val is None:
            continue

        if curr_val != base_val:
            diffs.append({
                "column_index": current_headers.index(header) if header in current_headers else -1,
                "column_header": header,
                "baseline_value": base_val,
                "snapshot_value": curr_val,
                "delta": curr_val - base_val
            })

    return diffs


def save_snapshot(conn, scrape_result, baseline, changes, change_count):
    """Save snapshot and all products to PostgreSQL"""
    cursor = conn.cursor()
    
    store_id = scrape_result["store_id"]
    store_name = scrape_result["store_name"]
    grand_totals = scrape_result.get("grand_totals", {})
    products = scrape_result.get("products", [])
    column_headers = scrape_result.get("column_headers", [])
    
    baseline_id = baseline["id"] if baseline else None
    baseline_type = baseline["baseline_type"] if baseline else None
    has_changes = change_count > 0
    
    change_summary = None
    if has_changes:
        summaries = []
        gt_changes = [c for c in changes if c.get("diff_type") == "grand_totals"]
        product_changes = [c for c in changes if c.get("diff_type") == "product"]
        
        if gt_changes:
            summaries.append(f"Grand Totals: {len(gt_changes)} changes")
        if product_changes:
            unique_products = len(set(c.get("product_code") for c in product_changes))
            summaries.append(f"Products: {unique_products} items with changes")
        
        change_summary = "; ".join(summaries)
    
    cursor.execute("""
        INSERT INTO store_snapshots 
        (store_id, store_name, route_id, hub_week_number, column_headers,
         grand_totals_fo, grand_totals_week1, grand_totals_week2, total_products,
         compared_to_baseline_id, compared_to_baseline_type, has_changes, change_count, change_summary)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (
        store_id,
        store_name,
        "7001",
        scrape_result.get("hub_week_number", get_hub_week_number()),
        Json(column_headers),
        Json(grand_totals.get("fo_values", [])),
        grand_totals.get("week1_total", 0),
        grand_totals.get("week2_total", 0),
        len(products),
        baseline_id,
        baseline_type,
        has_changes,
        change_count,
        change_summary
    ))
    
    snapshot_id = cursor.fetchone()[0]
    
    for product in products:
        cursor.execute("""
            INSERT INTO snapshot_products 
            (snapshot_id, store_id, product_code, product_name, returns_pct,
             fo_values, so_values, adj_values, status_values, week1_total, week2_total)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            snapshot_id,
            store_id,
            product.get("product_code", ""),
            product.get("product_name", "Unknown"),
            product.get("returns_pct", ""),
            Json(product.get("fo_values", [])),
            Json(product.get("so_values", [])),
            Json(product.get("adj_values", [])),
            Json(product.get("status_values", [])),
            product.get("week1_total", 0),
            product.get("week2_total", 0)
        ))
    
    for change in changes:
        cursor.execute("""
            INSERT INTO snapshot_diffs 
            (snapshot_id, baseline_id, store_id, diff_type, product_code, product_name,
             column_index, column_header, field_changed, baseline_value, snapshot_value, value_delta)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            snapshot_id,
            baseline_id,
            store_id,
            change.get("diff_type", "unknown"),
            change.get("product_code"),
            change.get("product_name"),
            change.get("column_index", 0),
            change.get("column_header", ""),
            change.get("field_changed", "fo"),
            change.get("baseline_value", 0),
            change.get("snapshot_value", 0),
            change.get("delta", 0)
        ))
    
    cursor.execute("""
        UPDATE tracked_stores SET last_scraped_at = now(), updated_at = now()
        WHERE store_id = %s
    """, (store_id,))
    
    conn.commit()
    return snapshot_id


def log_progress(msg):
    """Print structured progress line to stderr for orchestrator log streaming"""
    timestamp = datetime.now().strftime('%H:%M:%S')
    print(f"[{timestamp}] [MONITOR] {msg}", file=sys.stderr, flush=True)


def run_monitoring(hash_token, store_ids=None, headless=True, extend_weeks=True):
    """Run monitoring scrape for enabled stores, compare to baselines"""
    conn = get_db_connection()
    
    try:
        results = {
            "success": True,
            "scraped_at": datetime.now().isoformat(),
            "stores": [],
            "total_stores": 0,
            "stores_with_changes": 0,
            "total_changes": 0
        }
        
        if store_ids:
            if isinstance(store_ids, str):
                store_ids = [store_ids]
            stores_to_monitor = [{"store_id": sid, "store_name": next((s["store_name"] for s in ROUTE_3040_STORES if s["store_id"] == sid), "Unknown")} for sid in store_ids]
        else:
            stores_to_monitor = get_enabled_stores(conn)
            if not stores_to_monitor:
                log_progress("No enabled stores found. Use --mode enable-stores first.")
                results["success"] = False
                results["error"] = "No enabled stores"
                return results
        
        total = len(stores_to_monitor)
        results["total_stores"] = total
        
        log_progress("=" * 55)
        log_progress(f"MONITORING RUN - {total} stores queued")
        log_progress(f"Date: {date.today().isoformat()} | Time: {datetime.now().strftime('%H:%M:%S')}")
        log_progress("=" * 55)
        
        overall_start = time.time()
        
        def monitor_single_store(store_info, store_idx=0, total_stores=0, is_retry=False):
            """Monitor a single store and return result dict"""
            store_id = store_info["store_id"]
            store_name = store_info["store_name"]
            prefix = "RETRY" if is_retry else f"Store {store_idx}/{total_stores}"
            
            log_progress(f"{prefix}: {store_name} ({store_id})")
            store_start = time.time()
            
            try:
                scrape_result = scrape_single_store(hash_token, store_id, headless=headless, extend_weeks=extend_weeks)
                store_elapsed = time.time() - store_start
                
                if not scrape_result["success"]:
                    error = scrape_result.get("error", "Scrape failed")
                    log_progress(f"  FAILED: {error} ({store_elapsed:.1f}s)")
                    return {
                        "store_id": store_id,
                        "store_name": store_name,
                        "success": False,
                        "error": error
                    }
                
                product_count = len(scrape_result.get("products", []))
                pages = scrape_result.get("pages_scraped", 0)
                gt = scrape_result.get("grand_totals", {})
                w1 = gt.get("week1_total", 0)
                w2 = gt.get("week2_total", 0)
                headers = scrape_result.get("column_headers", [])
                daily_count = sum(1 for h in headers if "Week" not in h)
                
                log_progress(f"  Scraped: {product_count} products | {pages} pages | {daily_count} days | {store_elapsed:.1f}s")
                log_progress(f"  Grand Totals: Week1 FO={w1} | Week2 FO={w2}")
                
                baseline = get_active_baseline(conn, store_id)
                
                all_changes = []
                
                if baseline:
                    bl_type = baseline["baseline_type"]
                    bl_date = baseline.get("baseline_date", "?")
                    baseline_headers = parse_json_field(baseline.get("column_headers", []))
                    log_progress(f"  Comparing to {bl_type} baseline ({bl_date})")

                    if baseline_headers and headers and baseline_headers != headers:
                        log_progress(f"  >> Headers differ (baseline={len(baseline_headers)} cols, current={len(headers)} cols) — using date-keyed comparison")

                    baseline_gt_fo = parse_json_field(baseline.get("grand_totals_fo", []))
                    current_gt_fo = scrape_result.get("grand_totals", {}).get("fo_values", [])

                    gt_diffs = compare_arrays(current_gt_fo, baseline_gt_fo, headers, baseline_headers)
                    for diff in gt_diffs:
                        diff["diff_type"] = "grand_totals"
                        diff["field_changed"] = "fo"
                        all_changes.append(diff)

                    baseline_products = get_baseline_products(conn, baseline["id"])

                    for product in scrape_result.get("products", []):
                        product_code = product.get("product_code", "")
                        baseline_product = baseline_products.get(product_code)

                        if baseline_product:
                            baseline_fo = parse_json_field(baseline_product.get("fo_values", []))
                            current_fo = product.get("fo_values", [])

                            fo_diffs = compare_arrays(current_fo, baseline_fo, headers, baseline_headers)
                            for diff in fo_diffs:
                                diff["diff_type"] = "product"
                                diff["product_code"] = product_code
                                diff["product_name"] = product.get("product_name", "Unknown")
                                diff["field_changed"] = "fo"
                                all_changes.append(diff)
                    
                    if all_changes:
                        gt_changes = [c for c in all_changes if c.get("diff_type") == "grand_totals"]
                        prod_changes = [c for c in all_changes if c.get("diff_type") == "product"]
                        unique_products = len(set(c.get("product_code") for c in prod_changes))
                        
                        log_progress(f"  >> {len(all_changes)} CHANGES DETECTED ({len(gt_changes)} grand total, {len(prod_changes)} product across {unique_products} items)")
                        
                        for c in gt_changes[:5]:
                            delta = c.get("delta", 0)
                            delta_str = f"+{delta}" if delta > 0 else str(delta)
                            log_progress(f"     GT [{c['column_header']}] {c['baseline_value']} -> {c['snapshot_value']} ({delta_str})")
                        
                        shown_products = set()
                        for c in prod_changes:
                            pcode = c.get("product_code", "")
                            if pcode not in shown_products and len(shown_products) < 5:
                                shown_products.add(pcode)
                                delta = c.get("delta", 0)
                                delta_str = f"+{delta}" if delta > 0 else str(delta)
                                log_progress(f"     {c['product_name'][:35]} [{c['column_header']}] {c['baseline_value']} -> {c['snapshot_value']} ({delta_str})")
                        
                        if unique_products > 5:
                            log_progress(f"     ... and {unique_products - 5} more products with changes")
                    else:
                        log_progress(f"  >> NO CHANGES")
                else:
                    log_progress(f"  No baseline found - snapshot saved without comparison")
                
                snapshot_id = save_snapshot(conn, scrape_result, baseline, all_changes, len(all_changes))
                log_progress(f"  Snapshot saved (ID: {snapshot_id})")
                
                store_result = {
                    "store_id": store_id,
                    "store_name": store_name,
                    "success": True,
                    "snapshot_id": snapshot_id,
                    "compared_to_baseline_id": baseline["id"] if baseline else None,
                    "compared_to_baseline_type": baseline["baseline_type"] if baseline else None,
                    "has_changes": len(all_changes) > 0,
                    "change_count": len(all_changes),
                    "grand_totals_week1": w1,
                    "grand_totals_week2": w2,
                    "total_products": product_count
                }
                
                if all_changes:
                    gt_changes = [c for c in all_changes if c.get("diff_type") == "grand_totals"]
                    if gt_changes:
                        store_result["grand_totals_changes"] = gt_changes[:5]
                
                return store_result
                
            except Exception as e:
                store_elapsed = time.time() - store_start
                log_progress(f"  ERROR: {e} ({store_elapsed:.1f}s)")
                return {
                    "store_id": store_id,
                    "store_name": store_name,
                    "success": False,
                    "error": str(e)
                }
        
        log_progress(f"--- PASS 1: Monitoring {total} stores ---")
        for idx, store_info in enumerate(stores_to_monitor, 1):
            result = monitor_single_store(store_info, store_idx=idx, total_stores=total)
            results["stores"].append(result)
            if result["success"] and result.get("change_count", 0) > 0:
                results["stores_with_changes"] += 1
                results["total_changes"] += result["change_count"]
        
        failed_stores = [
            {"store_id": r["store_id"], "store_name": r["store_name"]}
            for r in results["stores"] if not r["success"]
        ]
        
        if failed_stores:
            log_progress(f"--- PASS 2: Retrying {len(failed_stores)} failed stores (10s cooldown) ---")
            time.sleep(10)
            
            for store_info in failed_stores:
                retry_result = monitor_single_store(store_info, is_retry=True)
                
                for i, r in enumerate(results["stores"]):
                    if r["store_id"] == store_info["store_id"]:
                        if retry_result["success"]:
                            results["stores"][i] = retry_result
                            if retry_result.get("change_count", 0) > 0:
                                results["stores_with_changes"] += 1
                                results["total_changes"] += retry_result["change_count"]
                        else:
                            results["stores"][i]["retry_attempted"] = True
                        break
        
        overall_elapsed = time.time() - overall_start
        final_failed = sum(1 for r in results["stores"] if not r["success"])
        final_ok = total - final_failed
        
        log_progress("=" * 55)
        log_progress(f"MONITORING COMPLETE: {final_ok}/{total} OK, {final_failed} failed | {overall_elapsed:.1f}s total")
        if results["total_changes"] > 0:
            log_progress(f"CHANGES: {results['total_changes']} changes across {results['stores_with_changes']} stores")
        else:
            log_progress(f"NO CHANGES detected across all stores")
        log_progress("=" * 55)
        
        return results
        
    finally:
        conn.close()


def get_recent_changes(conn, store_id=None, hours=24):
    """Get recent changes from snapshot_diffs"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    if store_id:
        cursor.execute("""
            SELECT sd.*, ss.scraped_at
            FROM snapshot_diffs sd
            JOIN store_snapshots ss ON sd.snapshot_id = ss.id
            WHERE sd.store_id = %s AND sd.detected_at > now() - interval '%s hours'
            ORDER BY sd.detected_at DESC
            LIMIT 100
        """, (store_id, hours))
    else:
        cursor.execute("""
            SELECT sd.*, ss.scraped_at
            FROM snapshot_diffs sd
            JOIN store_snapshots ss ON sd.snapshot_id = ss.id
            WHERE sd.detected_at > now() - interval '%s hours'
            ORDER BY sd.detected_at DESC
            LIMIT 100
        """, (hours,))
    
    return cursor.fetchall()


def main():
    parser = argparse.ArgumentParser(description='Monitoring Service for Multi-Store Monitoring')
    parser.add_argument('--hash', help='Hub hash token (required for monitoring)')
    parser.add_argument('--mode', required=True, 
                        choices=['monitor', 'recent-changes'],
                        help='Operation mode')
    parser.add_argument('--store-ids', help='Comma-separated store IDs (omit for all enabled)')
    parser.add_argument('--hours', type=int, default=24, help='Hours to look back for recent-changes')
    parser.add_argument('--no-headless', action='store_true', help='Visible browser')
    
    args = parser.parse_args()
    headless = not args.no_headless
    store_ids = args.store_ids.split(',') if args.store_ids else None
    
    if args.mode == 'recent-changes':
        conn = get_db_connection()
        try:
            store_id = store_ids[0] if store_ids else None
            changes = get_recent_changes(conn, store_id, args.hours)
            
            result = []
            for c in changes:
                result.append({
                    "store_id": c["store_id"],
                    "diff_type": c["diff_type"],
                    "product_code": c["product_code"],
                    "product_name": c["product_name"],
                    "column_header": c["column_header"],
                    "field_changed": c["field_changed"],
                    "baseline_value": c["baseline_value"],
                    "snapshot_value": c["snapshot_value"],
                    "delta": c["value_delta"],
                    "detected_at": str(c["detected_at"])
                })
            
            print(json.dumps(result, indent=2))
        finally:
            conn.close()
        return
    
    if not args.hash:
        print("Error: --hash required for monitoring", file=sys.stderr)
        sys.exit(1)
    
    if args.mode == 'monitor':
        result = run_monitoring(args.hash, store_ids, headless)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
