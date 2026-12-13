#!/usr/bin/env python3
"""
Product FO Scraper - Multi-Store with Direct FO Extraction
Based on Tim-inspired 2025 bot with dynamic date extraction
Scrapes FO values directly from div.cell.fo (works for both committed and uncommitted cells)
"""

import sys
import json
import time
import argparse
import re
import os
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional

import pytz
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

VERBOSE = False

ROUTE_3040_STORES = [
    # Priority stores — scraped first
    {"store_id": "70012004", "store_name": "FICTIONAL MARKET DEMO 4"},
    {"store_id": "70012001", "store_name": "FICTIONAL GROCERY DEMO 1"},
    {"store_id": "70012002", "store_name": "FICTIONAL CO-OP DEMO 2"},
    {"store_id": "70013015", "store_name": "CO-OP DEMO 2B"},
    {"store_id": "70012007", "store_name": "FICTIONAL CORNER DEMO 7"},
    {"store_id": "70012008", "store_name": "FICTIONAL WHOLESALE DEMO 8"},
    {"store_id": "70012003", "store_name": "FICTIONAL VALUE FOODS DEMO 3"},
    {"store_id": "70012011", "store_name": "FICTIONAL VALUE FOODS DEMO 11"},
    {"store_id": "70012006", "store_name": "FICTIONAL PROVISIONS DEMO 6"},
    {"store_id": "70012005", "store_name": "FICTIONAL PROVISIONS DEMO 5"},
    # Remaining stores alphabetically
    {"store_id": "70012022", "store_name": "BURGER JOINT DEMO 22"},
    {"store_id": "70012021", "store_name": "BURGER JOINT DEMO 21"},
    {"store_id": "70012024", "store_name": "BURGER JOINT DEMO 24"},
    {"store_id": "70012023", "store_name": "BURGER JOINT DEMO 23"},
    {"store_id": "70013023", "store_name": "EASTFIELD CONVENIENCE STORE"},
    {"store_id": "70013002", "store_name": "BURGER GRILL"},
    {"store_id": "70012098", "store_name": "FICTIONAL CONVENIENCE DEMO 98"},
    {"store_id": "70013019", "store_name": "ICE CREAM SHOP EASTFIELD"},
    {"store_id": "70013004", "store_name": "ICE CREAM SHOP DEMOVILLE"},
    {"store_id": "70013018", "store_name": "ICE CREAM SHOP NORTHFIELD 2"},
    {"store_id": "70013012", "store_name": "DOLLAR DEMO NORTHFIELD"},
    {"store_id": "70013008", "store_name": "CONCESSIONS DEMO NORTHFIELD"},
    {"store_id": "70012010", "store_name": "FICTIONAL DOLLAR DEMO 10"},
    {"store_id": "70013001", "store_name": "BIG PLATE DINER 2"},
    {"store_id": "70012099", "store_name": "FICTIONAL LANDING DEMO 99"},
    {"store_id": "70013009", "store_name": "DEMOVILLE LODGE"},
    {"store_id": "70013005", "store_name": "CARE CENTER DEMO"},
    {"store_id": "70012031", "store_name": "FICTIONAL EXPRESS DEMO 31"},
    {"store_id": "70013017", "store_name": "DRUGSTORE DEMO"},
    {"store_id": "70013003", "store_name": "BURGER STOP EASTFIELD"},
    {"store_id": "70013020", "store_name": "BURGER STOP DEMOVILLE"},
    {"store_id": "70013016", "store_name": "BURGER STOP NORTHFIELD"},
]


SCRAPED_DATA_DIR = os.path.join(os.path.dirname(__file__), "scraped_data")


def get_current_mst_date():
    """Get current date in Mountain Standard Time"""
    mst = pytz.timezone('US/Mountain')
    return datetime.now(mst).date()


def ensure_output_dir(date_str: str) -> str:
    """Create output directory structure: scraped_data/YYYY-MM-DD/"""
    date_dir = os.path.join(SCRAPED_DATA_DIR, date_str)
    os.makedirs(date_dir, exist_ok=True)
    return date_dir


def sanitize_filename(name: str) -> str:
    """Convert store name to safe filename"""
    return re.sub(r'[^\w\-]', '_', name.replace(' ', '_')).strip('_')


def write_store_txt(store_result: Dict, output_dir: str) -> str:
    """Write human-readable .txt file for a store's scraped data"""
    store_id = store_result.get("store_id", "unknown")
    store_name = store_result.get("store_name", "Unknown Store")
    safe_name = sanitize_filename(store_name)
    
    filename = f"{store_id}_{safe_name}.txt"
    filepath = os.path.join(output_dir, filename)
    
    headers = store_result.get("column_headers", [])
    products = store_result.get("products", [])
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write(f"STORE: {store_name}\n")
        f.write(f"STORE ID: {store_id}\n")
        f.write(f"SCRAPED AT: {store_result.get('scraped_at', 'N/A')}\n")
        f.write(f"HUB WEEK: {store_result.get('hub_week_number', 'N/A')}\n")
        f.write(f"PAGES SCRAPED: {store_result.get('pages_scraped', 'N/A')}\n")
        f.write(f"TOTAL PRODUCTS: {len(products)}\n")
        f.write("=" * 80 + "\n\n")
        
        if headers:
            f.write("COLUMN HEADERS:\n")
            for i, h in enumerate(headers):
                f.write(f"  [{i:02d}] {h}\n")
            f.write("\n")
        
        grand_totals = store_result.get("grand_totals", {})
        gt_fo = grand_totals.get("fo_values", [])
        if gt_fo:
            f.write("-" * 80 + "\n")
            f.write("GRAND TOTALS (FO Values)\n")
            f.write("-" * 80 + "\n")
            f.write(f"  Week1 Total: {grand_totals.get('week1_total', 0)} | Week2 Total: {grand_totals.get('week2_total', 0)}\n\n")
            f.write("  FO Values:\n")
            for i, fo in enumerate(gt_fo):
                header = headers[i] if i < len(headers) else f"col_{i}"
                week_marker = " <-- WEEK TOTAL" if "Week" in header else ""
                f.write(f"    [{i:02d}] {header:20} = {fo:5}{week_marker}\n")
            f.write("\n")
        
        f.write("-" * 80 + "\n")
        f.write("PRODUCTS WITH FO VALUES\n")
        f.write("-" * 80 + "\n\n")
        
        for idx, product in enumerate(products, 1):
            name = product.get("product_name", "Unknown")
            code = product.get("product_code", "")
            returns_pct = product.get("returns_pct", "")
            fo_values = product.get("fo_values", [])
            so_values = product.get("so_values", [])
            adj_values = product.get("adj_values", [])
            week1 = product.get("week1_total", 0)
            week2 = product.get("week2_total", 0)
            
            f.write(f"[{idx:03d}] {name}\n")
            f.write(f"      Code: {code}\n")
            if returns_pct:
                f.write(f"      Returns %: {returns_pct}\n")
            f.write(f"      Week1 Total: {week1} | Week2 Total: {week2}\n")
            f.write("\n")
            
            f.write("      FO Values:\n")
            for i, fo in enumerate(fo_values):
                header = headers[i] if i < len(headers) else f"col_{i}"
                marker = " <-- WEEK TOTAL" if "Week" in header else ""
                f.write(f"        [{i:02d}] {header:20s} = {fo:5d}{marker}\n")
            
            if so_values or adj_values:
                f.write("\n      Comparison (SO | ADJ | FO):\n")
                f.write("      Legend: [COMMITTED] = grey cell (locked), [UNCOMMITTED] = white cell (changeable)\n\n")
                for i in range(len(fo_values)):
                    header = headers[i] if i < len(headers) else f"col_{i}"
                    so = so_values[i] if i < len(so_values) else 0
                    adj = adj_values[i] if i < len(adj_values) else 0
                    fo = fo_values[i] if i < len(fo_values) else 0
                    if so + adj == fo:
                        status = "COMMITTED"
                    elif so == 0 and adj == 0 and fo > 0:
                        status = "UNCOMMITTED"
                    else:
                        status = "ADJUSTED"
                    f.write(f"        {header:20s}: SO={so:4d} + ADJ={adj:4d} = {so+adj:4d} vs FO={fo:4d} [{status}]\n")
            
            f.write("\n" + "-" * 40 + "\n\n")
        
        f.write("\n" + "=" * 80 + "\n")
        f.write("END OF REPORT\n")
        f.write("=" * 80 + "\n")
    
    return filepath


