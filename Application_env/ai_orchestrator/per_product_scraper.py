#!/usr/bin/env python3
"""
Per-Product HUB Scraper — Baseline Logger & Verification

Database-driven scraper for ALL MLP-enabled products. Queries the products
table for active MLP products, scrapes their FO/SO/ADJ grid values from
HUB, logs them to mlp_order_baseline in PostgreSQL, and verifies previous
MLP writes were committed before the pipeline places new orders.

Products are loaded dynamically — no hardcoded SKU list. When a new product
gets mlp_enabled=true in the products table, this scraper automatically
picks it up on the next run. Week extension (for 14-day lookahead) is
triggered automatically when lead_time_days >= 7.

Flow:
  Run 1 (first run / no prior baseline):
    1. Query products table for active MLP-enabled products
    2. Scrape HUB grid for each product
    3. Log all cell values to mlp_order_baseline
    4. Pipeline proceeds normally (no verification needed)

  Run 2+ (subsequent runs):
    1. Query products table for active MLP-enabled products
    2. Scrape HUB grid for each product
    3. Compare current grid vs previous baseline
    4. Verify previous MLP ADJ writes were committed (SO+ADJ=FO)
    5. Log verification results
    6. Pipeline proceeds if verification passes

Week extension:
  - Products with lead_time_days < 7: current week view only
  - Products with lead_time_days >= 7: extends to next week using
    OrderHubScraper.navigate_week('forward') for full 14-day window

Usage:
    from per_product_scraper import PerProductScraper

    scraper = PerProductScraper()

    # Standalone scrape + log baseline (all MLP products)
    result = scraper.scrape_and_log(driver, run_id='RUN-2026-03-15-0600')

    # Scrape specific products only
    result = scraper.scrape_and_log(driver, run_id, product_ids=['500101', '500107'])

    # Verify previous run before pipeline writes
    verification = scraper.verify_previous_run(driver)
    if verification['all_verified']:
        # safe to proceed with new MLP writes
    else:
        # previous writes not committed — investigate

    # CLI mode
    python per_product_scraper.py --hash <token> [--verify-only] [--dry-run]
    python per_product_scraper.py --hash <token> --product 500101
    python per_product_scraper.py --hash <token> --list-products
"""

import re
import sys
import json
import time
import logging
import argparse
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import pytz

sys.path.insert(0, str(Path(__file__).parent))
from database_crumbs.Autonomous_Inventory.config import get_database

logger = logging.getLogger('levaintron-pipeline')

MST = pytz.timezone('US/Mountain')


def _hub_header_date(month, day, today=None):
    """Date for an HUB grid header that carries no year ("Jan-09 Sat").

    The grid spans two weeks around today, so the right year is whichever of
    last/this/next year puts the date nearest to today. Stamping the current
    year broke at year end: Jan 2027 columns became Jan 2026, shifting every
    weekday by one (Saturday read as Friday). Returns a date, or None when
    the month/day is invalid in all three years.
    """
    from datetime import date as _date
    if today is None:
        today = datetime.now(MST).date()
    best = None
    for yr in (today.year - 1, today.year, today.year + 1):
        try:
            cand = _date(yr, int(month), int(day))
        except ValueError:
            continue
        if best is None or abs((cand - today).days) < abs((best - today).days):
            best = cand
    return best


# ── Defaults (overridable per-instance) ──────────────────────────────
DEFAULT_HUB_STORE_ID = '70012004'
DEFAULT_INTERNAL_STORE_ID = '70012004'

# Lead time threshold: products at or above this get week extension
WEEK_EXTENSION_LEAD_TIME = 7

# ── Database schema ──────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS mlp_order_baseline (
    id              SERIAL PRIMARY KEY,
    run_id          VARCHAR(50)  NOT NULL,
    product_id      VARCHAR(20)  NOT NULL,
    store_id        VARCHAR(20)  NOT NULL DEFAULT '70012004',
    scrape_date     DATE         NOT NULL,
    delivery_date   VARCHAR(20)  NOT NULL,
    column_index    INTEGER,
    fo_value        INTEGER      NOT NULL DEFAULT 0,
    so_value        INTEGER      NOT NULL DEFAULT 0,
    adj_value       INTEGER      NOT NULL DEFAULT 0,
    cell_status     VARCHAR(20)  NOT NULL DEFAULT 'unknown',
    is_week_total   BOOLEAN      NOT NULL DEFAULT FALSE,
    week_view       INTEGER,
    mlp_wrote_adj   INTEGER,
    verified        BOOLEAN,
    verified_at     TIMESTAMP,
    verification_note TEXT,
    created_at      TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_mob_product_date
    ON mlp_order_baseline (product_id, scrape_date);

