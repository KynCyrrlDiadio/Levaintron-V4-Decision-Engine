#!/usr/bin/env python3
"""
HUB Store Scraper — Full-Store Grid Snapshot

Scrapes ALL products for a single HUB store in the current week and stores
each product × date cell as a row in `hub_store_snapshots`.

Designed to reuse the existing Chrome session from the main pipeline (no
second driver).  Can also run standalone.

Architecture:
  - Works with either a raw Selenium WebDriver OR an OrderHubScraper instance
    (accesses .driver internally)
  - Pagination: selects 35 items/page, steps through chevron_right until
    last page — same pattern as the Route 7001 FO scraper
  - Column headers extracted dynamically via regex on page body text
  - Trims to exactly 14 calendar days from today (HUB shows up to 16)
  - JS injection extracts FO/SO/ADJ from div.cell.fo / div.cell.so / div.cell.adj
    skipping decorative spans (.case-count, .tray-rounding)

Usage — inside pipeline (reuse driver):
    from hub_store_scraper import HubStoreScraper
    store_scraper = HubStoreScraper()
    result = store_scraper.scrape(scraper.driver, store_id='70012004')
    print(f"Scraped {result['total_rows']} cells across {result['total_products']} products")

Usage — standalone:
    python -m Application_env.ai_orchestrator.hub_store_scraper \
        --store-id 70012004 --headless
"""

import re
import sys
import time
import json
import logging
import argparse
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any

import pytz

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database
from Application_env.ai_orchestrator.baseline_scraper import classify_cell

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


MARKET_DEMO_STORE_ID   = '70012004'
MARKET_DEMO_STORE_NAME = 'MARKET DEMO'

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS hub_store_snapshots (
    id            SERIAL PRIMARY KEY,
    snap_id       VARCHAR(50)   NOT NULL,
    snap_date     DATE          NOT NULL,
    hub_week     INTEGER,
    store_id      VARCHAR(20)   NOT NULL,
    product_code  VARCHAR(30)   NOT NULL,
    product_name  VARCHAR(200),
    delivery_date DATE          NOT NULL,
    fo_value      INTEGER       NOT NULL DEFAULT 0,
    so_value      INTEGER       NOT NULL DEFAULT 0,
    adj_value     INTEGER       NOT NULL DEFAULT 0,
    cell_status   VARCHAR(20)   NOT NULL DEFAULT 'unknown',
    created_at    TIMESTAMP     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_oss_snap_id
    ON hub_store_snapshots (snap_id);

CREATE INDEX IF NOT EXISTS idx_oss_store_date
    ON hub_store_snapshots (store_id, snap_date);

CREATE INDEX IF NOT EXISTS idx_oss_product
    ON hub_store_snapshots (product_code, snap_date);

CREATE TABLE IF NOT EXISTS hub_store_scrape_log (
    id              SERIAL PRIMARY KEY,
    snap_id         VARCHAR(50) NOT NULL,
    snap_date       DATE        NOT NULL,
    store_id        VARCHAR(20) NOT NULL,
    hub_week       INTEGER,
    total_products  INTEGER     DEFAULT 0,
    total_rows      INTEGER     DEFAULT 0,
    pages_scraped   INTEGER     DEFAULT 0,
    duration_sec    FLOAT,
    success         BOOLEAN     NOT NULL DEFAULT FALSE,
    error           TEXT,
    created_at      TIMESTAMP   NOT NULL DEFAULT NOW()
);
"""


JS_EXTRACT_ALL_PRODUCTS = """
(function() {
    var results = [];
    var items = document.querySelectorAll('.item');

    items.forEach(function(item) {
        var nameEl = item.querySelector('.value span, .name span');
        if (!nameEl) return;
        var name = nameEl.textContent.trim();

        // Skip aggregate rows
        if (name === 'Grand Totals') return;
        if (name.toLowerCase().startsWith('totals -') ||
            name.toLowerCase().startsWith('totals-')  ||
            name.toLowerCase().startsWith('total -')  ||
            name.toLowerCase() === 'totals') return;

        // Product code — UPC-SKU pattern e.g. "000000002512 - 500103"
        var productCode = '';
        var pTags = item.querySelectorAll('p');
        for (var i = 0; i < pTags.length; i++) {
            var pText = pTags[i].textContent.trim();
            if (pText.match(/^\\d{6,14}\\s*-\\s*\\d+$/)) {
                productCode = pText;
                break;
            }
        }
        // Fallback: search all elements for UPC-SKU
        if (!productCode) {
            var allEls = item.querySelectorAll('*');
            for (var i = 0; i < allEls.length; i++) {
                var el = allEls[i];
                if (el.children.length > 0 && el.tagName !== 'SPAN') continue;
                var m = el.textContent.trim().match(/(\\d{6,14})\\s*-\\s*(\\d{3,10})/);
                if (m) { productCode = m[0]; break; }
            }
        }

        if (!productCode) return;   // skip rows without a valid product code

        // Extract cell values — skip decorative spans
        function extractCol(cssClass) {
            var vals = [];
            item.querySelectorAll('div.cell.' + cssClass).forEach(function(cell) {
                var span = cell.querySelector('span:not(.case-count):not(.tray-rounding)');
                vals.push(span ? (parseInt(span.textContent.trim()) || 0) : 0);
            });
            return vals;
        }

        var fo_vals  = extractCol('fo');
        var so_vals  = extractCol('so');
        var adj_vals = extractCol('adj');

        if (fo_vals.length === 0) return;

        results.push({
            name: name,
            code: productCode,
            fo:   fo_vals,
            so:   so_vals,
            adj:  adj_vals
        });
    });
    return results;
})();
"""


def _get_raw_driver(driver_or_scraper):
    """
    Accept either a raw Selenium WebDriver or an OrderHubScraper instance.
    Returns the underlying selenium driver.
    """
    if hasattr(driver_or_scraper, 'driver'):
        return driver_or_scraper.driver
    return driver_or_scraper


def extract_column_headers(driver) -> List[str]:
    """
    Parse date column headers from the HUB page body text.
    HUB format: "Mar-14 Sat", "Apr-01 Wed"
    Falls back to computed today+14 dates if parsing fails.
    """
    try:
        page_text = driver.find_element('tag name', 'body').text
        date_pat  = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(\d{1,2})\s+(Sun|Mon|Tue|Wed|Thu|Fri|Sat)'
        matches   = re.findall(date_pat, page_text)
        wk_matches = re.findall(r'Week\s*(\d+)\s*Totals?', page_text)

        if matches:
            yr = datetime.now(MST).year
            mmap = {
                'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4,  'May': 5,  'Jun': 6,
                'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12
            }
            headers, seen = [], set()
            for m, d, _ in matches[:7]:
                hd = _hub_header_date(mmap[m], d)
                if hd is None: continue
                ds = hd.strftime('%Y-%m-%d')
                if ds not in seen: headers.append(ds); seen.add(ds)
            if wk_matches:
                headers.append(f"Week{wk_matches[0]}_Total")
            for m, d, _ in matches[7:14]:
                hd = _hub_header_date(mmap[m], d)
                if hd is None: continue
                ds = hd.strftime('%Y-%m-%d')
                if ds not in seen: headers.append(ds); seen.add(ds)
            if len(wk_matches) > 1:
                headers.append(f"Week{wk_matches[1]}_Total")
            logger.debug(f"  [StoreScraper] Headers: {headers}")
            return headers

    except Exception as e:
        logger.debug(f"  [StoreScraper] Header parse fallback: {e}")

    today = datetime