def write_summary_txt(results: Dict, output_dir: str) -> str:
    """Write summary .txt file for multi-store scrape"""
    filepath = os.path.join(output_dir, "_SUMMARY.txt")
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("SCRAPE SUMMARY - ROUTE 7001\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Scraped At: {results.get('scraped_at', 'N/A')}\n")
        f.write(f"HUB Week: {results.get('hub_week_number', 'N/A')}\n")
        f.write(f"Total Stores: {results.get('total_stores', 0)}\n")
        f.write(f"Successful: {results.get('successful_stores', 0)}\n")
        f.write(f"Failed: {results.get('failed_stores', 0)}\n")
        f.write(f"Total Products: {results.get('total_products', 0)}\n")
        f.write("\n" + "-" * 80 + "\n\n")
        
        f.write("STORE RESULTS:\n\n")
        for store in results.get("stores", []):
            status = "SUCCESS" if store.get("success") else "FAILED"
            name = store.get("store_name", "Unknown")
            sid = store.get("store_id", "?")
            prods = store.get("total_products", 0)
            pages = store.get("pages_scraped", 0)
            
            f.write(f"  [{status:7s}] {sid:10s} - {name:40s} | {prods:4d} products | {pages} pages\n")
            if not store.get("success"):
                f.write(f"            Error: {store.get('error', 'Unknown')}\n")
        
        f.write("\n" + "=" * 80 + "\n")
    
    return filepath


def wait_for_grid_ready(driver, expected_week=None, timeout=20):
    """
    Wait for the HUB grid to fully render after a week switch.

    Uses WebDriverWait to confirm grid elements are present, then optionally
    validates that column headers reflect the expected week. This replaces
    flat time.sleep() calls which race against slow page loads and rate limiting.

    Args:
        driver: Selenium WebDriver
        expected_week: If set, verify headers changed to this week's date range
        timeout: Max seconds to wait for grid elements

    Returns:
        True if grid is confirmed ready, False on timeout
    """
    try:
        # Phase 1: Wait for grid item elements to appear in DOM
        wait = WebDriverWait(driver, timeout)
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".item")))

        # Phase 2: Wait for Grand Totals row (confirms full grid render, not partial)
        wait.until(lambda d: d.execute_script(
            "var spans = document.querySelectorAll('span');"
            "for (var i = 0; i < spans.length; i++) {"
            "  if (spans[i].textContent.trim() === 'Grand Totals') return true;"
            "}"
            "return false;"
        ))

        # Phase 3: Settle time for Angular to finish updating cell values
        time.sleep(2)

        # Phase 4: If expected_week given, verify headers actually changed
        if expected_week is not None:
            headers = extract_column_headers(driver)
            week_totals = [h for h in headers if h.startswith('Week')]
            found_week = None
            for wt in week_totals:
                m = re.search(r'Week(\d+)', wt)
                if m:
                    found_week = int(m.group(1))
                    break
            if found_week and found_week != expected_week:
                print(f"  WARNING: Expected Week {expected_week} headers but found Week {found_week} — grid may be stale",
                      file=sys.stderr)
                time.sleep(3)  # Extra settle for stale grid
                return True  # Proceed anyway, caller should re-extract

        return True
    except Exception as e:
        print(f"  Grid ready wait failed ({timeout}s timeout): {e}", file=sys.stderr)
        return False


def get_hub_week_number():
    """Calculate HUB week number (ISO week of year)"""
    return date.today().isocalendar()[1]


def get_extra_days_needed():
    """
    Calculate how many extra days from the next week view are needed
    to maintain a full 15-day rolling window from today.

    Hub weeks run Sunday(0) to Saturday(6).
    The default 2-week view gives 14 days on Sunday, shrinking by 1 each day.
    With a 15-day target we always need at least 1 extra day.
    On Sunday: 14 available, need 15 -> 1 extra
    On Monday: 13 available -> 2 extra
    ...
    On Saturday: 8 available -> 7 extra
    """
    mst = pytz.timezone('US/Mountain')
    today = datetime.now(mst).date()
    python_weekday = today.weekday()
    hub_day = (python_weekday + 1) % 7
    return hub_day + 1


def find_week_dropdown(driver):
    """
    Find the week selector mat-select on Hub Hub.
    
    The week dropdown contains text like "6 (Current)" or just a number like "7"
    inside a <span class="mat-mdc-select-min-line">.
    
    Must distinguish it from the paginator mat-select (which shows "15", "25", "35"
    for items-per-page) by looking for "(Current)" text or by checking that
    the mat-select is NOT inside a mat-paginator.
    """
    script = """
    var allSelects = document.querySelectorAll('mat-select');
    var results = [];
    for (var i = 0; i < allSelects.length; i++) {
        var el = allSelects[i];
        var text = (el.textContent || el.innerText || '').trim();
        var inPaginator = el.closest('mat-paginator') !== null;
        var isPaginatorClass = el.classList.contains('paginator-select');
        results.push({index: i, text: text, inPaginator: inPaginator, isPaginatorClass: isPaginatorClass});
        
        // Week dropdown: contains "(Current)" OR is a small number NOT in paginator
        if (!inPaginator && !isPaginatorClass) {
            if (text.match(/\\(Current\\)/i)) {
                return el;
            }
        }
    }
    // Fallback: find a mat-select NOT in paginator with a small number (1-53)
    for (var i = 0; i < allSelects.length; i++) {
        var el = allSelects[i];
        var text = (el.textContent || el.innerText || '').trim();
        var inPaginator = el.closest('mat-paginator') !== null;
        var isPaginatorClass = el.classList.contains('paginator-select');
        if (!inPaginator && !isPaginatorClass) {
            var match = text.match(/^(\\d{1,2})$/);
            if (match) {
                var num = parseInt(match[1]);
                if (num >= 1 && num <= 53) {
                    return el;
                }
            }
        }
    }
    return null;
    """
    dropdown = driver.execute_script(script)
    
    if dropdown and VERBOSE:
        text = dropdown.text.strip() if hasattr(dropdown, 'text') else ''
        print(f"  [VERBOSE] Found week dropdown with text: '{text}'", file=sys.stderr)
        all_info = driver.execute_script("""
            var allSelects = document.querySelectorAll('mat-select');
            var info = [];
            for (var i = 0; i < allSelects.length; i++) {
                var el = allSelects[i];
                var text = (el.textContent || '').trim();
                var inPag = el.closest('mat-paginator') !== null;
                info.push('mat-select[' + i + ']: "' + text + '" inPaginator=' + inPag);
            }
            return info.join('\\n');
        """)
        print(f"  [VERBOSE] All mat-selects on page:\n{all_info}", file=sys.stderr)
    
    return dropdown


