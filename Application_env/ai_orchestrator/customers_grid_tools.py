#!/usr/bin/env python3
"""
Customers-grid tooling for the HUB ordering hub (route view, one product,
all stores stacked) — used by the Tray Balancer service.

Why a separate module: the existing OrderHubScraper locates cells by a
page-wide column index and takes the FIRST ADJ cell in that column. That is
correct on the Products view (one store, one product row) and wrong here,
where every date column holds one ADJ cell per customer. Everything that is
not row-scoped (driver, Bot-check handling, week dropdown, submit + dialogs,
verify-and-retry pattern) is inherited untouched.

Navigation (selectors captured from the live portal 2026-10-25):
  Customers tab      a[routerlink="/ordering-hub/customers"]
  Route select       mat-select[formcontrolname="route"]
  Week select        mat-select[formcontrolname="week"]
  Product search     input[formcontrolname="product"]  (mat-autocomplete)
  Product option     .mat-mdc-autocomplete-panel mat-option  (<strong>SKU</strong> NAME)
  Items per page     paginator select near the text "Items per page" (5/10/25/35)
Grid cells reuse the Products-view classes (.div-content.day, .cell.so/.adj/.fo).
"""

import logging
import re
import time
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Tuple

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

try:
    from .custom_selenium_order_hub_tools import OrderHubScraper
    from .tray_balancer_math import (ColumnRow, plan_balance, FILLER_STORES,
                                     STORE_NAMES, TRAY_FACTOR_DEFAULT, PRODUCT_TRAY_FACTORS,
                                     expected_target_date, filler_stores_for, eligible_stores)
except ImportError:  # bare-script execution
    from custom_selenium_order_hub_tools import OrderHubScraper
    from tray_balancer_math import (ColumnRow, plan_balance, FILLER_STORES,
                                    STORE_NAMES, TRAY_FACTOR_DEFAULT, PRODUCT_TRAY_FACTORS,
                                    expected_target_date, filler_stores_for, eligible_stores)

logger = logging.getLogger(__name__)

__all__ = ['CustomersGridScraper', 'CustomersGridError']

SEL_CUSTOMERS_TAB = 'a[routerlink="/ordering-hub/customers"]'
SEL_ROUTE_SELECT = 'mat-select[formcontrolname="route"]'
SEL_WEEK_SELECT = 'mat-select[formcontrolname="week"]'
SEL_PRODUCT_INPUT = 'input[formcontrolname="product"]'
SEL_AUTOCOMPLETE_OPTION = '.mat-mdc-autocomplete-panel mat-option, .mat-autocomplete-panel mat-option'
SEL_DAY_COL = '.div-content.day'
SEL_DAY_COL_DATA = '.div-content.day:not(.totals)'
SEL_ITEM = 'div.item'
SEL_DETAILS_NAME = '.div-content.details .value > span'
SEL_TRAY_FACTOR = '.tray_factor'
SEL_CELL_SO = '.cell.so'
SEL_CELL_ADJ = '.cell.adj'
SEL_CELL_FO = '.cell.fo'
SEL_ADJ_ADJUSTABLE = '.cell.adj.adjustable'
STORE_ID_RE = re.compile(r'\b(\d{7,8})\b')
DATE_HEADER_RE = re.compile(r'([A-Za-z]{3})-\s*(\d{1,2})\s+([A-Za-z]{3})')
PAGE_SIZE_OPTIONS = {'5', '10', '25', '35'}


class CustomersGridError(RuntimeError):
    pass


def _int_or_zero(text: str) -> int:
    t = (text or '').strip().split('\n')[0].strip()
    return int(float(t)) if t and t.replace('-', '').replace('.', '').isdigit() else 0


def _cell_value_text(cell) -> str:
    """Numeric text of a grid cell. The F.O. cell renders
    <span>24</span><span class="tray-rounding green">20</span> and WebElement.text
    concatenates inline spans to '2420', so read the first non-decoration span."""
    try:
        spans = cell.find_elements(By.CSS_SELECTOR, 'span')
        for sp in spans:
            cls = sp.get_attribute('class') or ''
            if 'tray-rounding' in cls or 'variance' in cls:
                continue
            txt = (sp.text or '').strip()
            if txt:
                return txt
        if spans:
            return ''
    except Exception:
        pass
    return (cell.text or '').strip()


