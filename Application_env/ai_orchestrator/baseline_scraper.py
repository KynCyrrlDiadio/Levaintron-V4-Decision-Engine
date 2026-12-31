#!/usr/bin/env python3
"""
Baseline Scraper — HUB Grid State Monitor

After each pipeline read, snapshots all HUB grid values (F.O., S.O., ADJ) for
the product/store into the database.  On subsequent runs, diffs against the
prior snapshot and alerts on any cell that changed outside of what this pipeline
wrote.

Also provides a live DOM scrape method (scrape_live_grid) that extracts SO/ADJ/FO
directly from div.cell.so / div.cell.adj / div.cell.fo via JS injection — the
same technique proven in the Route 7001 FO scraper.  This gives an independent
verification path that doesn't rely on the pipeline's own read_pipeline() parser.

Cell status classification (from HUB FO scraper):
  COMMITTED   — SO + ADJ == FO  (grey, locked by carrier)
  UNCOMMITTED — SO == 0 and ADJ == 0 and FO > 0
  ADJUSTED    — ADJ != 0 (MLP or human wrote something)
  EMPTY       — all zeros

Usage:
    scraper = BaselineScraper(store_id='70012004')
    scraper.snapshot(product_id, pipeline_data, run_id)
    alerts = scraper.check_unexpected_changes(product_id, run_id)
    for alert in alerts:
        logger.warning(f"[BASELINE ALERT] {alert}")

    # Independent live DOM scrape:
    live = scraper.scrape_live_grid(selenium_driver, product_id='500101')
"""

import re
import sys
import logging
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


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS hub_grid_snapshots (
    id            SERIAL PRIMARY KEY,
    run_id        VARCHAR(50)  NOT NULL,
    product_id    VARCHAR(20)  NOT NULL,
    store_id      VARCHAR(20)  NOT NULL,
    snap_date     DATE         NOT NULL,
    delivery_date DATE         NOT NULL,
    cell_type     VARCHAR(20)  NOT NULL,
    fo_value      INTEGER      NOT NULL DEFAULT 0,
    so_value      INTEGER      NOT NULL DEFAULT 0,
    adj_value     INTEGER      NOT NULL DEFAULT 0,
    cell_status   VARCHAR(20)  NOT NULL DEFAULT 'unknown',
    column_index  INTEGER,
    created_at    TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ogs_product_store_date
    ON hub_grid_snapshots (product_id, store_id, snap_date);

CREATE INDEX IF NOT EXISTS idx_ogs_run_id
    ON hub_grid_snapshots (run_id);
"""

MIGRATE_ADD_COLUMNS_SQL = """
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='hub_grid_snapshots' AND column_name='so_value'
    ) THEN
        ALTER TABLE hub_grid_snapshots ADD COLUMN so_value INTEGER NOT NULL DEFAULT 0;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='hub_grid_snapshots' AND column_name='cell_status'
    ) THEN
        ALTER TABLE hub_grid_snapshots ADD COLUMN cell_status VARCHAR(20) NOT NULL DEFAULT 'unknown';
    END IF;
