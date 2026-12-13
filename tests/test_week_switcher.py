#!/usr/bin/env python3
"""
Test script for HUB Week Switcher / Paginator

Runs in VISIBLE (non-headless) mode so you can watch the browser.
Tests:
  1. Navigate to HUB, switch to store
  2. Read current week number from dropdown
  3. Read pipeline for rye bread (500107)
  4. Navigate to next week via dropdown
  5. Read pipeline again on next week
  6. Navigate back to original week

Usage:
    cd ~/Crumbs_Autonomous_Inventory_Production_AI/Levaintron-V4-Decision-Engine
    python -m tests.test_week_switcher
    python -m tests.test_week_switcher --product 500101
    python -m tests.test_week_switcher --extended
"""

import sys
import os
import time
import argparse
import logging

sys.path.insert(0, '.')

from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper

HUB_STORE_ID = '70012004'

PRODUCT_LEAD_TIMES = {
    '500101': 3,
    '500107': 7,
}

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('test-week-switcher')


def test_week_navigation(product_id='500107', test_extended=False, force_switch=False):
    logger.info("=" * 60)
    logger.info("HUB Week Switcher Test — VISIBLE MODE")
    logger.info(f"  Product: {product_id}")
    logger.info(f"  Store:   {HUB_STORE_ID}")
    logger.info(f"  Mode:    {'Extended read' if test_extended else 'Navigation only'}")
    logger.info("=" * 60)

    scraper = OrderHubScraper(headless=False)

    try:
        logger.info("\n[STEP 1] Starting Chrome (visible)...")
        if not scraper.setup_driver():
            logger.error("FAILED: Chrome driver init")
            return

        logger.info("\n[STEP 2] Navigating to HUB ordering hub...")
        if not scraper.navigate_to_ordering_hub():
            logger.error("FAILED: HUB navigation")
            return

        logger.info("\n[STEP 3] Switching to store...")
        scraper.switch_to_store(HUB_STORE_ID)
        time.sleep(2)

        logger.info("\n[STEP 4] Reading current week number...")
        current_week, is_current = scraper.get_current_week_number()
        logger.info(f"  Current week: {current_week} (is_current={is_current})")

        if current_week is None:
            logger.error("FAILED: Could not read week number from dropdown")
            logger.info("Pausing 30s so you can inspect the page...")
            time.sleep(30)
            return

        if test_extended:
            lead_time = PRODUCT_LEAD_TIMES.get(product_id, 3)
            required_days = lead_time + 2
            if force_switch:
                required_days = 999
                logger.info(f"\n[STEP 5] Running extended pipeline read (FORCE SWITCH)...")
            else:
                logger.info(f"\n[STEP 5] Running extended pipeline read...")
            logger.info(f"  Lead time: {lead_time} days")
            logger.info(f"  Required future days: {required_days}")

            result = scraper.read_pipeline_extended(
                product_id=product_id,
                store_id=HUB_STORE_ID,
                required_future_days=required_days,
            )

            if result.get('success'):
                logger.info(f"\n  --- EXTENDED READ RESULTS ---")
                logger.info(f"  Pipeline incoming: {result.get('pipeline_incoming', 0)} pieces")
                logger.info(f"  Week navigation used: {result.get('week_navigation_used', False)}")
                logger.info(f"  Original week: {result.get('original_week')}")
                logger.info(f"  Extended dates added: {result.get('extended_dates_added', 0)}")

                logger.info(f"\n  Adjustable dates ({len(result.get('adjustable_dates', []))}):")
                for adj in result.get('adjustable_dates', []):
                    from_week = adj.get('from_week', '')
                    week_label = f" [WEEK {from_week}]" if from_week else ""
                    logger.info(f"    {adj['date']} ({adj['dow']}) "
                                f"F.O.={adj.get('fo_value', 0)} "
                                f"ADJ={adj.get('current_adj', 0)} "
                                f"col={adj.get('column_index')}{week_label}")

                next_week_dates = result.get('next_week_adjustable', [])
                if next_week_dates:
                    logger.info(f"\n  Next-week adjustable ({len(next_week_dates)}):")
                    for adj in next_week_dates:
                        logger.info(f"    {adj['date']} ({adj['dow']}) "
                                    f"next_week_col={adj.get('next_week_column_index')}")
            else:
                logger.error(f"  Extended read failed: {result.get('error')}")

        else:
            logger.info(f"\n[STEP 5] Reading pipeline on current week {current_week}...")
            result = scraper.read_pipeline(
                product_id=product_id,
                store_id=HUB_STORE_ID,
            )

            if result.get('success'):
                logger.info(f"  Pipeline incoming: {result.get('pipeline_incoming', 0)}")
                logger.info(f"  Adjustable dates: {len(result.get('adjustable_dates', []))}")
                for adj in result.get('adjustable_dates', []):
                    logger.info(f"    {adj['date']} ({adj['dow']}) "
                                f"F.O.={adj.get('fo_value', 0)} col={adj.get('column_index')}")
            else:
                logger.error(f"  Read failed: {result.get('error')}")

            next_week = current_week + 1
            logger.info(f"\n[STEP 6] Navigating to week {next_week}...")
            input(f"  Press ENTER to switch to week {next_week}...")

            if scraper.navigate_to_week(next_week):
                logger.info(f"  Successfully switched to week {next_week}")

                new_week, _ = scraper.get_current_week_number()
                logger.info(f"  Confirmed on week: {new_week}")

                logger.info(f"\n[STEP 7] Reading pipeline on week {next_week}...")
                result2 = scraper.read_pipeline(
                    product_id=product_id,
                    store_id=HUB_STORE_ID,
                )
                if result2.get('success'):
                    logger.info(f"  Adjustable dates on week {next_week}: "
                                f"{len(result2.get('adjustable_dates', []))}")
                    for adj in result2.get('adjustable_dates', []):
                        logger.info(f"    {adj['date']} ({adj['dow']}) "
                                    f"F.O.={adj.get('fo_value', 0)} col={adj.get('column_index')}")
            else:
                logger.error(f"  FAILED to navigate to week {next_week}")

            logger.info(f"\n[STEP 8] Navigating back to week {current_week}...")
            input(f"  Press ENTER to switch back to week {current_week}...")

            if scraper.navigate_to_week(current_week):
                logger.info(f"  Back on week {current_week}")
            else:
                logger.error(f"  FAILED to navigate back to week {current_week}")

        logger.info("\n" + "=" * 60)
        logger.info("TEST COMPLETE")
        logger.info("=" * 60)

        logger.info("\nBrowser will stay open for 30s so you can inspect...")
        time.sleep(30)

    except KeyboardInterrupt:
        logger.info("\nInterrupted by user")
    except Exception as e:
        logger.error(f"Test failed: {e}")
        import traceback
        traceback.print_exc()
        logger.info("\nBrowser will stay open for 30s so you can inspect...")
        time.sleep(30)
    finally:
        logger.info("Closing browser...")
        scraper.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Test HUB Week Switcher')
    parser.add_argument('--product', default='500107',
                        help='Product SKU to test (default: 500107 rye)')
    parser.add_argument('--extended', action='store_true',
                        help='Test the full extended pipeline read')
    parser.add_argument('--force-switch', action='store_true',
                        help='Force week switch even if current view has enough dates')
    args = parser.parse_args()

    test_week_navigation(
        product_id=args.product,
        test_extended=args.extended,
        force_switch=args.force_switch,
    )