def advance_week_paginator(driver):
    """
    Click the week dropdown at the top of Hub Hub and select the next week.
    The dropdown shows 'X (Current)' or just 'X' where X is the week number.
    Returns True if successfully advanced, False otherwise.
    """
    try:
        week_dropdown = find_week_dropdown(driver)
        
        if not week_dropdown:
            print("  WARNING: Could not find week dropdown (no mat-select with Current/week number found)", file=sys.stderr)
            return False
        
        current_text = week_dropdown.text.strip()
        print(f"  Week paginator current: '{current_text}'", file=sys.stderr)
        
        current_week_match = re.search(r'(\d+)', current_text)
        if not current_week_match:
            print("  WARNING: Could not parse current week number from '{current_text}'", file=sys.stderr)
            return False
        
        current_week_num = int(current_week_match.group(1))
        next_week_num = current_week_num + 1
        if next_week_num > 53:
            next_week_num = 1
        
        if VERBOSE:
            print(f"  [VERBOSE] Opening week dropdown (current: Week {current_week_num}, target: Week {next_week_num})", file=sys.stderr)
        
        driver.execute_script("arguments[0].scrollIntoView(true);", week_dropdown)
        time.sleep(1)
        driver.execute_script("arguments[0].click();", week_dropdown)
        time.sleep(2)
        
        options = driver.find_elements(By.CSS_SELECTOR, "mat-option")
        
        if VERBOSE:
            print(f"  [VERBOSE] Dropdown options found: {len(options)}", file=sys.stderr)
            for opt in options:
                print(f"    Option: '{opt.text.strip()}'", file=sys.stderr)
        
        clicked = False
        for opt in options:
            opt_text = opt.text.strip()
            opt_match = re.search(r'(\d+)', opt_text)
            if opt_match and int(opt_match.group(1)) == next_week_num:
                driver.execute_script("arguments[0].click();", opt)
                print(f"  Advanced week paginator: Week {current_week_num} -> Week {next_week_num}", file=sys.stderr)
                clicked = True
                break
        
        if not clicked:
            body = driver.find_element(By.TAG_NAME, "body")
            body.click()
            time.sleep(1)
            print(f"  WARNING: Could not find Week {next_week_num} option in dropdown", file=sys.stderr)
            return False

        # Wait for grid to fully re-render instead of flat sleep
        if not wait_for_grid_ready(driver, expected_week=next_week_num):
            print(f"  WARNING: Grid not ready after advancing to Week {next_week_num}", file=sys.stderr)
        return True

    except Exception as e:
        print(f"  Week paginator error: {e}", file=sys.stderr)
        return False


def go_back_week_paginator(driver):
    """
    Switch the week paginator back to the previous (current) week.
    Used after extended scraping to restore the original view.
    """
    try:
        week_dropdown = find_week_dropdown(driver)

        if not week_dropdown:
            print("  WARNING: Could not find week dropdown to go back", file=sys.stderr)
            return False

        current_text = week_dropdown.text.strip()
        current_match = re.search(r'(\d+)', current_text)
        if not current_match:
            return False

        current_num = int(current_match.group(1))
        prev_num = current_num - 1
        if prev_num < 1:
            prev_num = 52

        if VERBOSE:
            print(f"  [VERBOSE] Going back: Week {current_num} -> Week {prev_num}", file=sys.stderr)

        driver.execute_script("arguments[0].scrollIntoView(true);", week_dropdown)
        time.sleep(1)
        driver.execute_script("arguments[0].click();", week_dropdown)
        time.sleep(2)

        options = driver.find_elements(By.CSS_SELECTOR, "mat-option")
        for opt in options:
            opt_text = opt.text.strip()
            opt_match = re.search(r'(\d+)', opt_text)
            if opt_match and int(opt_match.group(1)) == prev_num:
                driver.execute_script("arguments[0].click();", opt)
                print(f"  Restored week paginator: Week {current_num} -> Week {prev_num}", file=sys.stderr)
                # Wait for grid to fully re-render instead of flat sleep
                if not wait_for_grid_ready(driver, expected_week=prev_num):
                    print(f"  WARNING: Grid not ready after restoring to Week {prev_num}", file=sys.stderr)
                return True

        body = driver.find_element(By.TAG_NAME, "body")
        body.click()
        time.sleep(1)
        print(f"  WARNING: Could not find Week {prev_num} in dropdown options", file=sys.stderr)
        return False

    except Exception as e:
        print(f"  Week paginator restore error: {e}", file=sys.stderr)
        return False


def trim_to_14_days_from_today(headers, grand_totals, products):
    """
    Trim scraped data to exactly 15 calendar days starting from today.

    Removes any columns for dates before today. Keeps Week Total columns
    where they naturally fall between daily columns. Ensures exactly 15
    daily columns in the output (warns if fewer are available).
    
    Returns (trimmed_headers, trimmed_grand_totals, trimmed_products).
    """
    mst = pytz.timezone('US/Mountain')
    today = datetime.now(mst).date()
    today_str = today.isoformat()
    
    daily_indices = []
    week_total_indices = []
    
    for i, header in enumerate(headers):
        is_week_total = "Week" in header and "Total" in header
        
        if is_week_total:
            week_total_indices.append(i)
            continue
        
        try:
            col_date = date.fromisoformat(header)
        except (ValueError, TypeError):
            continue
        
        if col_date >= today and len(daily_indices) < 15:
            daily_indices.append(i)
    
    if len(daily_indices) < 15:
        print(f"  WARNING: Only found {len(daily_indices)} future daily columns (expected 15)", file=sys.stderr)
    
    daily_set = set(daily_indices)
    wt_set = set(week_total_indices)
    keep_indices = []
    for i in range(len(headers)):
        if i in daily_set:
            keep_indices.append(i)
        elif i in wt_set and daily_indices and i > daily_indices[0]:
            keep_indices.append(i)
    
    trimmed_headers = [headers[i] for i in keep_indices]
    
    def trim_values(vals):
        return [vals[i] for i in keep_indices if i < len(vals)]
    
    gt_fo = grand_totals.get("fo_values", [])
    trimmed_gt_fo = trim_values(gt_fo)
    
    daily_gt_fo = [gt_fo[i] for i in daily_indices if i < len(gt_fo)]
    w1_total = sum(daily_gt_fo[:7]) if len(daily_gt_fo) >= 7 else sum(daily_gt_fo)
    w2_total = sum(daily_gt_fo[7:14]) if len(daily_gt_fo) > 7 else 0
    
    trimmed_gt = {
        "fo_values": trimmed_gt_fo,
        "week1_total": w1_total,
        "week2_total": w2_total
    }
    
    trimmed_products = []
    for p in products:
        tp = dict(p)
        for key in ["fo_values", "so_values", "adj_values", "status_values"]:
            vals = tp.get(key, [])
            if vals:
                tp[key] = trim_values(vals)
        
        p_daily_fo = [p.get("fo_values", [])[i] for i in daily_indices 
                      if i < len(p.get("fo_values", []))]
        tp["week1_total"] = sum(p_daily_fo[:7]) if len(p_daily_fo) >= 7 else sum(p_daily_fo)
        tp["week2_total"] = sum(p_daily_fo[7:14]) if len(p_daily_fo) > 7 else 0
        
        trimmed_products.append(tp)
    
    daily_count = len(daily_indices)
    print(f"  Trimmed to 15 days from {today_str}: {len(headers)} -> {len(trimmed_headers)} columns ({daily_count} daily)", file=sys.stderr)
    if VERBOSE:
        print(f"  [VERBOSE] Trim results:", file=sys.stderr)
        print(f"    Today: {today_str}", file=sys.stderr)
        print(f"    Kept columns: {daily_count} daily + {len(trimmed_headers) - daily_count} week totals", file=sys.stderr)
        for idx, h in enumerate(trimmed_headers):
            fo_val = trimmed_gt_fo[idx] if idx < len(trimmed_gt_fo) else "?"
            print(f"    [{idx}] {h}: FO={fo_val}", file=sys.stderr)
        print(f"    Recomputed Week1={w1_total}  Week2={w2_total}", file=sys.stderr)
    return trimmed_headers, trimmed_gt, trimmed_products


