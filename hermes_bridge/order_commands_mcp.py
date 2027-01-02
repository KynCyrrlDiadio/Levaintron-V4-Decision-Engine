#!/usr/bin/env python3
"""
Levaintron order commands — MCP tool server for a chat / voice agent (Hermes).

The agent gets a short, fixed list of tools and nothing else. Every tool works
the dashboard's "Order Commands" card in a headless browser, through the card's
data-testid hooks, exactly as an operator would: choose a product, read the
grid, pick a date and an order size, read the preview, confirm. So every rule
the dashboard and the pipeline enforce (order sizes, locked dates, the noon
submit pause, "one run at a time") also binds the agent, and nothing here can
reach the database, HUB or the project files directly.

This file is self-contained on purpose: it imports nothing from the project, so
it can be copied to a separate, unprivileged account.

Environment:
    LEVAINTRON_DASHBOARD_URL   dashboard base URL            (default http://127.0.0.1:5000)
    LEVAINTRON_API_TOKEN       dashboard pipeline API token  (needed where the dashboard requires one)
    LEVAINTRON_BRIDGE_PROFILE  browser profile folder        (default ~/.cache/levaintron-bridge/profile)
    LEVAINTRON_CHROME_BINARY   Chrome/Chromium executable    (default: whatever Selenium finds)

Run (stdio transport, which is what an MCP client such as Hermes starts):
    python order_commands_mcp.py
Try one tool without an MCP client:
    python order_commands_mcp.py --call list_products
    python order_commands_mcp.py --call read_grid '{"product_id": "500101"}'
"""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE_URL = os.environ.get('LEVAINTRON_DASHBOARD_URL', 'http://127.0.0.1:5000').rstrip('/')
API_TOKEN = os.environ.get('LEVAINTRON_API_TOKEN', '')
PROFILE_DIR = os.environ.get('LEVAINTRON_BRIDGE_PROFILE',
                             str(Path.home() / '.cache' / 'levaintron-bridge' / 'profile'))
CHROME_BINARY = os.environ.get('LEVAINTRON_CHROME_BINARY', '')

GRID_READ_TIMEOUT_S = 240     # the dashboard reads the live grid: usually ~40 s
PREVIEW_TIMEOUT_S = 90
CONFIRM_TIMEOUT_S = 90

_SKU = re.compile(r'^\d{4,10}$')
_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class CardError(Exception):
    """Something the operator should be told in plain words."""


def _t(name):
    return By.CSS_SELECTOR, f'[data-testid="{name}"]'


def _tp(prefix):
    return By.CSS_SELECTOR, f'[data-testid^="{prefix}"]'


