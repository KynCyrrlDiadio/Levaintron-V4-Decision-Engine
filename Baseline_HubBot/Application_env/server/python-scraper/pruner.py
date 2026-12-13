#!/usr/bin/env python3
"""
Data Pruner - Cleans up old snapshots based on retention policies
BASELINES ARE KEPT FOREVER (per user requirement)

Run daily via cron: 0 3 * * * python3 pruner.py
"""

import sys, os, argparse, json
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor

SNAPSHOT_RETENTION_DAYS = int(os.environ.get('SNAPSHOT_RETENTION_DAYS', 90))
EVENT_RETENTION_DAYS = int(os.environ.get('EVENT_RETENTION_DAYS', 180))
DIFF_RETENTION_DAYS = int(os.environ.get('DIFF_RETENTION_DAYS', 180))


def get_db_connection():
    database_url = os.environ.get('DEMO_DATABASE_URL')
    if not database_url:
        raise Exception("DEMO_DATABASE_URL not set")
    return psycopg2.connect(database_url)


def get_storage_stats(conn):
    """Get current storage statistics for all tables"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    stats = {}
    
    cursor.execute("SELECT COUNT(*) as count FROM tracked_stores WHERE is_enabled = true")
    stats["enabled_stores"] = cursor.fetchone()["count"]
    
    cursor.execute("SELECT COUNT(*) as count FROM store_products")
    stats["store_products"] = cursor.fetchone()["count"]
    
    cursor.execute("""
        SELECT 
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE baseline_type = 'weekly') as weekly,
            COUNT(*) FILTER (WHERE baseline_type = 'daily') as daily,
            COUNT(*) FILTER (WHERE baseline_type = 'on_demand') as on_demand
        FROM store_baselines
    """)
    bl = cursor.fetchone()
    stats["store_baselines"] = {
        "total": bl["total"],
        "weekly": bl["weekly"],
        "daily": bl["daily"],
        "on_demand": bl["on_demand"]
    }
    
    cursor.execute("SELECT COUNT(*) as count FROM baseline_products")
    stats["baseline_products"] = cursor.fetchone()["count"]
    
    cursor.execute("""
        SELECT 
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE has_changes = true) as with_changes,
            MIN(scraped_at) as oldest,
            MAX(scraped_at) as newest
        FROM store_snapshots
    """)
    ss = cursor.fetchone()
    stats["store_snapshots"] = {
        "total": ss["total"],
        "with_changes": ss["with_changes"],
        "oldest": str(ss["oldest"]) if ss["oldest"] else None,
        "newest": str(ss["newest"]) if ss["newest"] else None
    }
    
    cursor.execute("SELECT COUNT(*) as count FROM snapshot_products")
    stats["snapshot_products"] = cursor.fetchone()["count"]
    
    cursor.execute("SELECT COUNT(*) as count FROM snapshot_diffs")
    stats["snapshot_diffs"] = cursor.fetchone()["count"]
    
    cursor.execute("""
        SELECT 
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE changes_detected = true) as with_changes
        FROM grand_totals_snapshots
    """)
    gts = cursor.fetchone()
    stats["grand_totals_snapshots"] = {
        "total": gts["total"],
        "with_changes": gts["with_changes"]
    }
    
    cursor.execute("SELECT COUNT(*) as count FROM grand_totals_baselines")
    stats["grand_totals_baselines"] = cursor.fetchone()["count"]
    
    return stats


def prune_store_snapshots(conn, dry_run=False):
    """Prune old store_snapshots and their products"""
    cursor = conn.cursor()
    
    snapshot_cutoff = datetime.now() - timedelta(days=SNAPSHOT_RETENTION_DAYS)
    event_cutoff = datetime.now() - timedelta(days=EVENT_RETENTION_DAYS)
    
    cursor.execute("""
        SELECT 
            COUNT(*) FILTER (WHERE has_changes = false AND scraped_at < %s) as non_event_count,
            COUNT(*) FILTER (WHERE has_changes = true AND scraped_at < %s) as event_count
        FROM store_snapshots
    """, (snapshot_cutoff, event_cutoff))
    
    counts = cursor.fetchone()
    non_event_count = counts[0] or 0
    event_count = counts[1] or 0
    
    print(f"Store snapshots to prune:", file=sys.stderr)
    print(f"  Non-event (>{SNAPSHOT_RETENTION_DAYS} days): {non_event_count}", file=sys.stderr)
    print(f"  Event (>{EVENT_RETENTION_DAYS} days): {event_count}", file=sys.stderr)
    
    if dry_run:
        return {"non_event": non_event_count, "event": event_count, "dry_run": True}
    
    cursor.execute("""
        SELECT id FROM store_snapshots 
        WHERE (has_changes = false AND scraped_at < %s)
           OR (has_changes = true AND scraped_at < %s)
    """, (snapshot_cutoff, event_cutoff))
    snapshot_ids = [r[0] for r in cursor.fetchall()]
    
    if snapshot_ids:
        cursor.execute("DELETE FROM snapshot_products WHERE snapshot_id = ANY(%s)", (snapshot_ids,))
        products_deleted = cursor.rowcount
        
        cursor.execute("DELETE FROM store_snapshots WHERE id = ANY(%s)", (snapshot_ids,))
        snapshots_deleted = cursor.rowcount
    else:
        products_deleted = 0
        snapshots_deleted = 0
    
    conn.commit()
    return {"snapshots_deleted": snapshots_deleted, "products_deleted": products_deleted}


def prune_snapshot_diffs(conn, dry_run=False):
    """Prune old snapshot_diffs"""
    cursor = conn.cursor()
    
    diff_cutoff = datetime.now() - timedelta(days=DIFF_RETENTION_DAYS)
    
    cursor.execute("SELECT COUNT(*) FROM snapshot_diffs WHERE detected_at < %s", (diff_cutoff,))
    diff_count = cursor.fetchone()[0] or 0
    
    print(f"Snapshot diffs to prune (>{DIFF_RETENTION_DAYS} days): {diff_count}", file=sys.stderr)
    
    if dry_run:
        return {"count": diff_count, "dry_run": True}
    
    cursor.execute("DELETE FROM snapshot_diffs WHERE detected_at < %s", (diff_cutoff,))
    deleted = cursor.rowcount
    
    conn.commit()
    return {"deleted": deleted}


def prune_grand_totals_snapshots(conn, dry_run=False):
    """Prune old grand_totals_snapshots (legacy table)"""
    cursor = conn.cursor()
    
    snapshot_cutoff = datetime.now() - timedelta(days=SNAPSHOT_RETENTION_DAYS)
    event_cutoff = datetime.now() - timedelta(days=EVENT_RETENTION_DAYS)
    
    cursor.execute("""
        SELECT 
            COUNT(*) FILTER (WHERE changes_detected = false AND scraped_at < %s) as non_event_count,
            COUNT(*) FILTER (WHERE changes_detected = true AND scraped_at < %s) as event_count
        FROM grand_totals_snapshots
    """, (snapshot_cutoff, event_cutoff))
    
    counts = cursor.fetchone()
    non_event_count = counts[0] or 0
    event_count = counts[1] or 0
    
    print(f"Grand totals snapshots to prune:", file=sys.stderr)
    print(f"  Non-event (>{SNAPSHOT_RETENTION_DAYS} days): {non_event_count}", file=sys.stderr)
    print(f"  Event (>{EVENT_RETENTION_DAYS} days): {event_count}", file=sys.stderr)
    
    if dry_run:
        return {"non_event": non_event_count, "event": event_count, "dry_run": True}
    
    cursor.execute("""
        DELETE FROM grand_totals_snapshots 
        WHERE (changes_detected = false AND scraped_at < %s)
           OR (changes_detected = true AND scraped_at < %s)
    """, (snapshot_cutoff, event_cutoff))
    deleted = cursor.rowcount
    
    conn.commit()
    return {"deleted": deleted}


def main():
    parser = argparse.ArgumentParser(description='Prune old snapshots (baselines kept forever)')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be deleted')
    parser.add_argument('--stats-only', action='store_true', help='Only show storage stats')
    parser.add_argument('--snapshots-only', action='store_true', help='Only prune snapshots')
    parser.add_argument('--diffs-only', action='store_true', help='Only prune diffs')
    
    args = parser.parse_args()
    conn = None
    
    try:
        conn = get_db_connection()
        
        print(f"\n[{datetime.now().isoformat()}] Pruner started", file=sys.stderr)
        print(f"Retention: snapshots={SNAPSHOT_RETENTION_DAYS}d, events={EVENT_RETENTION_DAYS}d, diffs={DIFF_RETENTION_DAYS}d", file=sys.stderr)
        print("NOTE: All baselines are kept FOREVER", file=sys.stderr)
        
        stats = get_storage_stats(conn)
        print(f"\n=== Current Storage ===", file=sys.stderr)
        print(f"Enabled Stores:        {stats['enabled_stores']}", file=sys.stderr)
        print(f"Store Products:        {stats['store_products']}", file=sys.stderr)
        print(f"Store Baselines:       {stats['store_baselines']['total']} (w:{stats['store_baselines']['weekly']}, d:{stats['store_baselines']['daily']}, od:{stats['store_baselines']['on_demand']}) [KEPT FOREVER]", file=sys.stderr)
        print(f"Baseline Products:     {stats['baseline_products']} [KEPT FOREVER]", file=sys.stderr)
        print(f"Store Snapshots:       {stats['store_snapshots']['total']} ({stats['store_snapshots']['with_changes']} with changes)", file=sys.stderr)
        print(f"Snapshot Products:     {stats['snapshot_products']}", file=sys.stderr)
        print(f"Snapshot Diffs:        {stats['snapshot_diffs']}", file=sys.stderr)
        print(f"GT Snapshots (legacy): {stats['grand_totals_snapshots']['total']}", file=sys.stderr)
        print(f"GT Baselines (legacy): {stats['grand_totals_baselines']}", file=sys.stderr)
        
        if args.stats_only:
            print("\nStats only mode - exiting", file=sys.stderr)
            print(json.dumps({"stats": stats}))
            return
        
        result = {"stats_before": stats}
        
        if not args.diffs_only:
            print(f"\n--- Pruning Store Snapshots ---", file=sys.stderr)
            result["store_snapshots"] = prune_store_snapshots(conn, dry_run=args.dry_run)
            
            print(f"\n--- Pruning Grand Totals Snapshots ---", file=sys.stderr)
            result["grand_totals_snapshots"] = prune_grand_totals_snapshots(conn, dry_run=args.dry_run)
        
        if not args.snapshots_only:
            print(f"\n--- Pruning Snapshot Diffs ---", file=sys.stderr)
            result["snapshot_diffs"] = prune_snapshot_diffs(conn, dry_run=args.dry_run)
        
        if not args.dry_run:
            result["stats_after"] = get_storage_stats(conn)
        
        print(f"\n[{datetime.now().isoformat()}] Pruner completed", file=sys.stderr)
        print(json.dumps(result, default=str))
        
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        print(json.dumps({"success": False, "error": str(e)}))
        sys.exit(1)
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    main()