def merge_extended_data(base_headers, base_grand_totals, base_products, 
                        ext_headers, ext_grand_totals, ext_products, extra_days):
    """
    Merge data from the default view and the advanced week view.
    
    Takes all 16 columns from the default view, then appends only 
    the first 'extra_days' daily columns from the second week of the 
    advanced view (columns at indices 8 through 8+extra_days-1).
    
    This creates a rolling 14-day forward window regardless of day-of-week.
    """
    if extra_days <= 0:
        return base_headers, base_grand_totals, base_products
    
    ext_start = 8
    ext_end = min(ext_start + extra_days, len(ext_headers))
    
    if ext_end <= ext_start:
        print(f"  WARNING: Advanced view has insufficient columns for {extra_days} extra days", file=sys.stderr)
        return base_headers, base_grand_totals, base_products
    
    extra_headers = ext_headers[ext_start:ext_end]
    merged_headers = base_headers + extra_headers
    
    ext_fo = ext_grand_totals.get("fo_values", [])
    extra_gt_fo = ext_fo[ext_start:ext_end] if len(ext_fo) > ext_start else []
    merged_gt = {
        "fo_values": base_grand_totals.get("fo_values", []) + extra_gt_fo,
        "week1_total": base_grand_totals.get("week1_total", 0),
        "week2_total": base_grand_totals.get("week2_total", 0)
    }
    
    ext_product_map = {}
    for p in ext_products:
        key = p.get("product_code") or p.get("product_name", "")
        if key:
            ext_product_map[key] = p
    
    merged_products = []
    for bp in base_products:
        key = bp.get("product_code") or bp.get("product_name", "")
        mp = dict(bp)
        
        ep = ext_product_map.get(key)
        if ep:
            ext_fo_vals = ep.get("fo_values", [])
            ext_so_vals = ep.get("so_values", [])
            ext_adj_vals = ep.get("adj_values", [])
            ext_status_vals = ep.get("status_values", [])
            
            mp["fo_values"] = mp.get("fo_values", []) + ext_fo_vals[ext_start:ext_end]
            mp["so_values"] = mp.get("so_values", []) + ext_so_vals[ext_start:ext_end]
            mp["adj_values"] = mp.get("adj_values", []) + ext_adj_vals[ext_start:ext_end]
            if ext_status_vals:
                mp["status_values"] = mp.get("status_values", []) + ext_status_vals[ext_start:ext_end]
        else:
            mp["fo_values"] = mp.get("fo_values", []) + [0] * (ext_end - ext_start)
            mp["so_values"] = mp.get("so_values", []) + [0] * (ext_end - ext_start)
            mp["adj_values"] = mp.get("adj_values", []) + [0] * (ext_end - ext_start)
        
        merged_products.append(mp)
    
    print(f"  Merged: {len(base_headers)} base + {len(extra_headers)} extra = {len(merged_headers)} total columns", file=sys.stderr)
    return merged_headers, merged_gt, merged_products


_VIRTUAL_DISPLAYS = []  # keep Xvfb handles alive for the process lifetime


def create_driver(headless=True):
    """Create Selenium Chrome driver.

    HUB is behind a Bot-check challenge that fires on the headless fingerprint
    (HeadlessChrome UA + navigator.webdriver). So we never pass --headless: on a
    display-less host we start an Xvfb virtual display and run Chrome headful +
    masked. Mirrors ai_orchestrator/custom_selenium_order_hub_tools.py
    (see memory project_hub_botcheck_botcheck, 2026-05-27).
    """
    if headless and not os.environ.get('DISPLAY'):
        try:
            from pyvirtualdisplay import Display
            _d = Display(visible=False, size=(1920, 1080))
            _d.start()
            _VIRTUAL_DISPLAYS.append(_d)  # keep a reference so Xvfb isn't GC'd
        except Exception as e:
            print(f"WARN: could not start Xvfb virtual display: {e}", file=sys.stderr)

    opts = Options()
    # Deliberately NOT --headless (that token trips Bot-check's bot challenge).
    opts.add_argument('--no-sandbox')
    opts.add_argument('--disable-dev-shm-usage')
    opts.add_argument('--window-size=1920,1080')
    opts.add_argument('--disable-blink-features=AutomationControlled')
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    driver = webdriver.Chrome(options=opts)
    try:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
        })
    except Exception:
        pass
    return driver


def switch_to_store(driver, store_id, store_name="", max_retries=3):
    """Switch to a store by ID with verified switching and retry logic"""
    
    for attempt in range(1, max_retries + 1):
        try:
            wait = WebDriverWait(driver, 30)
            inp = wait.until(EC.presence_of_element_located(
                (By.CSS_SELECTOR, "input[formcontrolname='customer']")
            ))
            time.sleep(2)
            
            driver.execute_script("arguments[0].value = ''; arguments[0].focus();", inp)
            time.sleep(1)
            driver.execute_script("arguments[0].click();", inp)
            time.sleep(1)
            
            inp.send_keys(store_id)
            print(f"  Typed store ID: {store_id} (attempt {attempt}/{max_retries})", file=sys.stderr)
            
            opts = []
            for wait_time in [3, 5, 8]:
                time.sleep(wait_time)
                opts = driver.find_elements(By.CSS_SELECTOR, "mat-option")
                if opts:
                    break
                print(f"  Waiting for autocomplete... ({wait_time}s)", file=sys.stderr)
            
            print(f"  Found {len(opts)} autocomplete options", file=sys.stderr)
            
            if not opts:
                if attempt < max_retries:
                    print(f"  Retrying store switch...", file=sys.stderr)
                    driver.execute_script("arguments[0].value = '';", inp)
                    time.sleep(2)
                    continue
                return False
            
            clicked = False
            for o in opts:
                txt = o.text.strip()
                if store_id in txt or (store_name and store_name.upper() in txt.upper()):
                    driver.execute_script("arguments[0].click();", o)
                    clicked = True
                    break
            
            if not clicked and opts:
                driver.execute_script("arguments[0].click();", opts[0])
                clicked = True
            
            if not clicked:
                if attempt < max_retries:
                    continue
                return False
            
            if wait_for_grid_ready(driver, timeout=25):
                print(f"  Store data loaded (grid ready)", file=sys.stderr)
                return True

            print(f"  Warning: Grid not fully ready, but continuing...", file=sys.stderr)
            return True
            
        except Exception as e:
            print(f"  Store switch error for {store_id} (attempt {attempt}): {e}", file=sys.stderr)
            if attempt < max_retries:
                time.sleep(3)
                continue
            return False
    
    return False


def select_max_items_per_page(driver):
    """Select maximum items per page (35)"""
    try:
        selectors = [
            "mat-select.paginator-select",
            ".paginator-select",
            "mat-select[role='combobox']"
        ]
        
        per_page_element = None
        for selector in selectors:
            elements = driver.find_elements(By.CSS_SELECTOR, selector)
            if elements:
                per_page_element = elements[0]
                break
        
        if not per_page_element:
            return False
        
        driver.execute_script("arguments[0].scrollIntoView(true);", per_page_element)
        time.sleep(1)
        driver.execute_script("arguments[0].click();", per_page_element)
        time.sleep(2)
        
        options = driver.find_elements(By.CSS_SELECTOR, "mat-option")
        max_option = None
        max_value = 0
        
        for option in options:
            try:
                text = option.find_element(By.CSS_SELECTOR, "span.mdc-list-item__primary-text").text.strip()
            except:
                text = option.text.strip()
            
            try:
                value = int(text)
                if value > max_value:
                    max_value = value
                    max_option = option
            except ValueError:
                continue
        
        if max_option:
            max_option.click()
            print(f"  Selected {max_value} items per page", file=sys.stderr)
            time.sleep(3)
            return True
        
        return False
        
    except Exception as e:
        print(f"Error selecting items per page: {e}", file=sys.stderr)
        return False