class Card:
    """One headless browser parked on the Control page, used by one call at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.driver = None
        self.grid_product = None      # product whose grid is currently shown on the card
        self.pending = None           # (product_id, date, quantity, summary) of the preview on screen

    # ── browser lifecycle ────────────────────────────────────────────────
    def _start(self):
        opts = webdriver.ChromeOptions()
        for arg in ('--headless=new', '--window-size=1300,2400', '--disable-gpu',
                    '--no-first-run', '--disable-dev-shm-usage', f'--user-data-dir={PROFILE_DIR}'):
            opts.add_argument(arg)
        if CHROME_BINARY:
            opts.binary_location = CHROME_BINARY
        Path(PROFILE_DIR).mkdir(parents=True, exist_ok=True)
        self.driver = webdriver.Chrome(options=opts)
        self.driver.set_page_load_timeout(60)

    def _open_page(self):
        d = self.driver
        d.get(f'{BASE_URL}/control')
        if API_TOKEN:
            stored = d.execute_script("return window.localStorage.getItem('levaintron_api_token')")
            if stored != API_TOKEN:
                d.execute_script("window.localStorage.setItem('levaintron_api_token', arguments[0])", API_TOKEN)
                d.get(f'{BASE_URL}/control')
        WebDriverWait(d, 40).until(EC.presence_of_element_located(_t('card-order-commands')))
        self.grid_product = None
        self.pending = None

    def _ready(self):
        """Make sure a live browser is showing the card; restart it if it died."""
        for attempt in (1, 2):
            try:
                if self.driver is None:
                    self._start()
                    self._open_page()
                elif '/control' not in (self.driver.current_url or '') or not self._all('card-order-commands'):
                    self._open_page()
                return
            except (WebDriverException, TimeoutException) as e:
                self.close()
                if attempt == 2:
                    raise CardError(f'the dashboard page could not be opened at {BASE_URL}/control '
                                    f'({type(e).__name__})')

    def close(self):
        try:
            if self.driver is not None:
                self.driver.quit()
        except Exception:
            pass
        self.driver = None
        self.grid_product = None
        self.pending = None

    # ── small page helpers ───────────────────────────────────────────────
    def _all(self, testid):
        return self.driver.find_elements(*_t(testid))

    def _text(self, testid):
        els = self._all(testid)
        return ' '.join(els[0].text.split()) if els else None

    def _texts(self, testid):
        return [' '.join(e.text.split()) for e in self._all(testid)]

    def _click(self, el):
        self.driver.execute_script('arguments[0].scrollIntoView({block: "center"})', el)
        time.sleep(0.15)
        try:
            el.click()
        except WebDriverException:
            self.driver.execute_script('arguments[0].click()', el)

    def _wait_any(self, testids, timeout):
        """Block until one of the testids is on the page; returns the one found."""
        end = time.time() + timeout
        while time.time() < end:
            for name in testids:
                if self._all(name):
                    return name
            time.sleep(0.4)
        raise CardError(f'the dashboard did not answer within {timeout} seconds')

    def _busy(self):
        return 'Reading HUB' in (self._text('button-pin-read-grid') or '')

    # ── card operations ──────────────────────────────────────────────────
    def list_products(self, search=''):
        self._ready()
        self._click(self._all('select-pin-product')[0])
        WebDriverWait(self.driver, 15).until(EC.presence_of_element_located(_tp('option-pin-product-')))
        out = []
        for el in self.driver.find_elements(*_tp('option-pin-product-')):
            pid = el.get_attribute('data-testid').rsplit('-', 1)[-1]
            name = ' '.join((el.text or el.get_attribute('textContent') or '').split())
            out.append({'product_id': pid, 'name': re.sub(r'\s*\(\d+\)\s*$', '', name)})
        self.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
        time.sleep(0.3)
        words = str(search or '').lower().split()
        if words:
            out = [p for p in out if all(w in f"{p['name']} {p['product_id']}".lower() for w in words)]
        return {'products': out, 'matched': len(out), 'search': str(search or '')}

    def read_grid(self, product_id):
        if not _SKU.match(str(product_id)):
            raise CardError('product_id must be the numeric product code, for example 500101')
        product_id = str(product_id)
        self._ready()
        self._click(self._all('select-pin-product')[0])
        WebDriverWait(self.driver, 15).until(EC.presence_of_element_located(_tp('option-pin-product-')))
        option = self._all(f'option-pin-product-{product_id}')
        if not option:
            self.driver.switch_to.active_element.send_keys(Keys.ESCAPE)
            raise CardError(f'{product_id} is not a product this tool can order — use list_products')
        self._click(option[0])
        time.sleep(0.4)
        self.pending = None
        self.grid_product = None
        self._click(self._all('button-pin-read-grid')[0])
        time.sleep(1.0)
        end = time.time() + GRID_READ_TIMEOUT_S
        while time.time() < end and self._busy():
            time.sleep(1.0)
        found = self._wait_any(['section-pin-dates', 'text-pin-error'], 15)
        if found == 'text-pin-error':
            raise CardError(self._text('text-pin-error'))
        self.grid_product = product_id
        return self._grid_state()

    def _grid_state(self):
        dates = []
        for el in self.driver.find_elements(*_tp('button-pin-date-')):
            day = el.get_attribute('data-testid')[len('button-pin-date-'):]
            dates.append({'date': day, 'shown': ' | '.join(x.strip() for x in el.text.split('\n') if x.strip())})
        return {
            'product_id': self.grid_product,
            'grid_read': self._text('text-pin-grid-time'),
            'changeable_dates': dates,
            'next_available_date': dates[0]['date'] if dates else None,
            'locked': self._text('text-pin-locked'),
            'note': self._text('text-pin-no-dates'),
        }

    def preview(self, product_id, date, quantity):
        product_id = str(product_id)
        if not _DATE.match(str(date)):
            raise CardError('date must be written as YYYY-MM-DD')
        release = str(quantity).strip().lower() == 'release'
        if not release:
            try:
                quantity = int(quantity)
            except (TypeError, ValueError):
                raise CardError('quantity must be a whole number of pieces, or the word "release"')
            if quantity < 0:
                raise CardError('quantity cannot be negative')
        self._ready()
        if self.grid_product != product_id or not self._all('section-pin-dates'):
            self.read_grid(product_id)
        self.pending = None

        day_btn = self._all(f'button-pin-date-{date}')
        if not day_btn:
            state = self._grid_state()
            raise CardError(f"{date} cannot be changed for {product_id}. Changeable dates: "
                            f"{[d['date'] for d in state['changeable_dates']] or 'none'}. {state['locked'] or ''}")
        self._click(day_btn[0])
        time.sleep(0.4)
        sizes = [el.get_attribute('data-testid')[len('button-pin-qty-'):]
                 for el in self.driver.find_elements(*_tp('button-pin-qty-'))]
        target = 'button-pin-unpin' if release else f'button-pin-qty-{quantity}'
        btn = self._all(target)
        if not btn:
            if release:
                raise CardError(f'there is no pin on {date} for {product_id} to release')
            raise CardError(f'{quantity} is not an order size for {product_id}. Allowed sizes: {sizes}')
        self._click(btn[0])
        found = self._wait_any(['table-pin-preview', 'text-pin-preview-error', 'text-pin-error'], PREVIEW_TIMEOUT_S)
        if found != 'table-pin-preview':
            raise CardError('; '.join(self._texts(found)))
        summary = self._text('text-pin-summary')
        self.pending = (product_id, str(date), 'release' if release else quantity, summary)
        return {
            'product_id': product_id,
            'date': str(date),
            'quantity': 'release' if release else quantity,
            'summary': summary,
            'rows': [' '.join(e.text.split()) for e in self.driver.find_elements(*_tp('row-pin-preview-'))],
            'warnings': self._texts('text-pin-warning'),
            'note': self._text('text-pin-blackout'),
            'saved': False,
            'next_step': 'Nothing is saved yet. Read the summary and warnings to the operator, say whether it '
                         'will be written to the ordering grid right away or only saved for the next run, '
                         'and call confirm_change with the same product, date and quantity (and the matching '
                         'write_to_hub_now) only after they agree.',
        }

    def confirm(self, product_id, date, quantity, reason, write_to_hub_now):
        product_id = str(product_id)
        wanted = 'release' if str(quantity).strip().lower() == 'release' else None
        if wanted is None:
            try:
                wanted = int(quantity)
            except (TypeError, ValueError):
                raise CardError('quantity must be a whole number of pieces, or the word "release"')
        if self.pending is None or self.driver is None:
            raise CardError('there is no preview on screen — call preview_change first')
        p_product, p_date, p_qty, p_summary = self.pending
        if (p_product, p_date, p_qty) != (product_id, str(date), wanted):
            raise CardError(f'the preview on screen is for {p_product} {p_date} quantity {p_qty}, not what you asked '
                            f'to confirm — call preview_change again')
        if self._text('text-pin-summary') != p_summary or not self._all('button-pin-confirm'):
            self.pending = None
            raise CardError('the preview on screen changed — call preview_change again')

        if reason and self._all('input-pin-reason'):
            box = self._all('input-pin-reason')[0]
            box.clear()
            box.send_keys(str(reason)[:200])
        switch = self._all('switch-pin-apply-now')
        if switch:
            is_on = (switch[0].get_attribute('aria-checked') or switch[0].get_attribute('data-state')) in ('true', 'checked')
            if is_on != bool(write_to_hub_now):
                self._click(switch[0])
                time.sleep(0.2)
        before = self._text('text-pin-result')
        self._click(self._all('button-pin-confirm')[0])
        self.pending = None
        end = time.time() + CONFIRM_TIMEOUT_S
        while time.time() < end:
            result = self._text('text-pin-result')
            if result and result != before:
                break
            if not self._all('section-pin-preview') and result:
                break
            time.sleep(0.5)
        else:
            raise CardError('the dashboard did not report a result — check the Control page')
        result = self._text('text-pin-result') or ''
        self.grid_product = None
        return {
            'result': result,
            'failed': 'failed' in result.lower(),
            'active_pins': self._pins(),
            'pipeline_status': self._text('text-status'),
        }

    def _pins(self):
        pins = []
        for el in self.driver.find_elements(*_tp('row-pin-')):
            tid = el.get_attribute('data-testid')
            if tid.startswith('row-pin-preview-'):
                continue
            m = re.match(r'row-pin-(\d+)-(\d{4}-\d{2}-\d{2})$', tid)
            text = ' '.join(el.text.split())
            pins.append({'product_id': m.group(1) if m else None, 'date': m.group(2) if m else None,
                         'shown': re.sub(r'\s*Release$', '', text)})
        return pins

    def list_pins(self, product_id=''):
        self._ready()
        self.driver.refresh()
        WebDriverWait(self.driver, 40).until(EC.presence_of_element_located(_t('card-order-commands')))
        self.grid_product = None
        self.pending = None
        self._wait_any(['text-pin-none', 'badge-pin-count'], 20)
        time.sleep(0.5)
        pins = self._pins()
        wanted = str(product_id or '').strip()
        if wanted:
            pins = [p for p in pins if p['product_id'] == wanted]
        return {'active_pins': pins, 'product_filter': wanted or None}

    def status(self, wait_seconds=0):
        self._ready()
        try:
            wait = max(0, min(int(wait_seconds or 0), 180))
        except (TypeError, ValueError):
            wait = 0
        end = time.time() + wait
        while time.time() < end and (self._text('text-status') or '').strip().lower() != 'idle':
            time.sleep(2)
        return {'pipeline_status': self._text('text-status'),
                'meaning': 'Idle = nothing running. Running = the pipeline is writing to HUB; wait before '
                           'reading the grid or confirming anything.'}


CARD = Card()


def _run(fn, *args):
    """Serialise calls, turn card problems into a plain 'error' answer, never raise into the client."""
    with CARD.lock:
        try:
            return fn(*args)
        except CardError as e:
            return {'error': str(e)}
        except (WebDriverException, TimeoutException) as e:
            CARD.close()
            return {'error': f'the browser session failed ({type(e).__name__}); it will be restarted on the next call'}


# ── tool definitions ─────────────────────────────────────────────────────
def list_products(search: str = '') -> dict:
    """List the bread products that can be ordered or cancelled, with their product codes.
    `search` is optional: words from the product name (for example "bagels everything") or a
    product code narrow the list. Leave it empty to get every product."""
    return _run(CARD.list_products, search)


def read_grid(product_id: str) -> dict:
    """Read one product's row from the live ordering grid (takes about 40 seconds). Returns the
    delivery dates that can still be changed, what is on the grid for each, what the next automatic
    run would order, the next available date, and the dates that are already locked. Always call
    this before answering a question about what is ordered, and before previewing a change."""
    return _run(CARD.read_grid, product_id)


def preview_change(product_id: str, date: str, quantity: str) -> dict:
    """Show what would change if one product's order for one delivery date (YYYY-MM-DD) were fixed
    at `quantity` pieces. quantity "0" cancels that delivery; quantity "release" removes an earlier
    pin so the automatic ordering decides again. Only the product's own order sizes are accepted.
    Saves nothing. Read the returned summary and every warning to the operator."""
    return _run(CARD.preview, product_id, date, quantity)


def confirm_change(product_id: str, date: str, quantity: str, write_to_hub_now: bool,
                   reason: str = '') -> dict:
    """Save the change that preview_change just showed, with exactly the same product, date and
    quantity. Call this ONLY after the operator has explicitly agreed to that preview.
    `write_to_hub_now` is required and must reflect what the operator asked for: true writes the
    order to the ordering grid straight away (a live run of about a minute); false only saves it,
    and the next scheduled run writes it. If the operator said "save only", "don't write now" or
    similar, it MUST be false. `reason` is an optional short note from the operator."""
    return _run(CARD.confirm, product_id, date, quantity, reason, write_to_hub_now)


def list_pins(product_id: str = '') -> dict:
    """List the order pins that are active now (dates whose quantity an operator has fixed).
    `product_id` is optional: give a product code to see only that product's pins, or leave it
    empty for all of them. Needs no grid read."""
    return _run(CARD.list_pins, product_id)


def pipeline_status(wait_seconds: int = 0) -> dict:
    """Say whether the ordering pipeline is idle or currently writing to the ordering grid. This is
    about the whole system, not one product. `wait_seconds` is optional (0 to 180): wait up to that
    long for a running write to finish before answering - use about 90 after a confirmed change
    that is being written now, so you can tell the operator when it is done."""
    return _run(CARD.status, wait_seconds)


TOOLS = [list_products, read_grid, preview_change, confirm_change, list_pins, pipeline_status]


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--call':
        fn = {f.__name__: f for f in TOOLS}.get(sys.argv[2])
        if fn is None:
            sys.exit(f'unknown tool {sys.argv[2]!r}; tools: {[f.__name__ for f in TOOLS]}')
        try:
            print(json.dumps(fn(**(json.loads(sys.argv[3]) if len(sys.argv) > 3 else {})), indent=2))
        finally:
            CARD.close()
        return

    try:                                   # mcp 2.x
        from mcp.server.mcpserver import MCPServer as _Server
    except ImportError:                    # mcp 1.x
        from mcp.server.fastmcp import FastMCP as _Server
    server = _Server('levaintron-orders')
    for fn in TOOLS:
        server.tool()(fn)
    try:
        server.run()
    finally:
        CARD.close()


if __name__ == '__main__':
    main()