class CustomersGridScraper(OrderHubScraper):
    """Route-wide, one-product view of HUB with row-scoped reads and writes."""

    def __init__(self, headless=True, hub_url=None, user_data_dir=None, route: str = '7001'):
        super().__init__(headless=headless, hub_url=hub_url, user_data_dir=user_data_dir)
        self.route = route
        self.on_customers_page = False
        self.current_product = None
        self.current_product_label = None
        # The base-class store guard is meaningless here (no store switch happens).
        # Row-level guards in _find_customer_block / write_adj_for_store replace it.
        self.target_store_id = None

    # ── Navigation ─────────────────────────────────────────────────────────

    def _customers_url(self) -> str:
        return self.hub_url.replace('/ordering-hub/routes', '/ordering-hub/customers')

    def navigate_to_customers_page(self) -> bool:
        if self.on_customers_page:
            return True
        if not self.setup_driver():
            return False
        if not self.logged_in and not self.navigate_to_ordering_hub():
            return False
        try:
            tab = WebDriverWait(self.driver, 20).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, SEL_CUSTOMERS_TAB)))
            self.driver.execute_script("arguments[0].scrollIntoView(true);", tab)
            time.sleep(0.5)
            try:
                tab.click()
            except Exception:
                self.driver.execute_script("arguments[0].click();", tab)
            logger.info("Clicked Customers tab")
        except Exception as e:
            logger.warning(f"Customers tab click failed ({e}); loading URL directly")
            self.driver.get(self._customers_url())

        try:
            WebDriverWait(self.driver, 45).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SEL_PRODUCT_INPUT)))
        except Exception as e:
            logger.error(f"Customers page did not render product search: {e}")
            self._report_botcheck_block()
            return False
        time.sleep(1.5)  # no grid renders until a product is chosen, so no day-column wait here
        self.on_customers_page = True
        logger.info("Customers page ready")
        return True

    def _wait_for_overlays_gone(self, timeout: int = 30, label: str = '') -> bool:
        """Block until the grid's loading curtain (div.loading) and any CDK dialog
        backdrop are gone. Both intercept clicks: the curtain appears on every
        product switch / grid reload, the backdrop while a dialog is open."""
        end = time.time() + timeout
        last = ''
        while time.time() < end:
            blocking = []
            try:
                for el in self.driver.find_elements(By.CSS_SELECTOR, 'div.loading'):
                    if el.is_displayed():
                        blocking.append('loading')
                        break
                for el in self.driver.find_elements(By.CSS_SELECTOR, '.cdk-overlay-backdrop-showing'):
                    if el.is_displayed():
                        blocking.append('backdrop')
                        break
            except Exception:
                pass
            if not blocking:
                if last:
                    logger.info(f"{label or 'overlay wait'}: {last} cleared")
                return True
            if 'backdrop' in blocking and 'loading' not in blocking:
                # A stray dialog/backdrop with nothing loading — try to dismiss it.
                try:
                    self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.ESCAPE)
                except Exception:
                    pass
            last = '+'.join(blocking)
            time.sleep(0.5)
        logger.warning(f"{label or 'overlay wait'}: still blocked by {last} after {timeout}s")
        return False

    def _select_mat_option(self, select_el, wanted: str, label: str = '') -> bool:
        """Open a mat-select / mat-autocomplete trigger and click the option whose
        text equals `wanted`. Options live in a CDK overlay pane, not in the field."""
        current = (select_el.text or '').strip()
        if current.split('(')[0].strip() == wanted:
            logger.info(f"{label or 'select'} already at '{wanted}'")
            return True
        self._wait_for_overlays_gone(label=label)
        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", select_el)
        time.sleep(0.5)
        try:
            select_el.click()
        except Exception:
            self.driver.execute_script("arguments[0].click();", select_el)
        time.sleep(1)
        try:
            WebDriverWait(self.driver, 10).until(
                EC.visibility_of_element_located((By.CSS_SELECTOR, '.cdk-overlay-pane mat-option')))
        except Exception:
            logger.error(f"{label}: option overlay never appeared")
            return False
        for pane in self.driver.find_elements(By.CSS_SELECTOR, '.cdk-overlay-pane'):
            try:
                if not pane.is_displayed():
                    continue
                for opt in pane.find_elements(By.CSS_SELECTOR, 'mat-option'):
                    if (opt.text or '').strip().split('(')[0].strip() == wanted:
                        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", opt)
                        try:
                            opt.click()
                        except Exception:
                            self.driver.execute_script("arguments[0].click();", opt)
                        time.sleep(1.5)
                        logger.info(f"{label}: selected '{wanted}'")
                        return True
            except Exception:
                continue
        logger.error(f"{label}: option '{wanted}' not found in overlay")
        self.driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.ESCAPE)
        return False

    def ensure_route(self, route: str = None) -> bool:
        route = route or self.route
        try:
            sel = WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SEL_ROUTE_SELECT)))
        except Exception as e:
            logger.error(f"Route select not found: {e}")
            return False
        ok = self._select_mat_option(sel, route, label='Route')
        if ok:
            time.sleep(2)
        return ok

    def select_product(self, sku: str) -> bool:
        """Type the SKU into the autocomplete and click the option whose <strong> == SKU."""
        try:
            box = WebDriverWait(self.driver, 15).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, SEL_PRODUCT_INPUT)))
        except Exception as e:
            logger.error(f"Product search input not found: {e}")
            return False
        current_val = box.get_attribute('value') or ''
        if current_val.strip().startswith(sku):
            logger.info(f"Product {sku} already selected")
            self.current_product = sku
            return True
        # Remember the old grid so we can wait for it to be torn down after the switch.
        old_grid = self.driver.find_elements(By.CSS_SELECTOR, SEL_DAY_COL)
        old_first = old_grid[0] if old_grid else None
        self._wait_for_overlays_gone(label=f'product switch {sku}')
        try:
            box.click()
        except Exception as e:
            logger.warning(f"Search box click intercepted ({type(e).__name__}); focusing via JS")
            self.driver.execute_script("arguments[0].focus();", box)
        box.send_keys(Keys.CONTROL, 'a')
        box.send_keys(Keys.DELETE)
        time.sleep(0.5)
        box.send_keys(sku)
        try:
            WebDriverWait(self.driver, 15).until(
                EC.visibility_of_element_located((By.CSS_SELECTOR, SEL_AUTOCOMPLETE_OPTION)))
        except Exception:
            logger.error(f"Autocomplete panel never showed options for {sku}")
            return False
        time.sleep(0.8)
        picked = False
        for opt in self.driver.find_elements(By.CSS_SELECTOR, SEL_AUTOCOMPLETE_OPTION):
            try:
                strong = opt.find_element(By.TAG_NAME, 'strong').text.strip()
            except Exception:
                strong = (opt.text or '').strip().split()[0] if opt.text else ''
            if strong == sku:
                try:
                    opt.click()
                except Exception:
                    self.driver.execute_script("arguments[0].click();", opt)
                picked = True
                break
        if not picked:
            logger.error(f"No autocomplete option with SKU {sku}")
            return False
        if old_first is not None:
            try:
                WebDriverWait(self.driver, 15).until(EC.staleness_of(old_first))
                logger.info("Previous product grid torn down")
            except Exception:
                logger.warning("Previous grid still present 15 s after product switch — continuing")
        time.sleep(3)
        self._wait_for_page_ready(timeout=20)
        val = (self.driver.find_element(By.CSS_SELECTOR, SEL_PRODUCT_INPUT).get_attribute('value') or '')
        if not val.strip().startswith(sku):
            logger.error(f"Product input reads '{val}' after selection, expected {sku}")
            return False
        self.current_product = sku
        self.current_product_label = val.strip()
        logger.info(f"Product selected: {val.strip()}")
        return True

    def _verify_product_filter(self, sku: str) -> bool:
        try:
            val = self.driver.find_element(By.CSS_SELECTOR, SEL_PRODUCT_INPUT).get_attribute('value') or ''
            return val.strip().startswith(sku)
        except Exception:
            return False

    def _find_page_size_select(self):
        """Paginator 'Items per page' dropdown. Tries text anchor, then mat-paginator,
        then any mat-select whose value is one of the known page sizes."""
        candidates = []
        try:
            anchors = self.driver.find_elements(
                By.XPATH, "//*[contains(normalize-space(text()),'Items per page')]")
            for a in anchors:
                node = a
                for _ in range(4):
                    sels = node.find_elements(By.CSS_SELECTOR, 'mat-select, [role="combobox"]')
                    if sels:
                        candidates.extend(sels)
                        break
                    node = node.find_element(By.XPATH, '..')
        except Exception:
            pass
        candidates.extend(self.driver.find_elements(
            By.CSS_SELECTOR, 'mat-paginator mat-select, .mat-mdc-paginator-page-size mat-select'))
        for sel in self.driver.find_elements(By.CSS_SELECTOR, 'mat-select'):
            if (sel.text or '').strip() in PAGE_SIZE_OPTIONS:
                candidates.append(sel)
        for c in candidates:
            try:
                if c.is_displayed():
                    return c
            except Exception:
                continue
        return None

    def set_items_per_page(self, size: int = 35) -> bool:
        """The grid pages 10 customers at a time; Pantry Demo sits beyond page 1."""
        self._wait_for_overlays_gone(label='items per page')
        self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1)
        sel = self._find_page_size_select()
        if sel is None:
            logger.warning("Items-per-page select not found — grid may be truncated")
            return False
        ok = self._select_mat_option(sel, str(size), label='Items per page')
        if ok:
            time.sleep(2)
            self._wait_for_page_ready(timeout=15)
        self.driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(0.5)
        return ok

    def _range_label(self) -> str:
        try:
            el = self.driver.find_element(
                By.XPATH, "//*[contains(normalize-space(text()),' of ') and contains(normalize-space(text()),'-')]")
            return (el.text or '').strip()
        except Exception:
            return ''

    # ── Grid parsing ────────────────────────────────────────────────────────

    def parse_date_headers(self) -> Tuple[List[dict], set]:
        """Date header columns (page-wide, in order) + sequence positions of week-total columns."""
        headers, totals_pos = [], set()
        today = date.today()
        seq = -1
        for idx, col in enumerate(self.driver.find_elements(By.CSS_SELECTOR, SEL_DAY_COL)):
            text = (col.text or '').strip()
            if not text or 'bookmark' in text.lower():
                continue
            if col.find_elements(By.CSS_SELECTOR, SEL_CELL_FO) or col.find_elements(By.CSS_SELECTOR, SEL_CELL_SO):
                continue
            m = DATE_HEADER_RE.search(text)
            is_total = 'Week' in text or 'Totals' in text
            if not m and not is_total:
                continue
            seq += 1
            if is_total:
                totals_pos.add(seq)
                continue
            mon, day_num, dow = m.group(1), int(m.group(2)), m.group(3)
            try:
                d = datetime.strptime(f"{mon} {day_num} {today.year}", "%b %d %Y").date()
                if (d - today).days > 180:
                    d = d.replace(year=d.year - 1)
                elif (today - d).days > 180:
                    d = d.replace(year=d.year + 1)
            except ValueError:
                logger.warning(f"Unparseable date header '{text}'")
                continue
            try:
                x, w = col.location['x'], col.size['width']
            except Exception:
                x, w = None, None
            headers.append({'date': d, 'dow': dow, 'seq': seq, 'page_index': idx, 'x': x, 'w': w,
                            'is_current': 'current' in (col.get_attribute('class') or '')})
        logger.info(f"Date headers: {len(headers)} dates, {len(totals_pos)} total columns")
        return headers, totals_pos

    def _page_store_ids(self) -> List[str]:
        """Store ids in grid order, read ONLY from each row's details label
        ("70012004 FICTIONAL MARKET DEMO 4"). Body-text regexes also catch parent
        company numbers like "DEMO HOLDINGS LTD", so they are not used."""
        ids, seen = [], set()
        for span in self.driver.find_elements(By.CSS_SELECTOR, SEL_DETAILS_NAME):
            text = (span.text or '').strip()
            m = re.match(r'(\d{6,9})\b', text)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                ids.append(m.group(1))
        return ids

    def _find_customer_block(self, store_id: str, all_ids: List[str] = None):
        """The div.item whose details label starts with store_id (exactly one).
        Falls back to an ancestor walk from the label if the layout changes."""
        xpath = (f"//div[contains(concat(' ',normalize-space(@class),' '),' item ')]"
                 f"[.//div[contains(@class,'details')]//span[starts-with(normalize-space(text()),'{store_id}')]]")
        try:
            items = self.driver.find_elements(By.XPATH, xpath)
        except Exception:
            items = []
        if len(items) == 1:
            return items[0]
        if len(items) > 1:
            logger.warning(f"{len(items)} row blocks match store {store_id}; using none (ambiguous)")
            return None
        all_ids = all_ids or self._page_store_ids()
        others = [i for i in all_ids if i != store_id]
        try:
            labels = self.driver.find_elements(
                By.XPATH, f"//span[starts-with(normalize-space(text()),'{store_id}')]")
        except Exception:
            return None
        for label in labels:
            node = label
            for _ in range(10):
                try:
                    node = node.find_element(By.XPATH, '..')
                except Exception:
                    break
                if node.tag_name.lower() in ('body', 'html'):
                    break
                if not node.find_elements(By.CSS_SELECTOR, SEL_CELL_FO):
                    continue
                if any(o in (node.text or '') for o in others):
                    break
                return node
        return None

    def _block_data_cols(self, block) -> list:
        """Day columns of one customer row, excluding the two 'Week N Totals' columns.
        Prefers the direct children of the block's first div.row (the live layout
        div.item > div.row > .div-content.day) so a nested/duplicated sub-grid inside
        the same item cannot double the column count; falls back to any descendant."""
        direct = block.find_elements(
            By.XPATH, "./div[contains(concat(' ',normalize-space(@class),' '),' row ')][1]"
                      "/div[contains(concat(' ',normalize-space(@class),' '),' day ') "
                      "and not(contains(concat(' ',normalize-space(@class),' '),' totals '))]")
        cols = direct if direct else block.find_elements(By.CSS_SELECTOR, SEL_DAY_COL_DATA)
        return [c for c in cols
                if c.find_elements(By.CSS_SELECTOR, SEL_CELL_FO) or c.find_elements(By.CSS_SELECTOR, SEL_CELL_SO)]

    @staticmethod
    def _parse_cell_col(col) -> dict:
        so = adj = fo = 0
        adjustable = locked = False
        try:
            fo = _int_or_zero(_cell_value_text(col.find_element(By.CSS_SELECTOR, SEL_CELL_FO)))
        except Exception:
            pass
        try:
            so_cell = col.find_element(By.CSS_SELECTOR, SEL_CELL_SO)
            raw = _cell_value_text(so_cell)
            if not raw or not raw.replace('-', '').replace('.', '').isdigit():
                try:
                    raw = so_cell.find_element(By.TAG_NAME, 'input').get_attribute('value') or '0'
                except Exception:
                    raw = '0'
            so = _int_or_zero(raw)
        except Exception:
            pass
        try:
            adj_cell = col.find_element(By.CSS_SELECTOR, SEL_CELL_ADJ)
            cls = adj_cell.get_attribute('class') or ''
            has_filler = bool(col.find_elements(By.CSS_SELECTOR, '.filler-button'))
            if has_filler or 'unadjustable' in cls:
                locked = True
            elif 'adjustable' in cls:
                adjustable = True
            raw = _cell_value_text(adj_cell)
            if not raw or not raw.replace('-', '').replace('.', '').isdigit():
                try:
                    raw = adj_cell.find_element(By.TAG_NAME, 'input').get_attribute('value') or '0'
                except Exception:
                    raw = '0'
            adj = _int_or_zero(raw)
        except Exception:
            pass
        return {'so': so, 'adj': adj, 'fo': fo, 'adjustable': adjustable, 'locked': locked}

    def _align_cols(self, data_cols: list, headers: List[dict], totals_pos: set, who: str = '') -> list:
        """Data columns already exclude .totals, so they should map 1:1 onto date headers."""
        if len(data_cols) == len(headers):
            return list(data_cols)
        n_slots = len(headers) + len(totals_pos)
        if len(data_cols) == n_slots:  # totals class missing — fall back to header positions
            return [c for seq, c in enumerate(data_cols) if seq not in totals_pos]
        logger.warning(f"Column alignment{(' for ' + who) if who else ''}: block has {len(data_cols)} "
                       f"data cols, expected {len(headers)} — using the first {len(headers)}")
        return list(data_cols)[:len(headers)]

    def _align_grand_cols(self, cols: list, headers: List[dict], totals_pos: set) -> Optional[list]:
        """Map the Grand Totals row's day columns onto the date headers.

        Live DOM (captured 2026-11-08): the row is div.row.subline.totals holding
        16 .div-content.day columns for 14 dates + 2 week totals, and — unlike the
        customer rows — its week-total columns carry NO 'totals' class. Mapping
        values 1:1 onto headers therefore drifts one column right after every
        week boundary (Thu/Fri/Sat runs read Sun/Mon totals for Mon/Tue targets —
        the 2026-11-05..07 incident). Primary: match each header's x position
        (header and Grand Totals columns share the same layout grid). Fallback:
        column counts (1:1, or headers + week totals with the week slots dropped).
        None when neither fits: the caller aborts rather than guessing."""
        n_h, n_slots = len(headers), len(headers) + len(totals_pos)
        if all(h.get('x') is not None for h in headers) and len(cols) >= n_h:
            try:
                geo = [(c, c.location['x'], c.size['width']) for c in cols]
            except Exception:
                geo = []
            picked, used = [], set()
            for h in headers:
                tol = max(4, int((h.get('w') or 0) * 0.25))
                hit = [i for i, (_, x, _) in enumerate(geo) if i not in used and abs(x - h['x']) <= tol]
                if len(hit) != 1:
                    picked = []
                    break
                used.add(hit[0]); picked.append(geo[hit[0]][0])
            if len(picked) == n_h:
                by_count = (list(cols) if len(cols) == n_h else
                            [c for seq, c in enumerate(cols) if seq not in totals_pos] if len(cols) == n_slots else None)
                if by_count is not None and by_count != picked:
                    logger.warning("Grand Totals: geometry and column-count alignment disagree — using geometry")
                return picked
            logger.warning(f"Grand Totals: geometry alignment failed ({len(cols)} cols vs {n_h} headers); "
                           f"falling back to column counts")
        if len(cols) == n_h:
            return list(cols)
        if len(cols) == n_slots:
            return [c for seq, c in enumerate(cols) if seq not in totals_pos]
        logger.error(f"Grand Totals: {len(cols)} day columns cannot be aligned with {n_h} date headers "
                     f"(+{len(totals_pos)} week totals) — refusing to guess")
        return None

    def read_grand_totals(self, headers: List[dict], totals_pos: set) -> Optional[Dict[str, int]]:
        try:
            anchors = self.driver.find_elements(By.XPATH, "//*[contains(normalize-space(text()),'Grand Totals')]")
            for a in anchors:
                node = a
                for _ in range(8):
                    node = node.find_element(By.XPATH, '..')
                    cols = node.find_elements(By.CSS_SELECTOR, SEL_DAY_COL)
                    if not cols:
                        continue
                    aligned = self._align_grand_cols(cols, headers, totals_pos)
                    if aligned is None:
                        return None
                    values = [_int_or_zero(_cell_value_text(c)) for c in aligned]
                    return {h['date'].isoformat(): values[i] for i, h in enumerate(headers)}
        except Exception as e:
            logger.warning(f"Grand Totals row not parsed: {e}")
        return None

    def read_grid(self, sku: str) -> dict:
        """Parse every visible customer block into per-date cells."""
        if not self._verify_product_filter(sku):
            raise CustomersGridError(f'product filter is not on {sku}')
        self._wait_for_overlays_gone(label='read grid')
        headers, totals_pos = self.parse_date_headers()
        if not headers:
            raise CustomersGridError('no date headers found on Customers grid')
        today_pos = next((i for i, h in enumerate(headers) if h['is_current']), -1)
        all_ids = self._page_store_ids()
        blocks: Dict[str, dict] = {}
        split_layout = False
        for sid in all_ids:
            block = self._find_customer_block(sid, all_ids)
            if block is None:
                split_layout = True
                continue
            cols = self._align_cols(self._block_data_cols(block), headers, totals_pos, who=sid)
            cells = []
            for i, h in enumerate(headers):
                if i >= len(cols):
                    break
                c = self._parse_cell_col(cols[i])
                c['date'] = h['date'].isoformat()
                c['pos'] = i
                cells.append(c)
            name, tf = STORE_NAMES.get(sid, ''), None
            try:
                label = block.find_element(By.CSS_SELECTOR, SEL_DETAILS_NAME).text.strip()
                name = label[len(sid):].strip() or name
            except Exception:
                pass
            try:
                tf_m = re.search(r'TF\s+(\d+)', block.find_element(By.CSS_SELECTOR, SEL_TRAY_FACTOR).text)
                tf = int(tf_m.group(1)) if tf_m else None
            except Exception:
                tf_m = re.search(r'TF\s+(\d+)', block.text or '')
                tf = int(tf_m.group(1)) if tf_m else None
            blocks[sid] = {'store_id': sid, 'name': name, 'tf': tf, 'cells': cells}
        if split_layout and not blocks:
            raise CustomersGridError(
                'customer labels and grid cells are not in a shared container; '
                'row-scoped parsing needs the block HTML (positional fallback not enabled)')
        grand = self.read_grand_totals(headers, totals_pos)
        logger.info(f"Grid parsed: {len(blocks)} customer blocks, today_pos={today_pos}, "
                    f"range='{self._range_label()}', grand_totals={'yes' if grand else 'no'}")
        return {'headers': headers, 'totals_pos': totals_pos, 'today_pos': today_pos,
                'blocks': blocks, 'grand_totals': grand, 'store_ids': all_ids}

    # ── Row-scoped write ────────────────────────────────────────────────────

    def _read_store_adj(self, store_id: str, pos: int, headers, totals_pos, all_ids):
        block = self._find_customer_block(store_id, all_ids)
        if block is None:
            return None
        cols = self._align_cols(self._block_data_cols(block), headers, totals_pos)
        if pos >= len(cols):
            return None
        return self._parse_cell_col(cols[pos])['adj']

    def write_adj_for_store(self, sku: str, store_id: str, pos: int, value: int,
                            grid: dict) -> dict:
        """Write ADJ=value into store_id's cell at header position pos, verified by read-back."""
        headers, totals_pos, all_ids = grid['headers'], grid['totals_pos'], grid['store_ids']
        if not self._verify_product_filter(sku):
            return {'success': False, 'error': f'product guard: filter not on {sku}'}
        last_read = None
        for attempt in range(1, 4):
            try:
                block = self._find_customer_block(store_id, all_ids)
                if block is None:
                    return {'success': False, 'error': f'row for store {store_id} not found'}
                try:
                    label = block.find_element(By.CSS_SELECTOR, SEL_DETAILS_NAME).text.strip()
                except Exception:
                    label = block.text or ''
                if not label.startswith(store_id):
                    return {'success': False, 'error': f"row guard: block label '{label[:40]}' is not {store_id}"}
                cols = self._align_cols(self._block_data_cols(block), headers, totals_pos)
                if pos >= len(cols):
                    return {'success': False, 'error': f'position {pos} out of range for {store_id}'}
                col = cols[pos]
                try:
                    adj_cell = col.find_element(By.CSS_SELECTOR, SEL_ADJ_ADJUSTABLE)
                except Exception:
                    return {'success': False, 'error': f'{store_id} pos {pos}: ADJ cell not adjustable'}
                self._wait_for_overlays_gone(timeout=15, label=f'write {store_id}')
                self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", adj_cell)
                time.sleep(0.8)
                adj_cell.click()
                time.sleep(1.5)
                try:
                    inp = adj_cell.find_element(By.CSS_SELECTOR, "input[inputmode='numeric'][apphubcell]")
                except Exception:
                    inp = adj_cell.find_element(By.TAG_NAME, 'input')
                inp.send_keys(Keys.CONTROL, 'a')
                inp.send_keys(Keys.DELETE)
                time.sleep(0.3)
                inp.send_keys(str(value))
                time.sleep(0.3)
                inp.send_keys(Keys.RETURN)
                time.sleep(2)
                last_read = self._read_store_adj(store_id, pos, headers, totals_pos, all_ids)
                if last_read == value:
                    logger.info(f"ADJ={value} written for {STORE_NAMES.get(store_id, store_id)} "
                                f"@pos {pos} (verified, attempt {attempt})")
                    return {'success': True, 'store_id': store_id, 'pos': pos,
                            'value_written': value, 'value_read_back': last_read, 'attempts': attempt}
                logger.warning(f"{store_id} pos {pos}: read back {last_read}, wanted {value} — retry {attempt}/3")
            except Exception as e:
                logger.warning(f"write attempt {attempt}/3 for {store_id} raised: {e}")
            time.sleep(1)
        return {'success': False, 'store_id': store_id, 'pos': pos, 'value_written': value,
                'value_read_back': last_read, 'error': f'not committed (read {last_read}, wanted {value})'}

    # ── Orchestration ───────────────────────────────────────────────────────

    def prepare(self, sku: str, page_size: int = 35) -> bool:
        self._page_size = page_size
        return (self.navigate_to_customers_page()
                and self.ensure_route()
                and self.select_product(sku)
                and (self.set_items_per_page(page_size) or True))  # paging failure is caught by row checks

    def submit_pending(self, label: str = 'tray balance') -> bool:
        """Click the green counter button once for every pending ADJ change on the
        page (all products written this run), confirm, and close the dialogs."""
        self._wait_for_overlays_gone(label='submit')
        ok = self._submit_and_confirm(label)
        self._wait_for_overlays_gone(timeout=20, label='post-submit')
        return ok

    @staticmethod
    def _load_order_pins(sku: str):
        """Active operator pins for this SKU as ({date: {hub_store_id}}, readable).
        If the table cannot be read, readable is False and every pinnable store is
        treated as pinned for this run: the balancer must never overwrite a cell
        the operator fixed, so it falls back to the other filler stores."""
        try:
            try:
                from .order_pins import pinned_hub_stores_by_date
            except ImportError:  # bare-script execution
                from order_pins import pinned_hub_stores_by_date
            pins = pinned_hub_stores_by_date(sku)
            for d, stores in sorted(pins.items()):
                logger.info(f"{sku}: operator pin on {d} for "
                            f"{[STORE_NAMES.get(s, s) for s in sorted(stores)]}")
            return pins, True
        except Exception as e:
            logger.error(f"{sku}: order pins could not be read ({type(e).__name__}: {e}) — "
                         f"treating every pinnable store as pinned for this run")
            return {}, False

    @staticmethod
    def _pinned_stores_on(day, pins_by_date, pins_readable) -> set:
        if not pins_readable:
            try:
                from .order_pins import INTERNAL_TO_HUB_STORE
            except ImportError:
                try:
                    from order_pins import INTERNAL_TO_HUB_STORE
                except ImportError:
                    return {'70012004'}
            return set(INTERNAL_TO_HUB_STORE.values())
        return set(pins_by_date.get(day, ()))

    def balance_nearest_column(self, sku: str, tray_factor: int = None, lead_days: int = 3,
                               dry_run: bool = True, allow_any_nearest: bool = False,
                               submit: bool = True, strict_target: bool = False) -> dict:
        """Balance exactly one column: the nearest date whose grocery ADJ cells are
        still adjustable, AS READ FROM THE LIVE GRID. The hub's lock front is the source
        of truth — it moves on holidays (no order capture on a holiday pushes the front
        out by several days) and no calendar rule can predict that.
        A column qualifies only when a store that actually delivers on that weekday
        (eligible_stores) has an adjustable ADJ cell there.
        The calendar rule (today + lead_days rolled past Wed/Sun) is still computed,
        but only to flag an off-schedule target in the log / email. strict_target=True
        restores the old behaviour of aborting when the two disagree.
        allow_any_nearest is accepted for backward compatibility and has no effect.
        With submit=False the ADJ cells are written and verified but left pending so
        the caller can balance more products and submit everything with one click
        (submit_pending)."""
        result = {'success': False, 'sku': sku, 'dry_run': dry_run, 'mode': 'dry_run' if dry_run else 'live',
                  'run_at': datetime.now().isoformat(timespec='seconds')}
        try:
            if not self.prepare(sku):
                result['error'] = 'navigation/preparation failed'
                return result
            grid = self.read_grid(sku)
            headers, blocks, today_pos = grid['headers'], grid['blocks'], grid['today_pos']
            fillers = filler_stores_for(sku)   # per-SKU exclusions (bagels: no Market Demo)
            pins_by_date, pins_readable = self._load_order_pins(sku)
            missing = [s for s in fillers if s not in blocks]
            if missing:
                result['error'] = f"filler rows missing from grid: {[STORE_NAMES[s] for s in missing]} (paging?)"
                result['range_label'] = self._range_label()
                return result

            # Nearest adjustable position, strictly after today, read from the grid:
            # a column counts only when a store that delivers on that weekday for this
            # SKU has an adjustable ADJ cell in it (an open cell for a store that does
            # not deliver that weekday is not a balanceable column).
            if today_pos < 0:
                result['error'] = "today's column not found in the grid headers — nothing written"
                return result
            cand = set()
            for h_pos, h in enumerate(headers):
                if h_pos <= today_pos:
                    continue
                for sid in eligible_stores(h['date'], sku):
                    if sid in self._pinned_stores_on(h['date'], pins_by_date, pins_readable):
                        continue    # operator pin — this store cannot balance the column
                    cells = blocks[sid]['cells'] if sid in blocks else []
                    if h_pos < len(cells) and cells[h_pos]['adjustable']:
                        cand.add(h_pos)
                        break
            if not cand:
                result['error'] = 'no adjustable column found for any filler store'
                return result
            pos = min(cand)
            target = headers[pos]['date']
            # Calendar rule — informational only: today+lead rolled past Wed/Sun.
            expected = expected_target_date(date.today(), lead_days, sku)
            result.update({'target_date': target.isoformat(), 'target_dow': target.strftime('%a'),
                           'expected_date': expected.isoformat(), 'column_pos': pos,
                           'off_schedule': target != expected})
            if target != expected:
                if strict_target:
                    result['error'] = (f'nearest adjustable column is {target} but today+{lead_days} '
                                       f'(next delivery day) is {expected}; '
                                       f'aborting rather than guessing (strict target)')
                    return result
                logger.warning(f"{sku}: grid lock front is off the calendar rule — nearest adjustable "
                               f"column is {target} ({target.strftime('%a')}), rule expected {expected}; "
                               f"following the grid")

            # Tray factor: known table vs the grid's TF badge — both must agree.
            detected = [b['tf'] for b in blocks.values() if b['tf']]
            grid_tf = max(set(detected), key=detected.count) if detected else None
            known_tf = PRODUCT_TRAY_FACTORS.get(sku)
            if tray_factor:
                tf = tray_factor
            elif known_tf and grid_tf and known_tf != grid_tf:
                result['error'] = (f'tray factor mismatch for {sku}: table says {known_tf}, '
                                   f'grid badge says {grid_tf} — nothing written')
                return result
            elif known_tf:
                tf = known_tf
            elif grid_tf:
                tf = grid_tf
                logger.warning(f"{sku} not in PRODUCT_TRAY_FACTORS; trusting grid TF {grid_tf}")
            else:
                result['error'] = f'tray factor unknown for {sku} (no table entry, no TF badge) — nothing written'
                return result
            result['grid_tf'] = grid_tf
            result['product_label'] = self.current_product_label
            rows = []
            for sid, b in blocks.items():
                if pos < len(b['cells']):
                    c = b['cells'][pos]
                    rows.append(ColumnRow(store_id=sid, so=c['so'], adj=c['adj'], fo=c['fo'],
                                          adjustable=c['adjustable'], store_name=b['name']))
            grand = (grid['grand_totals'] or {}).get(target.isoformat())
            if grand is None:
                result['error'] = ('Grand Totals row not readable for the target column — '
                                   'it is the authoritative route total, so nothing is written')
                return result
            result['grand_total_fo'] = grand
            result['summed_fo'] = summed = sum(max(r.fo, 0) for r in rows)
            # Grand Totals covers every customer; the visible rows are a subset of
            # them, so it can never be smaller — and when every customer fits on the
            # page it must match exactly. A mismatch means the Grand Totals column is
            # not the target column (the 2026-11-05..07 week-boundary drift), so stop.
            all_rows_visible = (len(blocks) == len(grid['store_ids'])
                                and len(grid['store_ids']) < getattr(self, '_page_size', 35))
            if grand < summed or (all_rows_visible and grand != summed):
                result['error'] = (f'Grand Totals F.O. {grand} for {target} disagrees with the summed visible '
                                   f'rows {summed} ({len(blocks)} of {len(grid["store_ids"])} customers parsed, '
                                   f'page size {getattr(self, "_page_size", 35)}) — column alignment suspect, '
                                   f'nothing written')
                return result
            pinned_here = self._pinned_stores_on(target, pins_by_date, pins_readable)
            result['pinned_stores'] = sorted(pinned_here)
            result['pins_readable'] = pins_readable
            plan = plan_balance(rows, target, tf, total_fo_override=grand, sku=sku,
                                pinned_stores=pinned_here)
            result['plan'] = plan.to_dict()
            result['tray_factor'] = tf
            result['status'] = plan.status
            logger.info(f"PLAN {target} ({target.strftime('%a')}): total={plan.total_fo} TF={tf} "
                        f"shortfall={plan.shortfall} status={plan.status} "
                        f"writes={[(w.store_name, w.current_adj, '->', w.new_adj) for w in plan.writes]}")
            for n in plan.notes:
                logger.info(f"  note: {n}")

            if plan.status != 'ok' or not plan.writes:
                result['success'] = True
                result['written'] = 0
                return result
            if dry_run:
                result['success'] = True
                result['written'] = 0
                result['would_write'] = len(plan.writes)
                return result

            writes = []
            for w in plan.writes:
                r = self.write_adj_for_store(sku, w.store_id, pos, w.new_adj, grid)
                r['store_name'] = w.store_name
                r['delta'] = w.delta
                writes.append(r)
            ok = [r for r in writes if r.get('success')]
            result['writes'] = writes
            result['written'] = len(ok)
            result['failed'] = len(writes) - len(ok)
            if not submit:
                result['submitted'] = None          # deferred — caller submits once for all SKUs
                result['pending_submit'] = bool(ok)
                result['success'] = result['failed'] == 0
                if not result['success']:
                    result['error'] = 'one or more writes failed'
                return result
            result['submitted'] = self.submit_pending(f"tray balance {target}") if ok else False
            result['success'] = result['failed'] == 0 and result['submitted']
            if not result['success']:
                result['error'] = 'one or more writes failed or submit did not confirm'
            return result
        except CustomersGridError as e:
            result['error'] = str(e)
            return result
        except Exception as e:
            logger.error(f"balance_nearest_column crashed: {e}", exc_info=True)
            result['error'] = f'{type(e).__name__}: {e}'
            return result