def extract_column_headers(driver) -> List[str]:
    """Extract actual column headers dynamically from the page"""
    try:
        time.sleep(2)
        page_text = driver.find_element(By.TAG_NAME, "body").text
        
        date_pattern = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(\d{1,2})\s+(Sun|Mon|Tue|Wed|Thu|Fri|Sat)'
        matches = re.findall(date_pattern, page_text)
        
        week_pattern = r'Week\s*(\d+)\s*Totals?'
        week_matches = re.findall(week_pattern, page_text)
        
        if matches:
            current_year = get_current_mst_date().year
            month_map = {
                'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4, 'May': 5, 'Jun': 6,
                'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12
            }
            
            headers = []
            seen = set()
            
            for month_name, day, _ in matches[:7]:
                month_num = month_map[month_name]
                day_num = int(day)
                date_str = f"{current_year}-{month_num:02d}-{day_num:02d}"
                if date_str not in seen:
                    headers.append(date_str)
                    seen.add(date_str)
            
            if week_matches:
                headers.append(f"Week{week_matches[0]}_Total")
            
            for month_name, day, _ in matches[7:14]:
                month_num = month_map[month_name]
                day_num = int(day)
                date_str = f"{current_year}-{month_num:02d}-{day_num:02d}"
                if date_str not in seen:
                    headers.append(date_str)
                    seen.add(date_str)
            
            if len(week_matches) > 1:
                headers.append(f"Week{week_matches[1]}_Total")
            
            print(f"  Extracted {len(headers)} headers dynamically", file=sys.stderr)
            if VERBOSE:
                print(f"  [VERBOSE] Column headers:", file=sys.stderr)
                for idx, h in enumerate(headers):
                    print(f"    col[{idx}] = {h}", file=sys.stderr)
            return headers
        
        start_date = get_current_mst_date()
        current_week = start_date.isocalendar()[1]
        headers = []
        
        for i in range(7):
            headers.append((start_date + timedelta(days=i)).strftime("%Y-%m-%d"))
        headers.append(f"Week{current_week}_Total")
        
        for i in range(7, 14):
            headers.append((start_date + timedelta(days=i)).strftime("%Y-%m-%d"))
        headers.append(f"Week{current_week + 1}_Total")
        
        return headers
        
    except Exception as e:
        print(f"Header extraction error: {e}", file=sys.stderr)
        start_date = get_current_mst_date()
        current_week = start_date.isocalendar()[1]
        headers = []
        for i in range(7):
            headers.append((start_date + timedelta(days=i)).strftime("%Y-%m-%d"))
        headers.append(f"Week{current_week}_Total")
        for i in range(7, 14):
            headers.append((start_date + timedelta(days=i)).strftime("%Y-%m-%d"))
        headers.append(f"Week{current_week + 1}_Total")
        return headers


def extract_products_fo_direct(driver, headers: List[str]) -> List[Dict]:
    """
    Extract products with FO values directly from div.cell.fo
    This works for both committed (grey) and uncommitted (white) cells
    """
    products = []
    
    try:
        script = """
        var products = [];
        var items = document.querySelectorAll('.item');
        
        items.forEach(function(item, idx) {
            // Skip Grand Totals row
            var nameEl = item.querySelector('.value span, .name span');
            if (nameEl && nameEl.textContent.trim() === 'Grand Totals') {
                return;
            }
            
            // Get product name from first value div
            var productName = '';
            var valueDiv = item.querySelector('div.value');
            if (valueDiv) {
                var nameSpan = valueDiv.querySelector('span');
                if (nameSpan) {
                    productName = nameSpan.textContent.trim();
                }
            }
            
            if (!productName) return;
            
            // Skip category subtotal rows like "Totals - SLICED BREAD", "Totals - BUNS", etc.
            if (productName.toLowerCase().startsWith('totals -') || 
                productName.toLowerCase().startsWith('totals-') ||
                productName.toLowerCase().startsWith('total -') ||
                productName.toLowerCase() === 'totals') {
                return;
            }
            
            // Get product code (UPC - SKU format like "000000002512 - 500103")
            // The code appears on a second line below the product name
            var productCode = '';
            var returnsPercent = '';
            
            // Method 1: Product code is in a <p> tag inside div.value
            // Structure: <div class="value"><span>NAME</span><p>000000002512 - 500103</p></div>
            var pTags = item.querySelectorAll('p');
            for (var i = 0; i < pTags.length; i++) {
                var pText = pTags[i].textContent.trim();
                // Match UPC-SKU pattern: digits followed by space-dash-space and more digits
                if (pText.match(/^\\d{6,14}\\s*-\\s*\\d+$/)) {
                    productCode = pText;
                    break;
                }
            }
            
            // Method 1b: Also check spans for returns percentage
            var allSpans = item.querySelectorAll('span');
            for (var i = 0; i < allSpans.length; i++) {
                var spanText = allSpans[i].textContent.trim();
                // Match returns percentage pattern: e.g., "53.9%"
                if (!returnsPercent && spanText.match(/^\\d+\\.?\\d*%$/)) {
                    returnsPercent = spanText;
                }
            }
            
            // Method 2: Fallback to .code class or look for element with dash pattern
            if (!productCode) {
                var codeEl = item.querySelector('.code span, .product-code, .sku, .upc');
                if (codeEl) {
                    var codeText = codeEl.textContent.trim();
                    if (codeText.match(/\\d+\\s*-\\s*\\d+/)) {
                        productCode = codeText;
                    }
                }
            }
            
            // Method 3: Search all elements for text matching code pattern
            if (!productCode) {
                var allElements = item.querySelectorAll('*');
                for (var i = 0; i < allElements.length; i++) {
                    var el = allElements[i];
                    // Only check elements that are likely to contain just the code
                    if (el.children.length === 0 || el.tagName === 'SPAN') {
                        var text = el.textContent.trim();
                        // Look for UPC-SKU pattern anywhere
                        var match = text.match(/(\\d{6,14})\\s*-\\s*(\\d{3,10})/);
                        if (match) {
                            productCode = match[0];
                            break;
                        }
                    }
                }
            }
            
            // Extract FO values directly from div.cell.fo
            // This captures both committed (grey) and uncommitted (white) cells
            // Cell structure has up to 3 spans:
            //   <span class="case-count red">6</span>     (dynamic, conditional)
            //   <span>25</span>                            (actual FO value, no class)
            //   <span class="tray-rounding green">23</span> (projection indicator)
            // We must skip case-count and tray-rounding spans to get the real value
            var foValues = [];
            var foCells = item.querySelectorAll('div.cell.fo');
            
            foCells.forEach(function(cell) {
                var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
                if (span) {
                    var val = span.textContent.trim();
                    foValues.push(parseInt(val) || 0);
                } else {
                    foValues.push(0);
                }
            });
            
            // Also extract SO values for reference
            var soValues = [];
            var soCells = item.querySelectorAll('div.cell.so');
            soCells.forEach(function(cell) {
                var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
                if (span) {
                    var val = span.textContent.trim();
                    soValues.push(parseInt(val) || 0);
                } else {
                    soValues.push(0);
                }
            });
            
            // Also extract ADJ values for reference
            var adjValues = [];
            var adjCells = item.querySelectorAll('div.cell.adj');
            adjCells.forEach(function(cell) {
                var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
                if (span) {
                    var val = span.textContent.trim();
                    adjValues.push(parseInt(val) || 0);
                } else {
                    adjValues.push(0);
                }
            });
            
            // Only include if we got FO values AND a valid product code (UPC-SKU format)
            // This filters out category subtotal rows like "Totals - SLICED BREAD" which have no product code
            var hasValidCode = productCode && productCode.match(/^\\d{6,14}\\s*-\\s*\\d+$/);
            if (foValues.length > 0 && hasValidCode) {
                products.push({
                    name: productName,
                    code: productCode,
                    returns_pct: returnsPercent,
                    fo: foValues,
                    so: soValues,
                    adj: adjValues
                });
            }
        });
        
        return products;
        """
        
        raw_products = driver.execute_script(script)
        
        for p in raw_products:
            fo_values = p.get('fo', [])
            so_values = p.get('so', [])
            adj_values = p.get('adj', [])
            
            days = []
            for i, fo_val in enumerate(fo_values):
                day_data = {
                    "date": headers[i] if i < len(headers) else f"day_{i}",
                    "fo": fo_val,
                    "so": so_values[i] if i < len(so_values) else 0,
                    "adj": adj_values[i] if i < len(adj_values) else 0
                }
                
                if "Week" in day_data["date"]:
                    day_data["type"] = "week_total"
                else:
                    day_data["type"] = "daily"
                
                days.append(day_data)
            
            week1_total = fo_values[7] if len(fo_values) > 7 else 0
            week2_total = fo_values[15] if len(fo_values) > 15 else 0
            
            products.append({
                "product_name": p.get('name', 'Unknown'),
                "product_code": p.get('code', ''),
                "returns_pct": p.get('returns_pct', ''),
                "fo_values": fo_values,
                "so_values": so_values,
                "adj_values": adj_values,
                "days": days,
                "week1_total": week1_total,
                "week2_total": week2_total
            })
            
            if VERBOSE:
                name = p.get('name', 'Unknown')[:40]
                code = p.get('code', '')
                print(f"  [VERBOSE] {name} ({code})", file=sys.stderr)
                for i, fo_val in enumerate(fo_values):
                    col_label = headers[i] if i < len(headers) else f"col_{i}"
                    so_val = so_values[i] if i < len(so_values) else 0
                    adj_val = adj_values[i] if i < len(adj_values) else 0
                    print(f"    {col_label}: FO={fo_val}  SO={so_val}  ADJ={adj_val}", file=sys.stderr)
                print(f"    Week1={week1_total}  Week2={week2_total}", file=sys.stderr)
        
        print(f"  Extracted {len(products)} products with FO values", file=sys.stderr)
        return products
        
    except Exception as e:
        print(f"Product extraction error: {e}", file=sys.stderr)
        return products