CREATE INDEX IF NOT EXISTS idx_mob_run_id
    ON mlp_order_baseline (run_id);

CREATE INDEX IF NOT EXISTS idx_mob_verified
    ON mlp_order_baseline (product_id, verified)
    WHERE mlp_wrote_adj IS NOT NULL;
"""


# ── JS injection for per-product DOM extraction ──────────────────────
# Targets a single SKU by matching the product code string after the dash
# (e.g., "000000002512 - 500101" matches targetSku "500101")
JS_EXTRACT_PRODUCT = """
return (function(targetSku) {
    var result = {found: false, product_name: '', product_code: '', cells: []};
    var items = document.querySelectorAll('.item');

    for (var idx = 0; idx < items.length; idx++) {
        var item = items[idx];

        var nameEl = item.querySelector('.value span, .name span');
        if (!nameEl) continue;
        var name = nameEl.textContent.trim();
        if (name === 'Grand Totals' || name.toLowerCase().startsWith('totals')) continue;

        var productCode = '';
        var pTags = item.querySelectorAll('p');
        for (var i = 0; i < pTags.length; i++) {
            var pText = pTags[i].textContent.trim();
            if (pText.match(/^\\d{6,14}\\s*-\\s*\\d+$/)) {
                productCode = pText;
                break;
            }
        }

        if (targetSku && productCode && !productCode.includes(targetSku)) continue;

        function extractCells(cssClass) {
            var cells = item.querySelectorAll('div.cell.' + cssClass);
            var vals = [];
            cells.forEach(function(cell) {
                var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
                vals.push(span ? (parseInt(span.textContent.trim()) || 0) : 0);
            });
            return vals;
        }

        var fo_vals  = extractCells('fo');
        var so_vals  = extractCells('so');
        var adj_vals = extractCells('adj');

        if (fo_vals.length === 0) continue;

        result.found = true;
        result.product_name = name;
        result.product_code = productCode;
        for (var c = 0; c < fo_vals.length; c++) {
            result.cells.push({
                col_index: c,
                fo: fo_vals[c],
                so: so_vals[c] || 0,
                adj: adj_vals[c] || 0
            });
        }

        if (targetSku) break;
    }
    return result;
})(arguments[0]);
"""


def classify_cell(so: int, adj: int, fo: int) -> str:
    """Classify HUB grid cell state."""
    if so == 0 and adj == 0 and fo == 0:
        return 'empty'
    if adj != 0:
        return 'adjusted'
    if so + adj == fo:
        return 'committed'
    return 'uncommitted'


def get_mst_today() -> date:
    return datetime.now(MST).date()


def extract_column_headers(driver) -> List[str]:
    """Extract date column headers from live HUB page."""
    try:
        time.sleep(2)
        page_text = driver.find_element('tag name', 'body').text

        date_pattern = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(\d{1,2})\s+(Sun|Mon|Tue|Wed|Thu|Fri|Sat)'
        matches = re.findall(date_pattern, page_text)
        week_matches = re.findall(r'Week\s*(\d+)\s*Totals?', page_text)

        if matches:
            current_year = datetime.now(MST).year
            month_map = {
                'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4, 'May': 5, 'Jun': 6,
                'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12
            }
            headers = []
            seen = set()
            for month_name, day, _ in matches[:7]:
                hd = _hub_header_date(month_map[month_name], day)
                if hd is None:
                    continue
                ds = hd.strftime('%Y-%m-%d')
                if ds not in seen:
                    headers.append(ds)
                    seen.add(ds)
            if week_matches:
                headers.append(f"Week{week_matches[0]}_Total")
            for month_name, day, _ in matches[7:14]:
                hd = _hub_header_date(month_map[month_name], day)
                if hd is None:
                    continue
                ds = hd.strftime('%Y-%m-%d')
                if ds not in seen:
                    headers.append(ds)
                    seen.add(ds)
            if len(week_matches) > 1:
                headers.append(f"Week{week_matches[1]}_Total")
            return headers
    except Exception as e:
        logger.debug(f"Header extraction fallback: {e}")

    # Fallback: generate from today
    today = get_mst_today()
    current_week = today.isocalendar()[1]
    headers = []
    for i in range(7):
        headers.append((today + timedelta(days=i)).strftime('%Y-%m-%d'))
    headers.append(f'Week{current_week}_Total')
    for i in range(7, 14):
        headers.append((today + timedelta(days=i)).strftime('%Y-%m-%d'))
    headers.append(f'Week{current_week + 1}_Total')
    return headers


def get_extra_days_needed() -> int:
    """How many extra days from next HUB week view needed for 14-day window."""
    today = get_mst_today()
    python_weekday = today.weekday()
    hub_day = (python_weekday + 1) % 7  # HUB weeks: Sun=0..Sat=6
    return hub_day


# ── Product loader ───────────────────────────────────────────────────

def load_mlp_products(store_id: str = DEFAULT_INTERNAL_STORE_ID,
                      product_ids: List[str] = None) -> List[Dict]:
    """
    Load MLP-enabled products from the products table.

    Returns list of dicts:
        [{'product_id': '500101', 'product_name': '...', 'lead_time_days': 3,
          'tray_factor': 9, 'shelf_life_days': 16, 'extend_weeks': False}, ...]

    Args:
        store_id: Store filter (currently unused in query but reserved for
                  multi-store expansion)
        product_ids: If provided, only load these specific SKUs.
                     Otherwise loads ALL active MLP-enabled products.
    """
    try:
        db = get_database()
        if product_ids:
            placeholders = ','.join(['%s'] * len(product_ids))
            db.cursor.execute(f"""
                SELECT product_id, product_name, tray_factor,
                       shelf_life_days, lead_time_days
                FROM products
                WHERE product_id IN ({placeholders})
                  AND is_active = true
                ORDER BY product_id
            """, product_ids)
        else:
            db.cursor.execute("""
                SELECT product_id, product_name, tray_factor,
                       shelf_life_days, lead_time_days
                FROM products
                WHERE mlp_enabled = true
                  AND is_active = true
                ORDER BY product_id
            """)
        rows = db.cursor.fetchall()
        db.close()

        products = []
        for row in rows:
            lead_time = row.get('lead_time_days') or 3
            products.append({
                'product_id': row['product_id'],
                'product_name': row.get('product_name', 'Unknown'),
                'lead_time_days': lead_time,
                'tray_factor': row.get('tray_factor') or 9,
                'shelf_life_days': row.get('shelf_life_days') or 16,
                'extend_weeks': lead_time >= WEEK_EXTENSION_LEAD_TIME,
            })

        logger.info(f"Loaded {len(products)} MLP-enabled products from database")
        for p in products:
            ext = " [WEEK EXTEND]" if p['extend_weeks'] else ""
            logger.info(f"  {p['product_id']} — {p['product_name']} "
                        f"(lead={p['lead_time_days']}d){ext}")
        return products

    except Exception as e:
        logger.error(f"Failed to load MLP products: {e}")
        return []


class PerProductScraper:
    """
    Per-product HUB grid scraper for Levaintron MLP baseline tracking.

    Dynamically loads MLP-enabled products from the database. Scrapes
    FO/SO/ADJ values for each, logs them to mlp_order_baseline, and
    verifies previous MLP writes were committed on subsequent runs.

    Week extension is determined by lead_time_days in the products table:
      - lead_time < 7 days: current week view only
      - lead_time >= 7 days: extends to next week for 14-day lookahead
    """

    def __init__(self, store_id: str = DEFAULT_INTERNAL_STORE_ID,
                 hub_store_id: str = DEFAULT_HUB_STORE_ID):
        self.store_id = store_id
        self.hub_store_id = hub_store_id
        self._ensure_table()

    def _ensure_table(self):
        """Create mlp_order_baseline table if not exists."""
        try:
            db = get_database()
            db.cursor.execute(CREATE_TABLE_SQL)
            db.conn.commit()
            db.close()
        except Exception as e:
            logger.warning(f"[PerProductScraper] Table ensure failed: {e}")

    # ── Core scrape ──────────────────────────────────────────────────

    def scrape_product(self, driver, product_id: str,
                       product_config: Dict,
                       hub_scraper=None) -> Dict:
        """
        Scrape a single product's FO/SO/ADJ grid from the current HUB view.

        The driver must already be on the correct store page with the product
        filtered (caller should run search_product first).

        For products needing week extension (lead_time >= 7), this handles:
          1. Scrape current week view
          2. Navigate forward one week
          3. Scrape extended view
          4. Merge extra days into result
          5. Navigate back to original week

        Args:
            driver: Selenium WebDriver (already on HUB store page)
            product_id: SKU string (e.g., '500101')
            product_config: Dict from load_mlp_products() with lead_time, extend_weeks, etc.
            hub_scraper: OrderHubScraper instance (needed for week navigation)

        Returns:
            dict with headers, cells, product info, extension metadata
        """
        # Scrape current week view
        headers = extract_column_headers(driver)
        raw = driver.execute_script(JS_EXTRACT_PRODUCT, product_id)

        if raw is None:
            return {
                'success': False,
                'error': f'JS_EXTRACT_PRODUCT returned None for {product_id} — execute_script failed',
                'product_id': product_id,
            }

        if not raw.get('found'):
            return {
                'success': False,
                'error': f'Product {product_id} not found in HUB DOM',
                'product_id': product_id,
            }

        cells = self._enrich_cells(raw['cells'], headers)

        result = {
            'success': True,
            'product_id': product_id,
            'product_name': raw.get('product_name', ''),
            'product_code': raw.get('product_code', ''),
            'headers': headers,
            'cells': cells,
            'week_extended': False,
            'extra_days_added': 0,
        }

        # Week extension for products with long lead times
        if product_config.get('extend_weeks') and hub_scraper:
            extra_days = get_extra_days_needed()
            if extra_days > 0:
                logger.info(f"  [{product_id}] Week extension: need {extra_days} extra days "
                            f"(lead_time={product_config.get('lead_time_days')}d)")
                extended = self._scrape_extended_week(
                    driver, hub_scraper, product_id, headers, cells, extra_days
                )
                if extended:
                    result['headers'] = extended['headers']
                    result['cells'] = extended['cells']
                    result['week_extended'] = True
                    result['extra_days_added'] = extended['extra_days_added']
            else:
                logger.info(f"  [{product_id}] Sunday — no week extension needed")

        return result

    def _enrich_cells(self, raw_cells: List[Dict], headers: List[str]) -> List[Dict]:
        """Add date labels and cell status to raw JS-extracted cells."""
        enriched = []
        for cell in raw_cells:
            col = cell['col_index']
            header = headers[col] if col < len(headers) else f'col_{col}'
            is_week_total = 'Week' in header
            fo, so, adj = cell['fo'], cell['so'], cell['adj']
            enriched.append({
                'col_index': col,
                'delivery_date': header,
                'is_week_total': is_week_total,
                'fo': fo,
                'so': so,
                'adj': adj,
                'cell_status': classify_cell(so, adj, fo),
            })
        return enriched

    def _scrape_extended_week(self, driver, hub_scraper, product_id: str,
                              base_headers: List[str], base_cells: List[Dict],
                              extra_days: int) -> Optional[Dict]:
        """
        Navigate to next week, scrape, merge extra days, navigate back.

        Uses hub_scraper.navigate_week('forward') / navigate_week('backward')
        from custom_selenium_order_hub_tools.py.
        """
        try:
            original_week, _ = hub_scraper.get_current_week_number()

            if not hub_scraper.navigate_week('forward'):
                logger.warning(f"  [{product_id}] Week forward navigation failed")
                return None

            time.sleep(3)

            # Re-search product on the new week view
            hub_scraper.search_product(product_id)
            time.sleep(2)

            ext_headers = extract_column_headers(driver)
            ext_raw = driver.execute_script(JS_EXTRACT_PRODUCT, product_id)

            if not ext_raw.get('found'):
                logger.warning(f"  [{product_id}] Product not found on extended week view")
                hub_scraper.navigate_week('backward')
                return None

            ext_cells = self._enrich_cells(ext_raw['cells'], ext_headers)

            # Merge: take all base columns + first 'extra_days' daily columns
            # from the extended view's second week (indices 8+)
            ext_start = 8  # Skip first week (7 days + 1 week total)
            ext_end = min(ext_start + extra_days, len(ext_headers))

            extra_headers = ext_headers[ext_start:ext_end]
            merged_headers = base_headers + extra_headers

            ext_cell_map = {c['col_index']: c for c in ext_cells}
            extra_cells = []
            for i in range(ext_start, ext_end):
                if i in ext_cell_map:
                    cell = dict(ext_cell_map[i])
                    cell['col_index'] = len(base_cells) + (i - ext_start)
                    cell['delivery_date'] = ext_headers[i] if i < len(ext_headers) else f'col_{i}'
                    extra_cells.append(cell)
                else:
                    extra_cells.append({
                        'col_index': len(base_cells) + (i - ext_start),
                        'delivery_date': ext_headers[i] if i < len(ext_headers) else f'col_{i}',
                        'is_week_total': 'Week' in (ext_headers[i] if i < len(ext_headers) else ''),
                        'fo': 0, 'so': 0, 'adj': 0,
                        'cell_status': 'empty',
                    })

            merged_cells = base_cells + extra_cells

            logger.info(f"  [{product_id}] Merged: {len(base_headers)} base + "
                        f"{len(extra_headers)} extra = {len(merged_headers)} columns")

            # Navigate back to original week
            hub_scraper.navigate_week('backward')
            time.sleep(3)

            # Re-search product to restore state for next product
            hub_scraper.search_product(product_id)
            time.sleep(2)

            return {
                'headers': merged_headers,
                'cells': merged_cells,
                'extra_days_added': len(extra_headers),
            }

        except Exception as e:
            logger.error(f"  [{product_id}] Week extension error: {e}")
            try:
                hub_scraper.navigate_week('backward')
            except:
                pass
            return None

    # ── Scrape all targets + log baseline ─────────────────────────────

    def scrape_and_log(self, driver, run_id: str,
                       hub_scraper=None,
                       mlp_decisions: Dict[str, List[Dict]] = None,
                       product_ids: List[str] = None) -> Dict:
        """
        Scrape MLP-enabled products and log to mlp_order_baseline.

        This is the main entry point called by the pipeline after MLP
        writes are complete (or before, for pre-run baseline).

        Args:
            driver: Selenium WebDriver on HUB store page
            run_id: Pipeline run identifier (e.g., 'RUN-2026-03-15-0600')
            hub_scraper: OrderHubScraper for week navigation
            mlp_decisions: {product_id: [{delivery_date, adj_value}, ...]}
                          What the MLP intended to write (for tracking)
            product_ids: Specific SKUs to scrape. If None, loads all
                        MLP-enabled products from the database.

        Returns:
            dict with per-product results and total cells logged
        """
        products = load_mlp_products(self.store_id, product_ids)

        if not products:
            return {
                'success': False,
                'run_id': run_id,
                'error': 'No MLP-enabled products found in database',
                'products': {},
                'total_cells_logged': 0,
            }

        today = get_mst_today()
        results = {
            'success': True,
            'run_id': run_id,
            'scrape_date': today.isoformat(),
            'products_loaded': len(products),
            'products': {},
            'total_cells_logged': 0,
        }

        for product_config in products:
            product_id = product_config['product_id']
            product_name = product_config['product_name']
            logger.info(f"[PerProductScraper] Scraping {product_id} ({product_name})...")

            # Filter to this product on HUB grid
            if hub_scraper:
                hub_scraper.search_product(product_id)
                time.sleep(2)

            scrape = self.scrape_product(driver, product_id, product_config, hub_scraper)

            if not scrape.get('success'):
                logger.warning(f"  [{product_id}] Scrape failed: {scrape.get('error')}")
                results['products'][product_id] = {
                    'success': False,
                    'error': scrape.get('error'),
                }
                continue

            # Build MLP write map for this product
            mlp_write_map = {}
            if mlp_decisions and product_id in mlp_decisions:
                for d in mlp_decisions[product_id]:
                    dd = d.get('delivery_date', '')
                    mlp_write_map[dd] = d.get('adj_value') or d.get('final_decision')

            # Get current week number for logging
            week_view = None
            if hub_scraper:
                wk, _ = hub_scraper.get_current_week_number()
                week_view = wk

            # Log to database
            rows_inserted = self._log_baseline(
                run_id, product_id, today, scrape['cells'],
                week_view, mlp_write_map
            )

            results['products'][product_id] = {
                'success': True,
                'product_name': scrape.get('product_name', ''),
                'cells_scraped': len(scrape['cells']),
                'cells_logged': rows_inserted,
                'week_extended': scrape.get('week_extended', False),
                'extra_days': scrape.get('extra_days_added', 0),
                'lead_time_days': product_config['lead_time_days'],
                'headers': scrape.get('headers', []),
            }
            results['total_cells_logged'] += rows_inserted

            logger.info(f"  [{product_id}] Logged {rows_inserted} cells "
                        f"(extended={scrape.get('week_extended', False)})")

        return results

    def _log_baseline(self, run_id: str, product_id: str, scrape_date: date,
                      cells: List[Dict], week_view: Optional[int],
                      mlp_write_map: Dict[str, int]) -> int:
        """Insert cell rows into mlp_order_baseline. Returns count inserted."""
        rows = []
        for cell in cells:
            dd = cell['delivery_date']
            mlp_wrote = mlp_write_map.get(dd)
            rows.append((
                run_id,
                product_id,
                self.store_id,
                scrape_date,
                dd,
                cell['col_index'],
                cell['fo'],
                cell['so'],
                cell['adj'],
                cell['cell_status'],
                cell.get('is_week_total', False),
                week_view,
                mlp_wrote,
            ))

        if not rows:
            return 0

        try:
            db = get_database()
            db.cursor.executemany("""
                INSERT INTO mlp_order_baseline
                    (run_id, product_id, store_id, scrape_date, delivery_date,
                     column_index, fo_value, so_value, adj_value, cell_status,
                     is_week_total, week_view, mlp_wrote_adj)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, rows)
            db.conn.commit()
            db.close()
            return len(rows)
        except Exception as e:
            logger.error(f"  [{product_id}] Baseline log failed: {e}")
            return 0

    # ── Verification ──────────────────────────────────────────────────

    def verify_previous_run(self, driver, hub_scraper=None,
                            product_ids: List[str] = None) -> Dict:
        """
        Compare current HUB grid state against the most recent baseline
        for each MLP-enabled product. Checks that previous MLP ADJ writes
        were committed (cell status changed from 'adjusted' to 'committed').

        This should be called at the START of a new pipeline run, before
        any new MLP decisions are written.

        Args:
            driver: Selenium WebDriver on HUB store page
            hub_scraper: OrderHubScraper for search/navigation
            product_ids: Specific SKUs to verify. If None, verifies all
                        MLP-enabled products from the database.

        Returns:
            {
              'all_verified': bool,
              'has_prior_baseline': bool,
              'products_checked': int,
              'products': {
                '500101': {
                  'verified': bool,
                  'cells_checked': int,
                  'cells_committed': int,
                  'cells_not_committed': int,
                  'details': [...]
                },
                ...
              }
            }
        """
        products = load_mlp_products(self.store_id, product_ids)

        result = {
            'all_verified': True,
            'has_prior_baseline': False,
            'products_checked': len(products),
            'products': {},
        }

        if not products:
            logger.warning("[Verify] No MLP-enabled products found")
            return result

        for product_config in products:
            product_id = product_config['product_id']
            product_name = product_config['product_name']
            logger.info(f"[Verify] Checking {product_id} ({product_name})...")

            # Get previous baseline (rows where MLP wrote an ADJ value)
            prev = self._get_previous_mlp_writes(product_id)

            if not prev:
                logger.info(f"  [{product_id}] No prior MLP writes to verify — first run")
                result['products'][product_id] = {
                    'verified': True,
                    'reason': 'no_prior_baseline',
                    'cells_checked': 0,
                }
                continue

            result['has_prior_baseline'] = True

            # Scrape current grid state
            if hub_scraper:
                hub_scraper.search_product(product_id)
                time.sleep(2)

            scrape = self.scrape_product(driver, product_id, product_config, hub_scraper)

            if not scrape.get('success'):
                logger.warning(f"  [{product_id}] Current scrape failed: {scrape.get('error')}")
                result['products'][product_id] = {
                    'verified': False,
                    'reason': 'scrape_failed',
                    'error': scrape.get('error'),
                }
                result['all_verified'] = False
                continue

            # Build current state map by delivery_date
            current_map = {}
            for cell in scrape['cells']:
                current_map[cell['delivery_date']] = cell

            # Check each previous MLP write
            details = []
            cells_committed = 0
            cells_not_committed = 0
            cells_date_passed = 0

            today_str = get_mst_today().isoformat()

            for prev_row in prev:
                dd = str(prev_row['delivery_date'])
                mlp_wrote = prev_row['mlp_wrote_adj']

                # Skip dates that have already passed (no longer visible on grid)
                if dd < today_str and not dd.startswith('Week'):
                    cells_date_passed += 1
                    continue

                current = current_map.get(dd)
                if not current:
                    cells_date_passed += 1
                    continue

                # Verification: did the MLP's ADJ get committed?
                # Committed means SO + ADJ = FO (carrier locked it in)
                is_committed = current['cell_status'] == 'committed'
                adj_matches = current['adj'] == mlp_wrote or current['fo'] >= mlp_wrote

                detail = {
                    'delivery_date': dd,
                    'mlp_wrote_adj': mlp_wrote,
                    'current_fo': current['fo'],
                    'current_so': current['so'],
                    'current_adj': current['adj'],
                    'current_status': current['cell_status'],
                    'committed': is_committed,
                    'adj_preserved': adj_matches,
                }

                if is_committed:
                    cells_committed += 1
                    detail['result'] = 'OK'
                elif adj_matches:
                    # ADJ still there but not yet committed — acceptable
                    cells_committed += 1
                    detail['result'] = 'PENDING'
                else:
                    cells_not_committed += 1
                    detail['result'] = 'MISMATCH'
                    logger.warning(
                        f"  [{product_id}] {dd}: MLP wrote ADJ={mlp_wrote} but "
                        f"current FO={current['fo']} SO={current['so']} "
                        f"ADJ={current['adj']} ({current['cell_status']})"
                    )

                details.append(detail)

            total_checked = cells_committed + cells_not_committed
            product_verified = cells_not_committed == 0

            result['products'][product_id] = {
                'verified': product_verified,
                'cells_checked': total_checked,
                'cells_committed': cells_committed,
                'cells_not_committed': cells_not_committed,
                'cells_date_passed': cells_date_passed,
                'details': details,
            }

            if not product_verified:
                result['all_verified'] = False
                logger.warning(f"  [{product_id}] VERIFICATION FAILED: "
                               f"{cells_not_committed} cells not committed")
            else:
                logger.info(f"  [{product_id}] Verified: "
                            f"{cells_committed}/{total_checked} committed")

            # Update verification status in database
            self._update_verification(product_id, details)

        return result

    def _get_previous_mlp_writes(self, product_id: str) -> List[Dict]:
        """
        Get the most recent baseline rows where MLP wrote an ADJ value.
        These are the cells we need to verify on the next run.
        """
        try:
            db = get_database()
            db.cursor.execute("""
                SELECT delivery_date, mlp_wrote_adj, fo_value, so_value,
                       adj_value, cell_status, run_id, scrape_date
                FROM mlp_order_baseline
                WHERE product_id = %s
                  AND store_id = %s
                  AND mlp_wrote_adj IS NOT NULL
                  AND mlp_wrote_adj > 0
                  AND scrape_date = (
                      SELECT MAX(scrape_date)
                      FROM mlp_order_baseline
                      WHERE product_id = %s
                        AND store_id = %s
                        AND mlp_wrote_adj IS NOT NULL
                        AND mlp_wrote_adj > 0
                  )
                ORDER BY delivery_date
            """, (product_id, self.store_id, product_id, self.store_id))
            rows = db.cursor.fetchall()
            db.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"  [{product_id}] get_previous_mlp_writes failed: {e}")
            return []

    def _update_verification(self, product_id: str, details: List[Dict]):
        """Mark previous baseline rows as verified/not-verified."""
        try:
            db = get_database()
            now = datetime.now(MST)
            for d in details:
                note = d.get('result', 'unknown')
                verified = note in ('OK', 'PENDING')
                db.cursor.execute("""
                    UPDATE mlp_order_baseline
                    SET verified = %s,
                        verified_at = %s,
                        verification_note = %s
                    WHERE product_id = %s
                      AND store_id = %s
                      AND delivery_date = %s
                      AND mlp_wrote_adj IS NOT NULL
                      AND verified IS NULL
                      AND scrape_date = (
                          SELECT MAX(scrape_date)
                          FROM mlp_order_baseline
                          WHERE product_id = %s
                            AND store_id = %s
                            AND mlp_wrote_adj IS NOT NULL
                            AND verified IS NULL
                      )
                """, (verified, now, note,
                      product_id, self.store_id, d['delivery_date'],
                      product_id, self.store_id))
            db.conn.commit()
            db.close()
        except Exception as e:
            logger.warning(f"  [{product_id}] Verification update failed: {e}")

    # ── Query helpers ─────────────────────────────────────────────────

    def get_latest_baseline(self, product_id: str) -> List[Dict]:
        """Get the most recent baseline snapshot for a product."""
        try:
            db = get_database()
            db.cursor.execute("""
                SELECT delivery_date, fo_value, so_value, adj_value,
                       cell_status, mlp_wrote_adj, verified,
                       verification_note, run_id, scrape_date
                FROM mlp_order_baseline
                WHERE product_id = %s AND store_id = %s
                  AND scrape_date = (
                      SELECT MAX(scrape_date)
                      FROM mlp_order_baseline
                      WHERE product_id = %s AND store_id = %s
                  )
                ORDER BY column_index
            """, (product_id, self.store_id, product_id, self.store_id))
            rows = db.cursor.fetchall()
            db.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"get_latest_baseline failed: {e}")
            return []

    def get_verification_history(self, product_id: str = None,
                                 days: int = 7) -> List[Dict]:
        """Get recent verification results for dashboard display."""
        try:
            db = get_database()
            if product_id:
                db.cursor.execute("""
                    SELECT product_id, delivery_date, mlp_wrote_adj,
                           fo_value, so_value, adj_value, cell_status,
                           verified, verification_note, verified_at,
                           run_id, scrape_date
                    FROM mlp_order_baseline
                    WHERE product_id = %s
                      AND mlp_wrote_adj IS NOT NULL
                      AND scrape_date >= CURRENT_DATE - INTERVAL '%s days'
                    ORDER BY scrape_date DESC, delivery_date
                """, (product_id, days))
            else:
                db.cursor.execute("""
                    SELECT product_id, delivery_date, mlp_wrote_adj,
                           fo_value, so_value, adj_value, cell_status,
                           verified, verification_note, verified_at,
                           run_id, scrape_date
                    FROM mlp_order_baseline
                    WHERE mlp_wrote_adj IS NOT NULL
                      AND scrape_date >= CURRENT_DATE - INTERVAL '%s days'
                    ORDER BY scrape_date DESC, product_id, delivery_date
                """, (days,))
            rows = db.cursor.fetchall()
            db.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"get_verification_history failed: {e}")
            return []


