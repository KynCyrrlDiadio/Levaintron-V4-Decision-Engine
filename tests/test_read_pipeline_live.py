#!/usr/bin/env python3
"""
Live test for read_pipeline() - runs with Chrome visible (headless=False)
so you can watch Selenium navigate HUB and verify the pipeline data.

Usage (from your Fedora machine):
    cd ~/Levaintron-V4-Decision-Engine
    python -m tests.test_read_pipeline_live

Interactive mode:
    - Choose store ID or use default (70012004)
    - Enter product IDs one at a time
    - Type 'done' to finish and close Chrome
    - Type 'switch' to change stores without restarting Chrome
"""

import sys
import time
import json
from datetime import datetime

sys.path.insert(0, '.')

from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper


KNOWN_STORES = {
    '70012004': 'FICTIONAL MARKET DEMO 4',
}

KNOWN_PRODUCTS = {
    '500101': 'Mock up White 570G',
    '510082': 'Mock up Signature Bread Everything 6000',
    '500110': 'Mock up Bagels Original 6PK',
}


def print_separator(title):
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print(f"{'=' * 70}")


def print_pipeline_results(result):
    if not result.get('success'):
        print(f"\n  FAILED: {result.get('error', 'Unknown error')}")
        return

    print_separator("PIPELINE READ RESULTS")

    print(f"\n  Product:            {result.get('product_id', '?')}")
    print(f"  Today:              {result.get('today', '?')} (position {result.get('today_position', '?')})")
    print(f"  Pipeline Incoming:  {result['pipeline_incoming']} pieces")
    print(f"  Tray Factor (HUB): {result.get('tray_factor_detected', 'not detected')}")
    print(f"  4-Week Return %:    {result.get('four_week_return_pct', 'Not found')}")
    print(f"  Date Columns:       {result.get('total_date_columns', 0)}")

    print_separator(f"LOCKED DATES ({len(result.get('locked_dates', {}))} found)")
    locked = result.get('locked_dates', {})
    if locked:
        for date_str, info in sorted(locked.items()):
            print(f"  {date_str}:  F.O. = {info['fo_value']} pieces  "
                  f"[data col {info['column_index']}, pos {info['date_position']}]")
    else:
        print("  None — no locked/committed orders found")

    print_separator(f"ADJUSTABLE DATES ({len(result.get('adjustable_dates', []))} found)")
    adj = result.get('adjustable_dates', [])
    if adj:
        for d in adj:
            adj_note = f", ADJ={d['current_adj']}" if d.get('current_adj', 0) > 0 else ""
            print(f"  {d['date']} ({d.get('dow', '?')}):  offset +{d['offset_from_today']} days, "
                  f"F.O.={d.get('fo_value', 0)}{adj_note}  "
                  f"[data col {d['column_index']}, pos {d['date_position']}]")
    else:
        print("  None — no adjustable dates found")

    print_separator("SUMMARY")
    print(f"  {result.get('message', '')}")

    print_separator("RAW RESULT (JSON)")
    print(json.dumps(result, indent=2, default=str))


def prompt_store():
    print("\n  Known stores:")
    for sid, name in KNOWN_STORES.items():
        print(f"    {sid} — {name}")
    print()
    store = input("  Enter store ID (or press Enter for 70012004): ").strip()
    if not store:
        store = '70012004'
    return store


def prompt_product():
    print("\n  Known products:")
    for pid, name in KNOWN_PRODUCTS.items():
        print(f"    {pid} — {name}")
    print()
    print("  Commands: 'done' = close Chrome, 'switch' = change store")
    product = input("  Enter product ID (or SKU): ").strip()
    return product


def do_store_switch(scraper, store_id):
    print(f"  Switching to store {store_id}...")
    if scraper.switch_to_store(store_id):
        print(f"  Store switch to {store_id} successful!")
        return True
    else:
        print(f"  WARNING: Store switch to {store_id} may have failed.")
        print(f"  Check Chrome — are you on the right store?")
        answer = input("  Continue anyway? (y/n): ").strip().lower()
        return answer == 'y'


def main():
    print_separator("READ PIPELINE LIVE TEST — INTERACTIVE MODE")
    print(f"  Time:  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Mode:  Chrome VISIBLE (headless=False)")
    print(f"  Note:  All values shown in RAW PIECES from HUB")
    print(f"{'=' * 70}")

    store_id = prompt_store()
    print(f"\n  Selected store: {store_id}")

    scraper = OrderHubScraper(headless=False)

    try:
        print("\n[STEP 1] Setting up Chrome driver...")
        if not scraper.setup_driver():
            print("FAILED: Could not start Chrome driver")
            return

        print("[STEP 2] Navigating to orderhub.example hub...")
        if not scraper.navigate_to_ordering_hub():
            print("FAILED: Could not reach HUB hub")
            print("  Check: Is the URL correct? Is HUB up?")
            input("\nPress Enter to close Chrome...")
            return

        print("[STEP 3] Switching to selected store...")
        if not do_store_switch(scraper, store_id):
            print("Aborting — store switch failed.")
            input("\nPress Enter to close Chrome...")
            return

        current_store = store_id
        print(f"\n[READY] On store {current_store}. Enter a product ID to scan.\n")

        while True:
            product_id = prompt_product()

            if not product_id or product_id.lower() == 'done':
                print("\nFinishing up...")
                break

            if product_id.lower() == 'switch':
                new_store = prompt_store()
                if new_store != current_store:
                    if do_store_switch(scraper, new_store):
                        current_store = new_store
                        scraper.logged_in = True
                    else:
                        print(f"  Store switch failed. Still on {current_store}.")
                else:
                    print(f"\n  Already on store {current_store}")
                continue

            product_name = KNOWN_PRODUCTS.get(product_id, 'Unknown product')
            print(f"\n  Scanning: {product_id} ({product_name}) at store {current_store}")
            print("  Watch Chrome...\n")

            result = scraper.read_pipeline(
                product_id=product_id,
                store_id=current_store,
            )

            print_pipeline_results(result)

            print(f"\n  Inspect Chrome now. Enter another product ID when ready.")

    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
        input("\nPress Enter to close Chrome...")
    finally:
        print("\nClosing Chrome...")
        try:
            scraper.close()
        except:
            pass
        print("Done.")


if __name__ == '__main__':
    main()