def extract_grand_totals(driver, headers: List[str]) -> Dict:
    """Extract Grand Totals FO values from the Grand Totals row"""
    result = {
        "fo_values": [],
        "week1_total": 0,
        "week2_total": 0
    }
    
    try:
        script = """
        var grandTotals = {fo: [], so: [], adj: []};
        
        // Find the Grand Totals row
        var spans = document.querySelectorAll('span');
        var grandTotalItem = null;
        
        for (var i = 0; i < spans.length; i++) {
            if (spans[i].textContent.trim() === 'Grand Totals') {
                // Navigate up to find the item container
                var parent = spans[i];
                for (var j = 0; j < 10; j++) {
                    parent = parent.parentElement;
                    if (!parent) break;
                    var cls = parent.className || '';
                    if (cls.includes('item') && !cls.includes('sub')) {
                        grandTotalItem = parent;
                        break;
                    }
                }
                break;
            }
        }
        
        if (!grandTotalItem) return grandTotals;
        
        // Extract FO values from Grand Totals
        // Skip case-count and tray-rounding spans to get actual values
        var foCells = grandTotalItem.querySelectorAll('div.cell.fo');
        foCells.forEach(function(cell) {
            var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
            if (span) {
                var val = span.textContent.trim();
                grandTotals.fo.push(parseInt(val) || 0);
            } else {
                grandTotals.fo.push(0);
            }
        });
        
        return grandTotals;
        """
        
        data = driver.execute_script(script)
        fo_values = data.get('fo', [])
        
        result["fo_values"] = fo_values
        result["week1_total"] = fo_values[7] if len(fo_values) > 7 else 0
        result["week2_total"] = fo_values[15] if len(fo_values) > 15 else 0
        
        print(f"  Extracted Grand Totals: Week1={result['week1_total']}, Week2={result['week2_total']}", file=sys.stderr)
        if VERBOSE:
            print(f"  [VERBOSE] Grand Totals FO values:", file=sys.stderr)
            for idx, val in enumerate(fo_values):
                col_label = headers[idx] if idx < len(headers) else f"col_{idx}"
                print(f"    {col_label}: FO={val}", file=sys.stderr)
        return result
        
    except Exception as e:
        print(f"Grand Totals extraction error: {e}", file=sys.stderr)
        return result


def navigate_to_first_page(driver) -> bool:
    """Click the 'first_page' button to go back to page 1 of products"""
    try:
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1)
        
        first_page_xpath = "//button[.//mat-icon[text()='first_page']]"
        buttons = driver.find_elements(By.XPATH, first_page_xpath)
        
        for btn in buttons:
            disabled = btn.get_attribute("disabled")
            if not disabled:
                driver.execute_script("arguments[0].click();", btn)
                if VERBOSE:
                    print(f"  [VERBOSE] Clicked first_page button to reset to page 1", file=sys.stderr)
                time.sleep(3)
                return True
        
        if VERBOSE:
            print(f"  [VERBOSE] first_page button not found or already on page 1", file=sys.stderr)
        return False
        
    except Exception as e:
        print(f"  Navigate to first page error: {e}", file=sys.stderr)
        return False


def navigate_to_next_page(driver) -> bool:
    """Navigate to next page of products"""
    try:
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1)
        
        chevron_xpath = "//button[.//mat-icon[text()='chevron_right']]"
        buttons = driver.find_elements(By.XPATH, chevron_xpath)
        
        for btn in buttons:
            disabled = btn.get_attribute("disabled")
            if not disabled:
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(3)
                return True
        
        return False
        
    except Exception as e:
        print(f"Navigation error: {e}", file=sys.stderr)
        return False


def scrape_store_products(driver, store_id, store_name, max_pages=20, extend_weeks=False) -> Dict:
    """
    Scrape all products for a single store with pagination.
    
    If extend_weeks=True, performs a two-view scrape:
    1. Scrape the default (current) week view (16 columns)
    2. On Mon-Sat, advance the week paginator and scrape the advanced view
    3. Merge only the extra days needed from the advanced view's second week
    
    This maintains a rolling 15-day forward window regardless of day-of-week.
    Always advances the week paginator to capture at least 1 extra day.
    """
    result = {
        "success": False,
        "store_id": store_id,
        "store_name": store_name,
        "hub_week_number": get_hub_week_number(),
        "scraped_at": datetime.now().isoformat(),
        "column_headers": [],
        "grand_totals": {"fo_values": [], "week1_total": 0, "week2_total": 0},
        "products": [],
        "total_products": 0,
        "pages_scraped": 0,
        "extended_days": 0,
        "error": None
    }
    
    try:
        if not switch_to_store(driver, store_id, store_name):
            result["error"] = f"Failed to switch to store {store_id}"
            return result
        
        select_max_items_per_page(driver)
        time.sleep(3)
        
        headers = extract_column_headers(driver)
        result["column_headers"] = headers
        
        grand_totals = extract_grand_totals(driver, headers)
        result["grand_totals"] = grand_totals
        
        all_products = []
        page_num = 1
        
        while page_num <= max_pages:
            print(f"  Scraping page {page_num}...", file=sys.stderr)
            
            page_products = extract_products_fo_direct(driver, headers)
            all_products.extend(page_products)
            result["pages_scraped"] = page_num
            
            if not navigate_to_next_page(driver):
                break
            
            page_num += 1
            time.sleep(2)
        
        result["products"] = all_products
        result["total_products"] = len(all_products)
        result["success"] = True
        
        print(f"  Base scrape: {len(all_products)} products from {page_num} pages", file=sys.stderr)
        
        if extend_weeks and result["success"]:
            extra_days = get_extra_days_needed()
            result["extended_days"] = extra_days
            
            if extra_days > 0:
                print(f"  Extended scrape: need {extra_days} extra day(s) from next week view", file=sys.stderr)
                
                if advance_week_paginator(driver):
                    time.sleep(3)
                    
                    navigate_to_first_page(driver)
                    time.sleep(2)
                    
                    select_max_items_per_page(driver)
                    time.sleep(3)
                    
                    ext_headers = extract_column_headers(driver)
                    ext_grand_totals = extract_grand_totals(driver, ext_headers)
                    
                    ext_products = []
                    ext_page_num = 1
                    
                    while ext_page_num <= max_pages:
                        print(f"  Extended scrape page {ext_page_num}...", file=sys.stderr)
                        
                        ext_page_products = extract_products_fo_direct(driver, ext_headers)
                        ext_products.extend(ext_page_products)
                        
                        if not navigate_to_next_page(driver):
                            break
                        
                        ext_page_num += 1
                        time.sleep(2)
                    
                    merged_headers, merged_gt, merged_products = merge_extended_data(
                        result["column_headers"], result["grand_totals"], result["products"],
                        ext_headers, ext_grand_totals, ext_products, extra_days
                    )
                    
                    result["column_headers"] = merged_headers
                    result["grand_totals"] = merged_gt
                    result["products"] = merged_products
                    result["total_products"] = len(merged_products)
                    
                    go_back_week_paginator(driver)
                    
                    print(f"  Extended scrape complete: {len(merged_headers)} columns, {len(merged_products)} products", file=sys.stderr)
                else:
                    print(f"  WARNING: Could not advance week paginator, using base scrape only", file=sys.stderr)
            else:
                print(f"  Sunday detected: no week advancement needed (Hub auto-advances)", file=sys.stderr)
            
            trimmed_headers, trimmed_gt, trimmed_products = trim_to_14_days_from_today(
                result["column_headers"], result["grand_totals"], result["products"]
            )
            result["column_headers"] = trimmed_headers
            result["grand_totals"] = trimmed_gt
            result["products"] = trimmed_products
            result["total_products"] = len(trimmed_products)
        
        return result
        
    except Exception as e:
        result["error"] = str(e)
        return result