END$$;
"""


def classify_cell(so: int, adj: int, fo: int) -> str:
    """
    Classify an HUB grid cell into one of four states.
    Ported from Route 7001 FO scraper cell comparison logic.

      COMMITTED   — SO + ADJ == FO  (grey cell, locked by carrier)
      ADJUSTED    — ADJ != 0        (MLP or human has written a value)
      UNCOMMITTED — SO==0, ADJ==0, FO>0  (white cell, not yet locked)
      EMPTY       — all zeros
    """
    if so == 0 and adj == 0 and fo == 0:
        return 'empty'
    if adj != 0:
        return 'adjusted'
    if so + adj == fo:
        return 'committed'
    return 'uncommitted'


def get_extra_days_needed() -> int:
    """
    How many extra days from the next HUB week view are needed to maintain a
    full 14-day rolling window from today.

    HUB weeks run Sunday(0)–Saturday(6).
    On Sunday  → Hub auto-advances → 0 extra days needed.
    On Monday  → 1 day passed (Sun) → need 1 extra from Week N+2.
    ...
    On Saturday → 6 days passed → need 6 extra.

    Used by the rye-bread week-paginator logic (7-day lead time needs two-week
    lookahead on Mon-Sat).
    """
    today = datetime.now(MST).date()
    python_weekday = today.weekday()
    hub_day = (python_weekday + 1) % 7
    return hub_day


def extract_column_headers_from_driver(driver) -> List[str]:
    """
    Extract actual date column headers dynamically from the live HUB page
    using regex on body text.  Falls back to today+14 if parsing fails.

    HUB date format in page text: "Mar-14 Sat" / "Apr-01 Wed"
    Ported from Route 7001 FO scraper extract_column_headers().
    """
    try:
        import time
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
            logger.debug(f"  [Baseline] Extracted {len(headers)} column headers from DOM")
            return headers

    except Exception as e:
        logger.debug(f"  [Baseline] extract_column_headers fallback: {e}")

    today = datetime.now(MST).date()
    current_week = today.isocalendar()[1]
    headers = []
    for i in range(7):
        headers.append((today + timedelta(days=i)).strftime('%Y-%m-%d'))
    headers.append(f'Week{current_week}_Total')
    for i in range(7, 14):
        headers.append((today + timedelta(days=i)).strftime('%Y-%m-%d'))
    headers.append(f'Week{current_week + 1}_Total')
    return headers


JS_EXTRACT_PRODUCT = """
return (function(targetSku) {
    var result = {found: false, product_name: '', product_code: '', cells: []};
    var items = document.querySelectorAll('.item');

    for (var idx = 0; idx < items.length; idx++) {
        var item = items[idx];

        // Skip Grand Totals and Totals rows
        var nameEl = item.querySelector('.value span, .name span');
        if (!nameEl) continue;
        var name = nameEl.textContent.trim();
        if (name === 'Grand Totals' || name.toLowerCase().startsWith('totals')) continue;

        // Find product code (UPC-SKU pattern)
        var productCode = '';
        var pTags = item.querySelectorAll('p');
        for (var i = 0; i < pTags.length; i++) {
            var pText = pTags[i].textContent.trim();
            if (pText.match(/^\\d{6,14}\\s*-\\s*\\d+$/)) {
                productCode = pText;
                break;
            }
        }

        // If targetSku provided, only process the matching product
        if (targetSku && productCode && !productCode.includes(targetSku)) continue;

        // Extract FO values using div.cell.fo
        // Skip case-count and tray-rounding spans — they are decorative badges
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

        if (targetSku) break;  // Found our product — stop
    }
    return result;
})(arguments[0]);
"""


class BaselineScraper:
    """
    Modular per-product HUB grid state monitor.
    Snapshots the full grid after each read_pipeline() call.
    Diffs against the previous snapshot to detect unexpected changes.

    Also provides scrape_live_grid() for a live DOM extraction path
    independent of the pipeline's parser (uses JS injection).
    """

    def __init__(self, store_id: str = '70012004'):
        self.store_id = store_id
        self._ensure_table()

    def _ensure_table(self):
        try:
            db = get_database()
            db.cursor.execute(CREATE_TABLE_SQL)
            db.cursor.execute(MIGRATE_ADD_COLUMNS_SQL)
            db.conn.commit()
            db.close()
        except Exception as e:
            logger.warning(f"[BaselineScraper] Table ensure failed: {e}")

    def snapshot(self, product_id: str, pipeline_data: Dict, run_id: str) -> Dict:
        """
        Snapshot all HUB grid cells from pipeline_data into hub_grid_snapshots.

        Captures:
          - delivered_dates  (past/today — already locked)
          - locked_dates     (future, locked by carrier)
          - adjustable_dates (future, still editable)

        Each cell is classified (committed / adjusted / uncommitted / empty)
        using SO + ADJ vs FO logic from the Route 7001 FO scraper.

        Returns dict with success flag and count of rows inserted.
        """
        if not pipeline_data or not pipeline_data.get('success'):
            return {'success': False, 'error': 'Invalid pipeline_data'}

        today = date.today()
        rows = []

        for d in pipeline_data.get('delivered_dates', []):
            fo  = d.get('fo_value', 0)
            so  = d.get('so_value', 0)
            adj = d.get('adj_value', 0)
            rows.append((
                run_id, product_id, self.store_id, today,
                d['date'], 'delivered',
                fo, so, adj, classify_cell(so, adj, fo),
                d.get('column_index') or d.get('date_position'),
            ))

        for date_str, info in pipeline_data.get('locked_dates', {}).items():
            fo  = info.get('fo_value', 0)
            so  = info.get('so_value', 0)
            adj = 0
            rows.append((
                run_id, product_id, self.store_id, today,
                date_str, 'locked',
                fo, so, adj, classify_cell(so, adj, fo),
                info.get('column_index'),
            ))

        for d in pipeline_data.get('adjustable_dates', []):
            fo  = d.get('fo_value', 0)
            so  = d.get('so_value', 0)
            adj = d.get('current_adj', 0)
            rows.append((
                run_id, product_id, self.store_id, today,
                d['date'], 'adjustable',
                fo, so, adj, classify_cell(so, adj, fo),
                d.get('column_index'),
            ))

        if not rows:
            return {'success': True, 'inserted': 0, 'message': 'No cells to snapshot'}

        try:
            db = get_database()
            db.cursor.executemany("""
                INSERT INTO hub_grid_snapshots
                    (run_id, product_id, store_id, snap_date,
                     delivery_date, cell_type,
                     fo_value, so_value, adj_value, cell_status, column_index)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, rows)
            db.conn.commit()
            db.close()
            logger.info(f"  [Baseline] Snapshot saved: {len(rows)} cells for {product_id} (run={run_id})")
            return {'success': True, 'inserted': len(rows)}
        except Exception as e:
            logger.warning(f"  [Baseline] Snapshot failed for {product_id}: {e}")
            return {'success': False, 'error': str(e)}

    def scrape_live_grid(self, driver, product_id: str) -> Dict:
        """
        Live DOM scrape — extracts SO/ADJ/FO for the given product_id SKU
        directly from the current HUB page via JS injection.

        Uses div.cell.fo / div.cell.so / div.cell.adj selectors and skips
        decorative spans (case-count, tray-rounding) to get the real values.
        Ported from Route 7001 FO scraper extract_products_fo_direct().

        The driver must already be on the correct HUB store page with the
        product visible (caller should run search_product(product_id) first).

        Returns:
            {
              'success': bool,
              'product_code': str,
              'product_name': str,
              'headers': [date_str, ...],
              'cells': [{'col_index', 'date', 'fo', 'so', 'adj', 'cell_status'}, ...]
            }
        """
        try:
            headers = extract_column_headers_from_driver(driver)
            raw = driver.execute_script(JS_EXTRACT_PRODUCT, product_id)

            if raw is None:
                return {
                    'success': False,
                    'error': f'JS_EXTRACT_PRODUCT returned None for {product_id} — execute_script failed',
                    'product_id': product_id,
                }

            if not raw.get('found'):
                return {'success': False, 'error': f'Product {product_id} not found in DOM'}

            enriched_cells = []
            for cell in raw.get('cells', []):
                col = cell['col_index']
                header = headers[col] if col < len(headers) else f'col_{col}'
                is_week_total = 'Week' in header
                fo, so, adj = cell['fo'], cell['so'], cell['adj']
                enriched_cells.append({
                    'col_index':   col,
                    'date':        header,
                    'is_week_total': is_week_total,
                    'fo':          fo,
                    'so':          so,
                    'adj':         adj,
                    'cell_status': classify_cell(so, adj, fo),
                })

            logger.info(
                f"  [Baseline] Live DOM scrape: {len(enriched_cells)} cells for {product_id}"
            )
            return {
                'success':      True,
                'product_code': raw.get('product_code', ''),
                'product_name': raw.get('product_name', ''),
                'headers':      headers,
                'cells':        enriched_cells,
                'extra_days_needed': get_extra_days_needed(),
            }

        except Exception as e:
            logger.warning(f"  [Baseline] scrape_live_grid failed for {product_id}: {e}")
            return {'success': False, 'error': str(e)}

    def get_previous_snapshot(self, product_id: str, exclude_run_id: str) -> List[Dict]:
        """
        Fetch the most recent prior snapshot for this product/store,
        excluding the current run.
        Returns list of cell dicts.
        """
        try:
            db = get_database()
            db.cursor.execute("""
                SELECT delivery_date, cell_type,
                       fo_value, so_value, adj_value, cell_status,
                       column_index, run_id, snap_date
                FROM hub_grid_snapshots
                WHERE product_id = %s
                  AND store_id   = %s
                  AND run_id    != %s
                  AND snap_date = (
                      SELECT MAX(snap_date)
                      FROM hub_grid_snapshots
                      WHERE product_id = %s
                        AND store_id   = %s
                        AND run_id    != %s
                  )
                ORDER BY delivery_date
            """, (product_id, self.store_id, exclude_run_id,
                  product_id, self.store_id, exclude_run_id))
            rows = db.cursor.fetchall()
            db.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"  [Baseline] get_previous_snapshot failed: {e}")
            return []

    def get_pipeline_writes(self, product_id: str, run_id: str) -> List[str]:
        """
        Return list of delivery_date strings that this pipeline run wrote to
        (ORDER decisions with final_decision > 0 in mlp_order_log).
        """
        try:
            db = get_database()
            db.cursor.execute("""
                SELECT DISTINCT delivery_date::text
                FROM mlp_order_log
                WHERE product_id = %s
                  AND run_id     = %s
                  AND final_decision > 0
            """, (product_id, run_id))
            rows = db.cursor.fetchall()
            db.close()
            return [r['delivery_date'] for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"  [Baseline] get_pipeline_writes failed: {e}")
            return []

    def check_unexpected_changes(self, product_id: str, run_id: str) -> List[str]:
        """
        Compare current snapshot against the previous one.
        Return a list of alert strings for any cell that changed
        and was NOT written by this pipeline run.

        Typical alerts:
          - Mystery ADJ appeared on a date the MLP didn't touch
          - F.O. changed on a locked cell (HUB state change)
          - ADJ zeroed out on a date the MLP had previously written
          - Cell status flip: COMMITTED → UNCOMMITTED (unexpected unlock)
        """
        prev = self.get_previous_snapshot(product_id, exclude_run_id=run_id)
        if not prev:
            logger.info(f"  [Baseline] No prior snapshot for {product_id} — establishing baseline")
            return []

        pipeline_wrote = self.get_pipeline_writes(product_id, run_id)

        try:
            db = get_database()
            db.cursor.execute("""
                SELECT delivery_date, cell_type,
                       fo_value, so_value, adj_value, cell_status, column_index
                FROM hub_grid_snapshots
                WHERE product_id = %s
                  AND store_id   = %s
                  AND run_id     = %s
                ORDER BY delivery_date
            """, (product_id, self.store_id, run_id))
            rows = db.cursor.fetchall()
            db.close()
            current = {str(r['delivery_date']): dict(r) for r in rows}
        except Exception as e:
            logger.warning(f"  [Baseline] get_current_snapshot failed: {e}")
            return []

        prev_by_date = {str(r['delivery_date']): r for r in prev}

        alerts = []
        for date_str, curr in current.items():
            if date_str not in prev_by_date:
                continue

            p = prev_by_date[date_str]
            fo_changed     = curr['fo_value']    != p['fo_value']
            adj_changed    = curr['adj_value']   != p['adj_value']
            status_changed = curr.get('cell_status', 'unknown') != p.get('cell_status', 'unknown')

            if not fo_changed and not adj_changed and not status_changed:
                continue

            if date_str in pipeline_wrote:
                continue

            changes = []
            if fo_changed:
                changes.append(f"F.O. {p['fo_value']}→{curr['fo_value']}")
            if adj_changed:
                changes.append(f"ADJ {p['adj_value']}→{curr['adj_value']}")
            if status_changed:
                changes.append(
                    f"status {p.get('cell_status','?')}→{curr.get('cell_status','?')}"
                )

            cell_type = curr.get('cell_type', '?')
            alert = (
                f"{product_id} | {date_str} ({cell_type}) | "
                f"UNEXPECTED CHANGE: {', '.join(changes)} "
                f"[pipeline did not write this date]"
            )
            alerts.append(alert)

        if alerts:
            logger.warning(f"  [Baseline] {len(alerts)} unexpected change(s) detected for {product_id}")
        else:
            logger.info(f"  [Baseline] Grid state clean — no unexpected changes for {product_id}")

        return alerts

    def get_recent_alerts(self, product_id: str = None, days: int = 7) -> List[Dict]:
        """
        Query recent unexpected changes by comparing consecutive snapshots.
        Used by the dashboard API to surface alerts.
        Returns list of dicts describing each detected change.
        """
        try:
            db = get_database()
            base_where = "a.snap_date >= CURRENT_DATE - INTERVAL '%s days'"
            base_change = "(a.fo_value != b.fo_value OR a.adj_value != b.adj_value OR a.cell_status != b.cell_status)"
            select = """
                SELECT a.product_id, a.delivery_date, a.cell_type,
                       a.fo_value  AS fo_after,   b.fo_value  AS fo_before,
                       a.so_value  AS so_after,   b.so_value  AS so_before,
                       a.adj_value AS adj_after,  b.adj_value AS adj_before,
                       a.cell_status AS status_after, b.cell_status AS status_before,
                       a.snap_date, a.run_id
                FROM hub_grid_snapshots a
                JOIN hub_grid_snapshots b
                  ON  a.product_id    = b.product_id
                  AND a.store_id      = b.store_id
                  AND a.delivery_date = b.delivery_date
                  AND a.snap_date     > b.snap_date
                  AND b.snap_date = (
                      SELECT MAX(snap_date)
                      FROM hub_grid_snapshots
                      WHERE product_id    = b.product_id
                        AND store_id      = b.store_id
                        AND delivery_date = b.delivery_date
                        AND snap_date     < a.snap_date
                  )
            """
            if product_id:
                db.cursor.execute(
                    f"{select} WHERE a.product_id = %s AND {base_where} AND {base_change}"
                    f" ORDER BY a.snap_date DESC, a.delivery_date",
                    (product_id, days)
                )
            else:
                db.cursor.execute(
                    f"{select} WHERE {base_where} AND {base_change}"
                    f" ORDER BY a.snap_date DESC, a.delivery_date",
                    (days,)
                )
            rows = db.cursor.fetchall()
            db.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"  [Baseline] get_recent_alerts failed: {e}")
            return []