# ── CLI entry point ──────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='Per-Product HUB Scraper — Baseline Logger & Verification'
    )
    parser.add_argument('--hash', required=True, help='HUB hash token')
    parser.add_argument('--run-id', help='Pipeline run ID (auto-generated if omitted)')
    parser.add_argument('--verify-only', action='store_true',
                        help='Only verify previous run, do not log new baseline')
    parser.add_argument('--dry-run', action='store_true',
                        help='Scrape and print results without writing to DB')
    parser.add_argument('--no-headless', action='store_true',
                        help='Run with visible browser')
    parser.add_argument('--product', action='append', dest='products',
                        help='Scrape specific product SKU (repeatable, e.g., --product 500101 --product 500107)')
    parser.add_argument('--list-products', action='store_true',
                        help='List all MLP-enabled products from database and exit')
    parser.add_argument('--store-id', default=DEFAULT_INTERNAL_STORE_ID,
                        help=f'Internal store ID (default: {DEFAULT_INTERNAL_STORE_ID})')
    parser.add_argument('--hub-store-id', default=DEFAULT_HUB_STORE_ID,
                        help=f'HUB store ID (default: {DEFAULT_HUB_STORE_ID})')
    parser.add_argument('--verbose', '-v', action='store_true')

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format='%(asctime)s [%(name)s] %(levelname)s: %(message)s',
        stream=sys.stderr,
    )

    # List products mode — no Selenium needed
    if args.list_products:
        products = load_mlp_products(args.store_id, args.products)
        if not products:
            print("No MLP-enabled products found.", file=sys.stderr)
            sys.exit(1)
        print(f"\nMLP-Enabled Products ({len(products)}):\n")
        print(f"  {'SKU':<10} {'Lead':<6} {'Extend':<8} {'Name'}")
        print(f"  {'─'*10} {'─'*6} {'─'*8} {'─'*40}")
        for p in products:
            ext = 'YES' if p['extend_weeks'] else 'no'
            print(f"  {p['product_id']:<10} {p['lead_time_days']:<6} {ext:<8} {p['product_name']}")
        print()
        return

    run_id = args.run_id or f"RUN-{get_mst_today().isoformat()}-{datetime.now(MST).strftime('%H%M')}"
    headless = not args.no_headless

    mst_now = datetime.now(MST)
    print(f"Per-Product HUB Scraper — {mst_now.strftime('%Y-%m-%d %H:%M:%S MST')}", file=sys.stderr)
    print(f"Run ID: {run_id}", file=sys.stderr)
    print(f"Mode: {'verify-only' if args.verify_only else 'scrape+log'}", file=sys.stderr)
    print(f"Store: {args.hub_store_id} (internal: {args.store_id})", file=sys.stderr)

    # Show which products will be scraped
    preview = load_mlp_products(args.store_id, args.products)
    if not preview:
        print("ERROR: No MLP-enabled products found in database", file=sys.stderr)
        sys.exit(1)
    skus = [p['product_id'] for p in preview]
    print(f"Products: {', '.join(skus)} ({len(skus)} total)", file=sys.stderr)

    # Import and initialize Selenium scraper
    from custom_selenium_order_hub_tools import OrderHubScraper

    hub_url = f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={args.hash}"
    hub_scraper = OrderHubScraper(headless=headless, hub_url=hub_url)

    try:
        hub_scraper.setup_driver()
        hub_scraper.navigate_to_ordering_hub()
        time.sleep(8)

        hub_scraper.switch_to_store(args.hub_store_id)
        time.sleep(5)

        driver = hub_scraper.driver
        pps = PerProductScraper(store_id=args.store_id,
                                hub_store_id=args.hub_store_id)

        if args.verify_only:
            result = pps.verify_previous_run(driver, hub_scraper, args.products)
            print(json.dumps(result, indent=2, default=str))
        else:
            if not args.dry_run:
                result = pps.scrape_and_log(driver, run_id, hub_scraper,
                                            product_ids=args.products)
            else:
                # Dry run: scrape but don't log
                products = load_mlp_products(args.store_id, args.products)
                result = {'run_id': run_id, 'products': {}, 'dry_run': True}
                for pc in products:
                    pid = pc['product_id']
                    hub_scraper.search_product(pid)
                    time.sleep(2)
                    scrape = pps.scrape_product(driver, pid, pc, hub_scraper)
                    result['products'][pid] = scrape

            print(json.dumps(result, indent=2, default=str))

    except Exception as e:
        import traceback
        print(f"ERROR: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    finally:
        try:
            hub_scraper.close()
        except:
            pass


if __name__ == "__main__":
    main()