def scrape_single_store(hash_token, store_id, headless=True, max_pages=20, extend_weeks=False) -> Dict:
    """Scrape products from a single store"""
    store = next((s for s in ROUTE_3040_STORES if s["store_id"] == store_id), None)
    store_name = store["store_name"] if store else "Unknown"
    
    driver = None
    try:
        driver = create_driver(headless=headless)
        driver.get(f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={hash_token}")
        
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']"))
        )
        time.sleep(8)
        
        return scrape_store_products(driver, store_id, store_name, max_pages, extend_weeks=extend_weeks)
        
    except Exception as e:
        return {"success": False, "store_id": store_id, "error": str(e)}
        
    finally:
        if driver:
            driver.quit()


def scrape_all_stores(hash_token, headless=True, max_pages=20, extend_weeks=False) -> Dict:
    """Scrape products from all Route 7001 stores"""
    results = {
        "success": False,
        "route_id": "7001",
        "hub_week_number": get_hub_week_number(),
        "scraped_at": datetime.now().isoformat(),
        "total_stores": len(ROUTE_3040_STORES),
        "successful_stores": 0,
        "failed_stores": 0,
        "total_products": 0,
        "stores": [],
        "error": None
    }
    
    driver = None
    try:
        driver = create_driver(headless=headless)
        driver.get(f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={hash_token}")
        
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']"))
        )
        time.sleep(8)
        
        for store in ROUTE_3040_STORES:
            print(f"Scraping {store['store_name']} ({store['store_id']})...", file=sys.stderr)
            
            store_result = scrape_store_products(
                driver, store["store_id"], store["store_name"], max_pages, extend_weeks=extend_weeks
            )
            results["stores"].append(store_result)
            
            if store_result["success"]:
                results["successful_stores"] += 1
                results["total_products"] += store_result["total_products"]
                print(f"  Success: {store_result['total_products']} products", file=sys.stderr)
            else:
                results["failed_stores"] += 1
                print(f"  FAILED: {store_result['error']}", file=sys.stderr)
        
        results["success"] = results["successful_stores"] > 0
        return results
        
    except Exception as e:
        results["error"] = str(e)
        return results
        
    finally:
        if driver:
            driver.quit()


