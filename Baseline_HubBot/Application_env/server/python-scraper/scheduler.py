#!/usr/bin/env python3
"""
Scheduler for Grand Totals Scraper
Run via cron or systemd timer

Cron examples:
# Monday 6:00 AM - Weekly baseline
0 6 * * 1 cd /path/to/project && python3 server/python-scraper/scheduler.py --mode auto

# Daily 6:00 AM (Tue-Sun) - Daily baseline  
0 6 * * 2-7 cd /path/to/project && python3 server/python-scraper/scheduler.py --mode baseline --baseline-type daily

# Every 15 minutes - Monitoring
*/15 * * * * cd /path/to/project && python3 server/python-scraper/scheduler.py --mode monitor

# Every hour - Monitoring (lighter load)
0 * * * * cd /path/to/project && python3 server/python-scraper/scheduler.py --mode monitor
"""

import sys, os, json, argparse
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from baseline_service import generate_baseline, run_monitoring_scrape, auto_baseline

def get_hash_token():
    """Get hash token from environment"""
    token = os.environ.get('HUB_HASH_TOKEN')
    if not token:
        raise Exception("HUB_HASH_TOKEN not set in environment")
    return token

def log_result(mode, result):
    """Log results to stderr for cron logs"""
    timestamp = datetime.now().isoformat()
    
    if isinstance(result, dict):
        success = result.get("success", False)
        
        if mode == "monitor":
            stores_with_changes = result.get("stores_with_changes", 0)
            successful = result.get("successful_stores", 0)
            failed = result.get("failed_stores", 0)
            print(f"[{timestamp}] MONITOR: {successful} stores scraped, {stores_with_changes} with changes, {failed} failed", file=sys.stderr)
            
            # Log individual changes
            for store in result.get("stores", []):
                if store.get("changes_detected"):
                    print(f"  CHANGE: {store['store_name']} - {store.get('change_summary', 'Unknown')}", file=sys.stderr)
        
        elif mode in ["baseline", "auto"]:
            baseline_type = result.get("baseline_type", "unknown")
            successful = result.get("successful_stores", 0)
            failed = result.get("failed_stores", 0)
            print(f"[{timestamp}] BASELINE ({baseline_type}): {successful} stores saved, {failed} failed", file=sys.stderr)
        
        else:
            print(f"[{timestamp}] {mode.upper()}: success={success}", file=sys.stderr)
    else:
        print(f"[{timestamp}] {mode.upper()}: {result}", file=sys.stderr)

def main():
    parser = argparse.ArgumentParser(description='Scheduled Grand Totals Scraper')
    parser.add_argument('--mode', required=True,
                        choices=['baseline', 'monitor', 'auto'],
                        help='Operation mode')
    parser.add_argument('--baseline-type', choices=['weekly', 'daily', 'on_demand'],
                        default='on_demand', help='Baseline type')
    parser.add_argument('--store-id', help='Single store ID')
    parser.add_argument('--no-headless', action='store_true', help='Visible browser')
    parser.add_argument('--hash', help='Override HUB_HASH_TOKEN')
    
    args = parser.parse_args()
    
    try:
        hash_token = args.hash or get_hash_token()
        headless = not args.no_headless
        
        if args.mode == 'baseline':
            result = generate_baseline(hash_token, args.baseline_type, args.store_id, headless)
        elif args.mode == 'monitor':
            result = run_monitoring_scrape(hash_token, args.store_id, headless)
        elif args.mode == 'auto':
            result = auto_baseline(hash_token, headless)
        else:
            result = {"error": f"Unknown mode: {args.mode}"}
        
        log_result(args.mode, result)
        print(json.dumps(result))
        
    except Exception as e:
        error_result = {"success": False, "error": str(e)}
        print(f"[ERROR] {e}", file=sys.stderr)
        print(json.dumps(error_result))
        sys.exit(1)

if __name__ == "__main__":
    main()
