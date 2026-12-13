#!/usr/bin/env python3
"""
HubBot Notifier - Email alerts for detected changes
Queries snapshot_diffs for unnotified changes and sends email digest
"""

import os
import sys
import json
import argparse
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor

# Auto-load hubbot.env for vars not already in the environment
_ENV_FILE = Path(__file__).parent / 'hubbot.env'
if _ENV_FILE.exists():
    for _line in _ENV_FILE.read_text().splitlines():
        _line = _line.strip()
        if not _line or _line.startswith('#'):
            continue
        if '=' not in _line:
            continue
        _key, _val = _line.split('=', 1)
        _val = _val.strip()
        if len(_val) >= 2 and _val[0] == _val[-1] and _val[0] in ('"', "'"):
            _val = _val[1:-1]
        if _key not in os.environ:
            os.environ[_key] = _val


def get_db_connection():
    """Get PostgreSQL connection from environment"""
    database_url = os.environ.get('DEMO_DATABASE_URL')
    if not database_url:
        raise Exception("DEMO_DATABASE_URL not set")
    return psycopg2.connect(database_url)


def ensure_notified_column(conn):
    """Ensure notified_at column exists in snapshot_diffs"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT column_name FROM information_schema.columns 
        WHERE table_name = 'snapshot_diffs' AND column_name = 'notified_at'
    """)
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE snapshot_diffs 
            ADD COLUMN notified_at TIMESTAMP DEFAULT NULL
        """)
        conn.commit()
        print("Added notified_at column to snapshot_diffs", file=sys.stderr)


def get_unnotified_changes(conn, hours=24):
    """Get changes that haven't been notified yet"""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    cursor.execute("""
        SELECT 
            sd.id,
            sd.store_id,
            ts.store_name,
            sd.diff_type,
            sd.product_code,
            sd.product_name,
            sd.column_header,
            sd.field_changed,
            sd.baseline_value,
            sd.snapshot_value,
            sd.value_delta,
            sd.detected_at,
            ss.scraped_at
        FROM snapshot_diffs sd
        JOIN store_snapshots ss ON sd.snapshot_id = ss.id
        LEFT JOIN tracked_stores ts ON sd.store_id = ts.store_id
        WHERE sd.notified_at IS NULL
          AND sd.detected_at > now() - make_interval(hours => %s)
        ORDER BY sd.detected_at DESC, sd.store_id, sd.diff_type
    """, (hours,))
    
    return cursor.fetchall()


def mark_as_notified(conn, diff_ids):
    """Mark changes as notified"""
    if not diff_ids:
        return
    
    cursor = conn.cursor()
    str_ids = [str(d) for d in diff_ids]
    cursor.execute("""
        UPDATE snapshot_diffs 
        SET notified_at = now() 
        WHERE id = ANY(%s::uuid[])
    """, (str_ids,))
    conn.commit()


def format_change_summary(changes):
    """Format changes into readable text"""
    if not changes:
        return None
    
    stores = {}
    for change in changes:
        store_name = change.get('store_name') or change.get('store_id')
        if store_name not in stores:
            stores[store_name] = {'grand_totals': [], 'products': []}
        
        if change['diff_type'] == 'grand_totals':
            stores[store_name]['grand_totals'].append(change)
        else:
            stores[store_name]['products'].append(change)
    
    lines = []
    lines.append("=" * 60)
    lines.append("HUBBOT CHANGE DETECTION ALERT")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Total Changes: {len(changes)}")
    lines.append("=" * 60)
    lines.append("")
    
    for store_name, data in stores.items():
        lines.append(f"STORE: {store_name}")
        lines.append("-" * 40)
        
        if data['grand_totals']:
            lines.append("  Grand Totals Changes:")
            for c in data['grand_totals']:
                delta_str = f"+{c['value_delta']}" if c['value_delta'] > 0 else str(c['value_delta'])
                lines.append(f"    [{c['column_header']}] {c['baseline_value']} → {c['snapshot_value']} ({delta_str})")
        
        if data['products']:
            lines.append("  Product Changes:")
            seen_products = {}
            for c in data['products']:
                key = c['product_code']
                if key not in seen_products:
                    seen_products[key] = []
                seen_products[key].append(c)
            
            for product_code, product_changes in seen_products.items():
                product_name = product_changes[0]['product_name']
                lines.append(f"    {product_name} ({product_code}):")
                for c in product_changes:
                    delta_str = f"+{c['value_delta']}" if c['value_delta'] > 0 else str(c['value_delta'])
                    lines.append(f"      [{c['column_header']}] {c['baseline_value']} → {c['snapshot_value']} ({delta_str})")
        
        lines.append("")
    
    lines.append("=" * 60)
    lines.append("This is an automated message from HubBot Monitoring System")
    lines.append("=" * 60)
    
    return "\n".join(lines)


def format_html_summary(changes):
    """Format changes into HTML email"""
    if not changes:
        return None
    
    stores = {}
    for change in changes:
        store_name = change.get('store_name') or change.get('store_id')
        if store_name not in stores:
            stores[store_name] = {'grand_totals': [], 'products': []}
        
        if change['diff_type'] == 'grand_totals':
            stores[store_name]['grand_totals'].append(change)
        else:
            stores[store_name]['products'].append(change)
    
    html = []
    html.append("""
    <html>
    <head>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; }
            h1 { color: #333; border-bottom: 2px solid #007bff; padding-bottom: 10px; }
            h2 { color: #007bff; margin-top: 20px; }
            .store { background: #f8f9fa; padding: 15px; margin: 10px 0; border-radius: 5px; }
            .store-name { font-size: 18px; font-weight: bold; color: #333; }
            table { border-collapse: collapse; width: 100%; margin: 10px 0; }
            th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
            th { background-color: #007bff; color: white; }
            .positive { color: #28a745; font-weight: bold; }
            .negative { color: #dc3545; font-weight: bold; }
            .footer { margin-top: 30px; padding-top: 10px; border-top: 1px solid #ddd; color: #666; font-size: 12px; }
        </style>
    </head>
    <body>
    """)
    
    html.append(f"<h1>HubBot Change Detection Alert</h1>")
    html.append(f"<p><strong>Generated:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>")
    html.append(f"<p><strong>Total Changes:</strong> {len(changes)}</p>")
    
    for store_name, data in stores.items():
        html.append(f'<div class="store">')
        html.append(f'<div class="store-name">{store_name}</div>')
        
        if data['grand_totals']:
            html.append("<h3>Grand Totals Changes</h3>")
            html.append("<table><tr><th>Column</th><th>Baseline</th><th>Current</th><th>Delta</th></tr>")
            for c in data['grand_totals']:
                delta_class = 'positive' if c['value_delta'] > 0 else 'negative'
                delta_str = f"+{c['value_delta']}" if c['value_delta'] > 0 else str(c['value_delta'])
                html.append(f"<tr><td>{c['column_header']}</td><td>{c['baseline_value']}</td><td>{c['snapshot_value']}</td><td class='{delta_class}'>{delta_str}</td></tr>")
            html.append("</table>")
        
        if data['products']:
            html.append("<h3>Product Changes</h3>")
            html.append("<table><tr><th>Product</th><th>Column</th><th>Baseline</th><th>Current</th><th>Delta</th></tr>")
            for c in data['products']:
                delta_class = 'positive' if c['value_delta'] > 0 else 'negative'
                delta_str = f"+{c['value_delta']}" if c['value_delta'] > 0 else str(c['value_delta'])
                html.append(f"<tr><td>{c['product_name']}</td><td>{c['column_header']}</td><td>{c['baseline_value']}</td><td>{c['snapshot_value']}</td><td class='{delta_class}'>{delta_str}</td></tr>")
            html.append("</table>")
        
        html.append("</div>")
    
    html.append('<div class="footer">This is an automated message from HubBot Monitoring System</div>')
    html.append("</body></html>")
    
    return "".join(html)


def send_email(subject, text_body, html_body=None):
    """Send email notification via SMTP"""
    smtp_host = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
    smtp_port = int(os.environ.get('SMTP_PORT', 587))
    smtp_user = os.environ.get('SMTP_USER')
    smtp_pass = os.environ.get('SMTP_PASS')
    email_to = os.environ.get('NOTIFICATION_EMAIL')
    email_from = os.environ.get('SMTP_FROM', smtp_user)

    # Gmail app passwords work with or without spaces — strip for safety
    if smtp_pass:
        smtp_pass = smtp_pass.replace(' ', '')
    
    if not all([smtp_user, smtp_pass, email_to]):
        missing = []
        if not smtp_user: missing.append('SMTP_USER')
        if not smtp_pass: missing.append('SMTP_PASS')
        if not email_to: missing.append('NOTIFICATION_EMAIL')
        print(f"Email not configured — missing env vars: {', '.join(missing)}", file=sys.stderr)
        print("Would have sent:", file=sys.stderr)
        print(text_body, file=sys.stderr)
        return False
    
    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['From'] = email_from
    msg['To'] = email_to
    
    msg.attach(MIMEText(text_body, 'plain'))
    if html_body:
        msg.attach(MIMEText(html_body, 'html'))
    
    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(email_from, [email_to], msg.as_string())
        
        print(f"Email sent to {email_to}", file=sys.stderr)
        return True
        
    except Exception as e:
        print(f"Failed to send email: {e}", file=sys.stderr)
        return False


def run_notification_check(dry_run=False):
    """Main notification check and send"""
    conn = get_db_connection()
    
    try:
        ensure_notified_column(conn)
        
        changes = get_unnotified_changes(conn)
        
        if not changes:
            print("No new changes to notify", file=sys.stderr)
            return {"success": True, "changes": 0, "notified": False}
        
        print(f"Found {len(changes)} unnotified changes", file=sys.stderr)
        
        text_body = format_change_summary(changes)
        html_body = format_html_summary(changes)
        
        subject = f"HubBot Alert: {len(changes)} Changes Detected"
        
        if dry_run:
            print("DRY RUN - Would send:", file=sys.stderr)
            print(text_body)
            return {"success": True, "changes": len(changes), "notified": False, "dry_run": True}
        
        email_sent = send_email(subject, text_body, html_body)
        
        if email_sent:
            diff_ids = [c['id'] for c in changes]
            mark_as_notified(conn, diff_ids)
            print(f"Marked {len(diff_ids)} changes as notified", file=sys.stderr)
        
        return {
            "success": True,
            "changes": len(changes),
            "notified": email_sent,
            "stores": list(set(c.get('store_name') or c['store_id'] for c in changes))
        }
        
    finally:
        conn.close()


def show_pending_changes():
    """Show changes that haven't been notified"""
    conn = get_db_connection()
    
    try:
        ensure_notified_column(conn)
        changes = get_unnotified_changes(conn)
        
        if not changes:
            print("No pending changes")
            return
        
        text_body = format_change_summary(changes)
        print(text_body)
        
    finally:
        conn.close()


def format_scrape_summary_text(scrape_data, changes=None):
    """
    Format a trimmed scrape result into a summary email (plain text).
    
    scrape_data: dict from product_fo_scraper (single store or multi-store)
    changes: list of diffs (from snapshot_diffs) or None
    """
    lines = []
    lines.append("=" * 60)
    lines.append("HUBBOT SCRAPE SUMMARY")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 60)
    lines.append("")
    
    stores = []
    if "stores" in scrape_data:
        stores = scrape_data["stores"]
    else:
        stores = [scrape_data]
    
    for store in stores:
        store_name = store.get("store_name", "Unknown")
        store_id = store.get("store_id", "?")
        success = store.get("success", False)
        
        lines.append(f"STORE: {store_name} ({store_id})")
        lines.append("-" * 40)
        
        if not success:
            lines.append(f"  STATUS: FAILED - {store.get('error', 'Unknown error')}")
            lines.append("")
            continue
        
        headers = store.get("column_headers", [])
        grand_totals = store.get("grand_totals", {})
        total_products = store.get("total_products", 0)
        pages_scraped = store.get("pages_scraped", 0)
        
        gt_fo = grand_totals.get("fo_values", [])
        w1 = grand_totals.get("week1_total", 0)
        w2 = grand_totals.get("week2_total", 0)
        
        daily_dates = [h for h in headers if "Week" not in h]
        date_range = ""
        if daily_dates:
            date_range = f"{daily_dates[0]} to {daily_dates[-1]}"
        
        lines.append(f"  Status: SUCCESS")
        lines.append(f"  Date Range: {date_range} ({len(daily_dates)} days)")
        lines.append(f"  Total Products: {total_products}")
        lines.append(f"  Pages Scraped: {pages_scraped}")
        lines.append(f"  Grand Totals: Week1 FO={w1}  |  Week2 FO={w2}")
        lines.append("")
        
        lines.append(f"  Grand Totals by Day:")
        for i, h in enumerate(headers):
            fo_val = gt_fo[i] if i < len(gt_fo) else "?"
            marker = "  <-- WEEK TOTAL" if "Week" in h else ""
            lines.append(f"    {h:20s} FO={fo_val}{marker}")
        lines.append("")
    
    lines.append("=" * 60)
    
    has_changes = changes and len(changes) > 0
    
    if has_changes:
        lines.append("")
        lines.append("!!! CHANGES DETECTED FROM BASELINE !!!")
        lines.append(f"Total Changes: {len(changes)}")
        lines.append("")
        
        change_stores = {}
        for c in changes:
            sname = c.get('store_name') or c.get('store_id')
            if sname not in change_stores:
                change_stores[sname] = {'grand_totals': [], 'products': []}
            if c['diff_type'] == 'grand_totals':
                change_stores[sname]['grand_totals'].append(c)
            else:
                change_stores[sname]['products'].append(c)
        
        for sname, data in change_stores.items():
            lines.append(f"  STORE: {sname}")
            if data['grand_totals']:
                lines.append(f"    Grand Total Changes:")
                for c in data['grand_totals']:
                    delta = c['value_delta']
                    delta_str = f"+{delta}" if delta > 0 else str(delta)
                    lines.append(f"      [{c['column_header']}] {c['baseline_value']} -> {c['snapshot_value']} ({delta_str})")
            if data['products']:
                lines.append(f"    Product Changes:")
                seen = {}
                for c in data['products']:
                    key = c.get('product_code', '')
                    if key not in seen:
                        seen[key] = []
                    seen[key].append(c)
                for pcode, pchanges in seen.items():
                    pname = pchanges[0].get('product_name', pcode)
                    lines.append(f"      {pname} ({pcode}):")
                    for c in pchanges:
                        delta = c['value_delta']
                        delta_str = f"+{delta}" if delta > 0 else str(delta)
                        lines.append(f"        [{c['column_header']}] {c['baseline_value']} -> {c['snapshot_value']} ({delta_str})")
            lines.append("")
    else:
        lines.append("")
        lines.append("--- NO CHANGES FROM BASELINE ---")
        lines.append("All values match the current baseline. No deltas detected.")
        lines.append("")
    
    lines.append("=" * 60)
    lines.append("This is an automated message from HubBot Monitoring System")
    lines.append("=" * 60)
    
    return "\n".join(lines)


def format_scrape_summary_html(scrape_data, changes=None):
    """
    Format a trimmed scrape result into a summary email (HTML).
    """
    html = []
    html.append("""
    <html>
    <head>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; }
            h1 { color: #333; border-bottom: 2px solid #007bff; padding-bottom: 10px; }
            h2 { color: #007bff; margin-top: 20px; }
            .store { background: #f8f9fa; padding: 15px; margin: 10px 0; border-radius: 5px; border-left: 4px solid #007bff; }
            .store-name { font-size: 18px; font-weight: bold; color: #333; }
            .stat { margin: 5px 0; }
            .stat-label { font-weight: bold; color: #555; }
            table { border-collapse: collapse; width: 100%; margin: 10px 0; }
            th, td { border: 1px solid #ddd; padding: 6px 10px; text-align: left; font-size: 13px; }
            th { background-color: #007bff; color: white; }
            .week-total { background: #e9ecef; font-weight: bold; }
            .changes-banner { background: #fff3cd; border: 2px solid #ffc107; padding: 15px; margin: 15px 0; border-radius: 5px; text-align: center; }
            .changes-banner h2 { color: #856404; margin: 0; }
            .no-changes-banner { background: #d4edda; border: 2px solid #28a745; padding: 15px; margin: 15px 0; border-radius: 5px; text-align: center; }
            .no-changes-banner h2 { color: #155724; margin: 0; }
            .positive { color: #28a745; font-weight: bold; }
            .negative { color: #dc3545; font-weight: bold; }
            .change-table { margin-top: 10px; }
            .footer { margin-top: 30px; padding-top: 10px; border-top: 1px solid #ddd; color: #666; font-size: 12px; }
        </style>
    </head>
    <body>
    """)
    
    html.append(f"<h1>HubBot Scrape Summary</h1>")
    html.append(f"<p><strong>Generated:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>")
    
    stores = []
    if "stores" in scrape_data:
        stores = scrape_data["stores"]
    else:
        stores = [scrape_data]
    
    for store in stores:
        store_name = store.get("store_name", "Unknown")
        store_id = store.get("store_id", "?")
        success = store.get("success", False)
        
        html.append(f'<div class="store">')
        html.append(f'<div class="store-name">{store_name} ({store_id})</div>')
        
        if not success:
            html.append(f'<p style="color: #dc3545;"><strong>FAILED:</strong> {store.get("error", "Unknown")}</p>')
            html.append('</div>')
            continue
        
        headers = store.get("column_headers", [])
        grand_totals = store.get("grand_totals", {})
        total_products = store.get("total_products", 0)
        pages_scraped = store.get("pages_scraped", 0)
        gt_fo = grand_totals.get("fo_values", [])
        w1 = grand_totals.get("week1_total", 0)
        w2 = grand_totals.get("week2_total", 0)
        
        daily_dates = [h for h in headers if "Week" not in h]
        date_range = f"{daily_dates[0]} to {daily_dates[-1]}" if daily_dates else "N/A"
        
        html.append(f'<p class="stat"><span class="stat-label">Date Range:</span> {date_range} ({len(daily_dates)} days)</p>')
        html.append(f'<p class="stat"><span class="stat-label">Products:</span> {total_products} | <span class="stat-label">Pages:</span> {pages_scraped}</p>')
        html.append(f'<p class="stat"><span class="stat-label">Grand Totals:</span> Week1 FO={w1} | Week2 FO={w2}</p>')
        
        html.append('<table><tr><th>Date</th><th>FO</th></tr>')
        for i, h in enumerate(headers):
            fo_val = gt_fo[i] if i < len(gt_fo) else "?"
            row_class = ' class="week-total"' if "Week" in h else ''
            html.append(f'<tr{row_class}><td>{h}</td><td>{fo_val}</td></tr>')
        html.append('</table>')
        html.append('</div>')
    
    has_changes = changes and len(changes) > 0
    
    if has_changes:
        html.append(f'<div class="changes-banner"><h2>CHANGES DETECTED FROM BASELINE ({len(changes)} changes)</h2></div>')
        
        change_stores = {}
        for c in changes:
            sname = c.get('store_name') or c.get('store_id')
            if sname not in change_stores:
                change_stores[sname] = {'grand_totals': [], 'products': []}
            if c['diff_type'] == 'grand_totals':
                change_stores[sname]['grand_totals'].append(c)
            else:
                change_stores[sname]['products'].append(c)
        
        for sname, data in change_stores.items():
            html.append(f'<h3>{sname}</h3>')
            
            all_changes = data['grand_totals'] + data['products']
            if all_changes:
                html.append('<table class="change-table"><tr><th>Type</th><th>Item</th><th>Column</th><th>Baseline</th><th>Current</th><th>Delta</th></tr>')
                for c in all_changes:
                    dtype = c['diff_type'].replace('_', ' ').title()
                    item = c.get('product_name', 'Grand Totals') if c['diff_type'] != 'grand_totals' else 'Grand Totals'
                    delta = c['value_delta']
                    delta_class = 'positive' if delta > 0 else 'negative'
                    delta_str = f"+{delta}" if delta > 0 else str(delta)
                    html.append(f'<tr><td>{dtype}</td><td>{item}</td><td>{c["column_header"]}</td><td>{c["baseline_value"]}</td><td>{c["snapshot_value"]}</td><td class="{delta_class}">{delta_str}</td></tr>')
                html.append('</table>')
    else:
        html.append('<div class="no-changes-banner"><h2>NO CHANGES FROM BASELINE</h2><p>All values match the current baseline. No deltas detected.</p></div>')
    
    html.append('<div class="footer">This is an automated message from HubBot Monitoring System</div>')
    html.append('</body></html>')
    
    return "".join(html)


def send_scrape_summary(scrape_json_path=None, scrape_data=None, dry_run=False):
    """
    Send a scrape summary email.
    
    Can accept scrape data as a JSON file path or as a dict directly.
    Will also check for recent changes from the database if available.
    """
    if scrape_json_path:
        with open(scrape_json_path, 'r') as f:
            scrape_data = json.load(f)
    
    if not scrape_data:
        print("No scrape data provided", file=sys.stderr)
        return {"success": False, "error": "No scrape data"}
    
    changes = None
    try:
        conn = get_db_connection()
        ensure_notified_column(conn)
        changes = get_unnotified_changes(conn, hours=4)
        conn.close()
    except Exception as e:
        print(f"Could not check for changes: {e}", file=sys.stderr)
    
    store_name = scrape_data.get("store_name", "Multiple Stores")
    store_count = len(scrape_data.get("stores", [scrape_data]))
    
    has_changes = changes and len(changes) > 0
    if has_changes:
        subject = f"HubBot Scrape: {store_count} store(s) - {len(changes)} CHANGES DETECTED"
    else:
        subject = f"HubBot Scrape: {store_count} store(s) - No Changes"
    
    text_body = format_scrape_summary_text(scrape_data, changes)
    html_body = format_scrape_summary_html(scrape_data, changes)
    
    if dry_run:
        print("DRY RUN - Would send:", file=sys.stderr)
        print(text_body)
        return {"success": True, "dry_run": True, "changes": len(changes) if changes else 0}
    
    email_sent = send_email(subject, text_body, html_body)
    
    if email_sent and changes:
        try:
            conn = get_db_connection()
            diff_ids = [c['id'] for c in changes]
            mark_as_notified(conn, diff_ids)
            conn.close()
            print(f"Marked {len(diff_ids)} changes as notified", file=sys.stderr)
        except Exception as e:
            print(f"Could not mark changes as notified: {e}", file=sys.stderr)
    
    return {
        "success": True,
        "email_sent": email_sent,
        "changes": len(changes) if changes else 0,
        "stores": store_count
    }


def main():
    parser = argparse.ArgumentParser(description='HubBot Email Notifier')
    parser.add_argument('--mode', required=True,
                        choices=['send', 'preview', 'pending', 'scrape-summary'],
                        help='send=send change alerts, preview=dry run, pending=show pending, scrape-summary=email scrape results')
    parser.add_argument('--scrape-json', help='Path to scrape results JSON file (for scrape-summary mode)')
    parser.add_argument('--dry-run', action='store_true', help='Preview without sending (for scrape-summary mode)')
    
    args = parser.parse_args()
    
    if args.mode == 'send':
        result = run_notification_check(dry_run=False)
        print(json.dumps(result, indent=2))
        
    elif args.mode == 'preview':
        result = run_notification_check(dry_run=True)
        print(json.dumps(result, indent=2))
        
    elif args.mode == 'pending':
        show_pending_changes()
    
    elif args.mode == 'scrape-summary':
        if not args.scrape_json:
            if not sys.stdin.isatty():
                scrape_data = json.load(sys.stdin)
                result = send_scrape_summary(scrape_data=scrape_data, dry_run=args.dry_run)
            else:
                parser.error("scrape-summary mode requires --scrape-json or piped JSON input")
                return
        else:
            result = send_scrape_summary(scrape_json_path=args.scrape_json, dry_run=args.dry_run)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