def dump_cell_html(hash_token, store_id, headless=True):
    """Diagnostic: dump raw HTML of FO/SO/ADJ cells from the first 3 products.
    This helps understand what values Hub Hub puts in each cell."""
    driver = None
    try:
        driver = create_driver(headless=headless)
        url = f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={hash_token}"
        print(f"  Navigating to: {url}", file=sys.stderr)
        driver.get(url)
        
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']"))
        )
        time.sleep(8)
        
        store = next((s for s in ROUTE_3040_STORES if s["store_id"] == store_id), None)
        store_name = store["store_name"] if store else "Unknown"
        
        if not switch_to_store(driver, store_id, store_name):
            print("ERROR: Failed to switch to store", file=sys.stderr)
            return
        
        select_max_items_per_page(driver)
        time.sleep(3)
        
        headers = extract_column_headers(driver)
        print(f"\nColumn Headers ({len(headers)}):", file=sys.stderr)
        for i, h in enumerate(headers):
            print(f"  [{i}] {h}", file=sys.stderr)
        
        script = """
        var results = [];
        var items = document.querySelectorAll('.item');
        var count = 0;
        
        for (var i = 0; i < items.length && count < 3; i++) {
            var item = items[i];
            var nameEl = item.querySelector('.value span, .name span');
            if (!nameEl) continue;
            var name = nameEl.textContent.trim();
            if (name === 'Grand Totals' || name.toLowerCase().startsWith('totals')) continue;
            
            var productInfo = {name: name, fo_cells: [], so_cells: [], adj_cells: []};
            
            // Dump FO cells with full HTML
            var foCells = item.querySelectorAll('div.cell.fo');
            foCells.forEach(function(cell, idx) {
                productInfo.fo_cells.push({
                    index: idx,
                    outerHTML: cell.outerHTML,
                    innerHTML: cell.innerHTML,
                    textContent: cell.textContent.trim(),
                    childCount: cell.children.length,
                    spans: Array.from(cell.querySelectorAll('span')).map(function(s) {
                        return {
                            text: s.textContent.trim(),
                            className: s.className,
                            title: s.getAttribute('title') || '',
                            style: s.getAttribute('style') || ''
                        };
                    }),
                    classes: cell.className,
                    title: cell.getAttribute('title') || '',
                    style: cell.getAttribute('style') || ''
                });
            });
            
            // Dump SO cells with full HTML  
            var soCells = item.querySelectorAll('div.cell.so');
            soCells.forEach(function(cell, idx) {
                productInfo.so_cells.push({
                    index: idx,
                    innerHTML: cell.innerHTML,
                    textContent: cell.textContent.trim(),
                    spans: Array.from(cell.querySelectorAll('span')).map(function(s) {
                        return {text: s.textContent.trim(), className: s.className};
                    })
                });
            });
            
            // Dump ADJ cells
            var adjCells = item.querySelectorAll('div.cell.adj');
            adjCells.forEach(function(cell, idx) {
                productInfo.adj_cells.push({
                    index: idx,
                    innerHTML: cell.innerHTML,
                    textContent: cell.textContent.trim(),
                    spans: Array.from(cell.querySelectorAll('span')).map(function(s) {
                        return {text: s.textContent.trim(), className: s.className};
                    })
                });
            });
            
            // Also dump all other cell types in this row
            var allCells = item.querySelectorAll('div.cell');
            var cellTypes = {};
            allCells.forEach(function(cell) {
                var classes = cell.className.split(' ');
                classes.forEach(function(c) {
                    if (c !== 'cell' && c.trim()) {
                        cellTypes[c] = (cellTypes[c] || 0) + 1;
                    }
                });
            });
            productInfo.all_cell_types = cellTypes;
            
            results.push(productInfo);
            count++;
        }
        
        // Also dump Grand Totals row
        var spans = document.querySelectorAll('span');
        for (var i = 0; i < spans.length; i++) {
            if (spans[i].textContent.trim() === 'Grand Totals') {
                var parent = spans[i];
                for (var j = 0; j < 10; j++) {
                    parent = parent.parentElement;
                    if (!parent) break;
                    if ((parent.className || '').includes('item') && !(parent.className || '').includes('sub')) {
                        var gtInfo = {name: 'Grand Totals', fo_cells: []};
                        var gtFoCells = parent.querySelectorAll('div.cell.fo');
                        gtFoCells.forEach(function(cell, idx) {
                            if (idx < 4) {
                                gtInfo.fo_cells.push({
                                    index: idx,
                                    outerHTML: cell.outerHTML,
                                    innerHTML: cell.innerHTML,
                                    textContent: cell.textContent.trim(),
                                    spans: Array.from(cell.querySelectorAll('span')).map(function(s) {
                                        return {text: s.textContent.trim(), className: s.className};
                                    })
                                });
                            }
                        });
                        results.push(gtInfo);
                        break;
                    }
                }
                break;
            }
        }
        
        return results;
        """
        
        data = driver.execute_script(script)
        
        print(f"\n{'='*80}", file=sys.stderr)
        print(f"HTML CELL DUMP - Store {store_id}", file=sys.stderr)
        print(f"{'='*80}", file=sys.stderr)
        
        for product in data:
            print(f"\n--- Product: {product['name']} ---", file=sys.stderr)
            
            if 'all_cell_types' in product:
                print(f"  Cell types in row: {json.dumps(product['all_cell_types'])}", file=sys.stderr)
            
            print(f"  FO cells ({len(product.get('fo_cells', []))}):", file=sys.stderr)
            for cell in product.get('fo_cells', []):
                col_label = headers[cell['index']] if cell['index'] < len(headers) else f"col_{cell['index']}"
                print(f"    [{cell['index']}] {col_label}:", file=sys.stderr)
                print(f"      textContent: '{cell['textContent']}'", file=sys.stderr)
                print(f"      classes: '{cell.get('classes', '')}'", file=sys.stderr)
                print(f"      children: {cell.get('childCount', '?')}", file=sys.stderr)
                for s in cell.get('spans', []):
                    print(f"      <span class='{s['className']}' title='{s.get('title','')}' style='{s.get('style','')}'>{s['text']}</span>", file=sys.stderr)
                print(f"      innerHTML: {cell['innerHTML'][:300]}", file=sys.stderr)
            
            if product.get('so_cells'):
                print(f"  SO cells ({len(product['so_cells'])}):", file=sys.stderr)
                for cell in product['so_cells'][:4]:
                    col_label = headers[cell['index']] if cell['index'] < len(headers) else f"col_{cell['index']}"
                    print(f"    [{cell['index']}] {col_label}: textContent='{cell['textContent']}'", file=sys.stderr)
                    for s in cell.get('spans', []):
                        print(f"      <span class='{s['className']}'>{s['text']}</span>", file=sys.stderr)
            
            if product.get('adj_cells'):
                print(f"  ADJ cells ({len(product['adj_cells'])}):", file=sys.stderr)
                for cell in product['adj_cells'][:4]:
                    col_label = headers[cell['index']] if cell['index'] < len(headers) else f"col_{cell['index']}"
                    print(f"    [{cell['index']}] {col_label}: textContent='{cell['textContent']}'", file=sys.stderr)
                    for s in cell.get('spans', []):
                        print(f"      <span class='{s['className']}'>{s['text']}</span>", file=sys.stderr)
        
        dump_file = f"/tmp/hub_html_dump_{store_id}.json"
        with open(dump_file, 'w') as f:
            json.dump(data, f, indent=2)
        print(f"\nFull dump saved to: {dump_file}", file=sys.stderr)
        
    except Exception as e:
        print(f"Dump error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
    finally:
        if driver:
            driver.quit()


def main():
    parser = argparse.ArgumentParser(
        description='Product FO Scraper - Extract FO values directly for Route 7001 stores'
    )
    parser.add_argument('--hash', required=True, help='Hub hash token')
    parser.add_argument('--store-id', help='Single store ID to scrape')
    parser.add_argument('--all', action='store_true', help='Scrape all 34 stores')
    parser.add_argument('--no-headless', action='store_true', help='Run with visible browser')
    parser.add_argument('--max-pages', type=int, default=5, help='Max pages per store (default: 5)')
    parser.add_argument('--output', '-o', help='Output JSON file path')
    parser.add_argument('--txt', action='store_true', 
                        help='Write human-readable .txt files to scraped_data/ folder for verification')
    parser.add_argument('--extend-weeks', action='store_true',
                        help='Enable 2-week rolling scrape (advance week paginator on Mon-Sat)')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show real-time scraped cell values in terminal')
    parser.add_argument('--dump-html', action='store_true',
                        help='Dump raw HTML of first product FO/SO/ADJ cells for debugging')
    
    args = parser.parse_args()
    headless = not args.no_headless
    
    global VERBOSE
    VERBOSE = args.verbose
    
    mst_now = datetime.now(pytz.timezone('US/Mountain'))
    print(f"Product FO Scraper - {datetime.now().isoformat()}", file=sys.stderr)
    print(f"Current MST Date: {mst_now.strftime('%Y-%m-%d %A')} (time: {mst_now.strftime('%H:%M:%S')})", file=sys.stderr)
    
    if args.dump_html:
        if not args.store_id:
            parser.error("--dump-html requires --store-id")
            return
        print(f"=== HTML CELL DUMP MODE for store {args.store_id} ===", file=sys.stderr)
        dump_cell_html(args.hash, args.store_id, headless=headless)
        return
    
    print(f"Mode: {'All stores' if args.all else f'Store {args.store_id}'}", file=sys.stderr)
    print(f"Headless: {headless}, Max pages: {args.max_pages}, Extend weeks: {args.extend_weeks}, Verbose: {VERBOSE}", file=sys.stderr)
    
    if args.all:
        result = scrape_all_stores(args.hash, headless=headless, max_pages=args.max_pages, extend_weeks=args.extend_weeks)
    elif args.store_id:
        result = scrape_single_store(args.hash, args.store_id, headless=headless, max_pages=args.max_pages, extend_weeks=args.extend_weeks)
    else:
        parser.error("Either --store-id or --all is required")
        return
    
    if args.txt and result.get("success"):
        date_str = get_current_mst_date().isoformat()
        output_dir = ensure_output_dir(date_str)
        print(f"\nWriting .txt files to: {output_dir}", file=sys.stderr)
        
        if args.all:
            for store_result in result.get("stores", []):
                if store_result.get("success"):
                    txt_path = write_store_txt(store_result, output_dir)
                    print(f"  Written: {os.path.basename(txt_path)}", file=sys.stderr)
            
            summary_path = write_summary_txt(result, output_dir)
            print(f"  Written: {os.path.basename(summary_path)}", file=sys.stderr)
        else:
            txt_path = write_store_txt(result, output_dir)
            print(f"  Written: {os.path.basename(txt_path)}", file=sys.stderr)
        
        print(f"\nVerify files at: {output_dir}", file=sys.stderr)
    
    output = json.dumps(result, indent=2)
    
    if args.output:
        with open(args.output, 'w') as f:
            f.write(output)
        print(f"Results saved to: {args.output}", file=sys.stderr)
    elif not args.txt:
        print(output)
    
    if result.get("success"):
        if args.all:
            print(f"\nSummary: {result['successful_stores']}/{result['total_stores']} stores, "
                  f"{result['total_products']} total products", file=sys.stderr)
        else:
            print(f"\nSummary: {result.get('total_products', 0)} products from "
                  f"{result.get('pages_scraped', 0)} pages", file=sys.stderr)
    else:
        print(f"\nFailed: {result.get('error', 'Unknown error')}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
