#!/usr/bin/env python3
"""
Tool implementations for Qwen Manager
"""

import json
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path
from .custom_selenium_order_hub_tools import OrderHubTool, OrderHubScraper

# Import get_database factory at module level (avoid circular import by importing after qwen_manager is loaded)
_autonomous_inventory_path = Path(__file__).parent.parent / 'autonomous_inventory'
if str(_autonomous_inventory_path) not in sys.path:
    sys.path.insert(0, str(_autonomous_inventory_path))


from .database_crumbs.Autonomous_Inventory import get_database

# Available stores and their IDs
AVAILABLE_STORES = {
    "70012003": "FICTIONAL VALUE FOODS DEMO 3",
    "70012011": "FICTIONAL VALUE FOODS DEMO 11",
    "70013022": "BIG PLATE DINER",
    "70013001": "BIG PLATE DINER 2",
    "70012024": "BURGER JOINT DEMO 24",
    "70012021": "BURGER JOINT DEMO 21",
    "70012022": "BURGER JOINT DEMO 22",
    "70012023": "BURGER JOINT DEMO 23",
    "70013003": "BURGER STOP EASTFIELD",
    "70013016": "BURGER STOP NORTHFIELD",
    "70013020": "BURGER STOP DEMOVILLE",
    "70013004": "ICE CREAM SHOP DEMOVILLE",
    "70013006": "ICE CREAM SHOP NORTHFIELD",
    "70013018": "ICE CREAM SHOP NORTHFIELD 2",
    "70013019": "ICE CREAM SHOP EASTFIELD",
    "70012002": "FICTIONAL CO-OP DEMO 2",
    "70013015": "CO-OP DEMO 2B",
    "70012006": "FICTIONAL PROVISIONS DEMO 6",
    "70012005": "FICTIONAL PROVISIONS DEMO 5",
    "70012004": "FICTIONAL MARKET DEMO 4",
    "70012001": "FICTIONAL GROCERY DEMO 1",
    "70012008": "FICTIONAL WHOLESALE DEMO 8",
    "70013005": "CARE CENTER DEMO",
    "70012007": "FICTIONAL CORNER DEMO 7",
    "70013021": "GRILL RESTAURANT WESTFIELD",
    "70013017": "DRUGSTORE DEMO",
    "70013014": "DISCOUNT SHOP DEMOVILLE",
    "70013013": "PIZZA SHOP DEMO",
    "70013012": "DOLLAR DEMO NORTHFIELD",
    "70013011": "DISCOUNT SHOP NORTHFIELD",
    "70013010": "DISCOUNT SHOP DEMOVILLE 2",
    "70013009": "DEMOVILLE LODGE",
    "70013008": "CONCESSIONS DEMO NORTHFIELD",
    "70013007": "RAILWAY RESTAURANT NORTHFIELD"
}


class DatabaseTools:
    """Tools for querying the product database (PostgreSQL)"""

    def __init__(self, db=None):
        """
        Initialize with PostgreSQL connection

        Args:
            db: InventoryDatabasePG instance (if None, creates new connection via get_database())
        """
        self.db = db
        self._owns_connection = False

        if self.db is None:
            self.db = get_database()
            self._owns_connection = True

    def __del__(self):
        """Clean up connection if we own it"""
        if self._owns_connection and self.db:
            try:
                self.db.close()
            except:
                pass

    def get_current_date(self) -> Dict:
        """Get today's date and time"""
        now = datetime.now()
        return {
            'date': now.strftime('%Y-%m-%d'),
            'day_name': now.strftime('%A'),
            'month_name': now.strftime('%B'),
            'day': now.day,
            'month': now.month,
            'year': now.year,
            'formatted': now.strftime('%A, %B %d, %Y')
        }

    def calculate_date_offset(self, target_date: str) -> Dict:
        """
        Calculate days from today to a target date

        Args:
            target_date: Date like "October 30", "Nov 8", or "2025-10-30"

        Returns:
            dict with date_offset (number of days from today)
        """
        from dateutil import parser

        try:
            # Parse the date with default year as current year
            today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            parsed = parser.parse(target_date, default=today)

            # If parsed date is in the past, assume they meant this year or next year
            if parsed < today:
                # Try adding current year explicitly
                parsed = parsed.replace(year=today.year)

                # If still in the past, they must mean next year
                if parsed < today:
                    parsed = parsed.replace(year=today.year + 1)

            delta = parsed.replace(hour=0, minute=0, second=0, microsecond=0) - today

            return {
                'success': True,
                'target_date': parsed.strftime('%Y-%m-%d'),
                'target_day_name': parsed.strftime('%A'),
                'date_offset': delta.days,
                'today': today.strftime('%Y-%m-%d'),
                'message': f"{target_date} is {delta.days} days from today"
            }
        except Exception as e:
            return {'success': False, 'error': f"Could not parse date '{target_date}': {str(e)}"}

    def query_product(self, product_id: str) -> Dict:
        """Look up a single product by ID"""
        try:
            self.db.cursor.execute('''
                SELECT product_id, product_name, tray_factor, reorder_quantity
                FROM products
                WHERE product_id = %s
            ''', (product_id,))

            result = self.db.cursor.fetchone()

            if result:
                return {
                    'found': True,
                    'product_id': result['product_id'],
                    'product_name': result['product_name'],
                    'tray_factor': result['tray_factor'] or 1,
                    'default_order_qty': result['reorder_quantity'] or 1
                }
            return {'found': False, 'product_id': product_id}
        except Exception as e:
            return {'found': False, 'product_id': product_id, 'error': str(e)}

    def search_products(self, search_term: str, limit: int = 10) -> List[Dict]:
        """Search products by name or ID"""
        try:
            self.db.cursor.execute('''
                SELECT product_id, product_name, tray_factor
                FROM products
                WHERE product_name ILIKE %s OR product_id LIKE %s
                LIMIT %s
            ''', (f'%{search_term}%', f'%{search_term}%', limit))

            results = [
                {
                    'product_id': row['product_id'],
                    'product_name': row['product_name'],
                    'tray_factor': row['tray_factor'] or 1
                }
                for row in self.db.cursor.fetchall()
            ]

            return results
        except Exception as e:
            return []

    def get_products_by_tray_factor(self, tray_factor: int) -> List[Dict]:
        """Get all products with a specific tray factor"""
        try:
            self.db.cursor.execute('''
                SELECT product_id, product_name
                FROM products
                WHERE tray_factor = %s
            ''', (tray_factor,))

            results = [
                {
                    'product_id': row['product_id'],
                    'product_name': row['product_name']
                }
                for row in self.db.cursor.fetchall()
            ]

            return results
        except Exception as e:
            return []

    def get_database_stats(self) -> Dict:
        """Get database statistics"""
        try:
            self.db.cursor.execute('SELECT COUNT(*) as count FROM products')
            total_products = self.db.cursor.fetchone()['count']

            self.db.cursor.execute('''
                SELECT tray_factor, COUNT(*) as count
                FROM products 
                GROUP BY tray_factor 
                ORDER BY COUNT(*) DESC 
                LIMIT 5
            ''')

            top_tray_factors = [
                {'tray_factor': row['tray_factor'], 'count': row['count']}
                for row in self.db.cursor.fetchall()
            ]

            return {
                'total_products': total_products,
                'top_tray_factors': top_tray_factors
            }
        except Exception as e:
            return {
                'total_products': 0,
                'top_tray_factors': [],
                'error': str(e)
            }


class OrderTools:
    """Tools for order calculations and previews"""

    def __init__(self, db_tools: DatabaseTools):
        self.db_tools = db_tools
        self.hub_bot = None  # Lazy init for OrderHubTool
        self.hub_scraper = None  # Lazy init for OrderHubScraper
        self._shared_driver = None  # Shared browser session

    def calculate_order(self, product_id: str, num_trays=1) -> Dict:
        """Calculate order quantity for a product"""
        product = self.db_tools.query_product(product_id)

        if not product['found']:
            return {
                'success': False,
                'error': f"Product {product_id} not found in database"
            }

        # Convert num_trays to float to handle both integers and decimals
        try:
            num_trays = float(num_trays)
        except (ValueError, TypeError):
            return {
                'success': False,
                'error': f"num_trays must be a number, got: {num_trays}"
            }

        total_units = int(product['tray_factor'] * num_trays)

        return {
            'success': True,
            'product_id': product_id,
            'product_name': product['product_name'],
            'tray_factor': product['tray_factor'],
            'trays_ordered': num_trays,
            'total_units': total_units,
            'summary': f"Order {num_trays} trays × {product['tray_factor']} units = {total_units} total units"
        }

    def preview_catalog_orders(self, catalog_path: str, num_trays: int = 1) -> Dict:
        """Preview orders for an entire catalog"""
        try:
            with open(catalog_path, 'r') as f:
                catalog = json.load(f)
        except Exception as e:
            return {'success': False, 'error': f"Failed to load catalog: {e}"}

        preview = {
            'total_features': len(catalog),
            'total_skus': 0,
            'total_units': 0,
            'found_in_db': 0,
            'missing_from_db': 0,
            'products': []
        }

        for feature in catalog:
            for product_id in feature.get('product_ids', []):
                order_calc = self.calculate_order(product_id, num_trays)

                if order_calc.get('success'):
                    preview['total_skus'] += 1
                    preview['total_units'] += order_calc['total_units']
                    preview['found_in_db'] += 1
                    preview['products'].append({
                        'product_id': product_id,
                        'product_name': order_calc['product_name'],
                        'units': order_calc['total_units']
                    })
                else:
                    preview['missing_from_db'] += 1

        preview['success'] = True
        return preview

    def place_order_on_hub(self, product_id: str, num_trays=1, date_offset=0) -> Dict:
        """
        Place an order on orderhub.example for a specific product

        Args:
            product_id: Product SKU/ID
            num_trays: Number of trays to order (can be float, will be converted to units)
            date_offset: Days from today (0=today, 1=tomorrow, 4=Thursday, etc.)

        Returns:
            dict with success status and details
        """
        try:
            # Validate and convert date_offset to integer
            try:
                date_offset = int(date_offset)
            except (ValueError, TypeError):
                return {
                    'success': False,
                    'error': f'date_offset must be a number (0=today, 1=tomorrow, etc.), got: {date_offset}'
                }

            # Validate num_trays - accept float
            try:
                num_trays = float(num_trays)
            except (ValueError, TypeError):
                return {
                    'success': False,
                    'error': f'num_trays must be a number, got: {num_trays}'
                }

            # First, calculate the quantity using tray factors
            order_calc = self.calculate_order(product_id, num_trays)

            if not order_calc.get('success'):
                return order_calc  # Return error from calculate_order

            quantity = order_calc['total_units']

            # Initialize Hub bot if needed
            if self.hub_bot is None:
                self.hub_bot = OrderHubScraper(headless=False)

            guard_error = self._store_guard()
            if guard_error:
                return guard_error

            # Place the order using Selenium
            result = self.hub_bot.place_order(product_id, quantity, date_offset)

            # Enhance result with tray factor info
            if result.get('success'):
                result.update({
                    'product_name': order_calc['product_name'],
                    'tray_factor': order_calc['tray_factor'],
                    'trays_ordered': num_trays,
                    'units_ordered': quantity
                })

            return result

        except Exception as e:
            return {'success': False, 'error': f"Order placement failed: {str(e)}"}

    def place_order_by_units(self, product_id: str, num_units: int, date_offset=0) -> Dict:
        """
        Place an order on orderhub.example using INDIVIDUAL UNITS (bypasses tray factors)

        Args:
            product_id: Product SKU/ID
            num_units: Number of individual units to order (e.g., 15 pieces)
            date_offset: Days from today (0=today, 1=tomorrow, etc.)

        Returns:
            dict with success status and details
        """
        try:
            # Validate date_offset
            try:
                date_offset = int(date_offset)
            except (ValueError, TypeError):
                return {
                    'success': False,
                    'error': f'date_offset must be a number (0=today, 1=tomorrow, etc.), got: {date_offset}'
                }

            # Validate num_units
            try:
                num_units = int(num_units)
                if num_units <= 0:
                    return {
                        'success': False,
                        'error': f'num_units must be a positive number, got: {num_units}'
                    }
            except (ValueError, TypeError):
                return {
                    'success': False,
                    'error': f'num_units must be an integer, got: {num_units}'
                }

            # Try to get product info from database for reference (optional)
            try:
                product_info = self.db_tools.query_product(product_id)
                product_name = product_info.get('product_name', 'Unknown Product') if product_info.get(
                    'found') else 'Unknown Product'
                tray_factor = product_info.get('tray_factor') if product_info.get('found') else None
            except Exception as db_error:
                # Database lookup failed - that's OK for per-piece ordering
                product_name = f'Product {product_id}'
                tray_factor = None

            # Initialize Hub bot if needed
            if self.hub_bot is None:
                self.hub_bot = OrderHubScraper(headless=False)

            guard_error = self._store_guard()
            if guard_error:
                return guard_error

            # Place the order using Selenium with EXACT units specified
            result = self.hub_bot.place_order(product_id, num_units, date_offset)

            # Enhance result with unit info
            if result.get('success'):
                result.update({
                    'product_name': product_name,
                    'units_ordered': num_units,
                    'ordering_mode': 'individual_units',
                    'note': f'Ordered {num_units} individual units (tray factor bypassed)'
                })

                # Add tray equivalence if we know the tray factor
                if tray_factor:
                    equivalent_trays = num_units / tray_factor
                    result[
                        'tray_equivalence'] = f'{num_units} units = {equivalent_trays:.2f} trays (tray factor: {tray_factor})'

            return result

        except Exception as e:
            return {'success': False, 'error': f"Order placement failed: {str(e)}"}

    def _store_guard(self) -> Optional[Dict]:
        """Refuse to touch the grid if the live session is not on the intended store.

        Only meaningful once a browser session exists; before that, place_order()
        itself switches to target_store_id.
        """
        bot = self.hub_bot
        if bot is None or not bot.logged_in or not bot.driver:
            return None
        if bot.verify_current_store():
            return None
        return {
            'success': False,
            'error': f"Store guard: HUB session is not on store {bot.target_store_id} "
                     f"({AVAILABLE_STORES.get(bot.target_store_id, 'unknown')}). Nothing was written. "
                     f"Call switch_store first."
        }

    def submit_pending_orders(self) -> Dict:
        """
        Click the green submit counter, confirm the Changed Orders popup and the
        'Submit changes to Bread Store Demo' dialog. Finalises ADJ edits made with
        place_order_on_hub / place_order_by_units in this browser session.
        """
        try:
            bot = self.hub_bot
            if bot is None or not bot.logged_in or not bot.driver:
                return {'success': False,
                        'error': 'No open HUB session. Place an order first, then submit.'}

            guard_error = self._store_guard()
            if guard_error:
                return guard_error

            before = bot.read_submit_counter()
            if before.get('colour') == 'yellow':
                return {'success': False, 'pending_before': before.get('count'),
                        'error': f"Submit counter is YELLOW ({before.get('count')} pending) - "
                                 f"HUB refuses batches this large."}

            # HUB sometimes drops the first click on the final dialog; retry while changes stay pending
            last = {}
            orders = []
            for attempt in (1, 2, 3):
                click = bot.click_green_submit_button()
                if not click.get('success'):
                    return {'success': False, 'attempt': attempt,
                            'error': click.get('error', 'Green submit button click failed')}
                if not click.get('popup_appeared') or click.get('no_orders'):
                    if attempt == 1:
                        return {'success': False, 'submitted': False, 'pending_before': before.get('count'),
                                'error': click.get('message', 'No pending changes to submit')}
                    break  # earlier attempt went through
                orders = click.get('orders', []) or orders

                last = bot.confirm_popup_submit()
                time.sleep(3)
                after = bot.read_submit_counter()
                if last.get('success') and not after.get('count'):
                    break
                bot.dismiss_popup()
            else:
                after = bot.read_submit_counter()
                return {'success': False, 'submitted': False, 'orders': orders,
                        'pending_after': after.get('count'),
                        'error': f"Submit did not go through after 3 attempts: "
                                 f"{last.get('error', last.get('message'))}"}

            after = bot.read_submit_counter()
            return {
                'success': True,
                'submitted': True,
                'store_id': bot.target_store_id,
                'orders_submitted': orders,
                'pending_before': before.get('count'),
                'pending_after': after.get('count'),
                'message': f"Submitted {len(orders)} order change(s) to HUB for store "
                           f"{AVAILABLE_STORES.get(bot.target_store_id, bot.target_store_id)}"
            }
        except Exception as e:
            return {'success': False, 'error': f"Submit failed: {str(e)}"}

    def list_available_stores(self) -> Dict:
        """
        List all available stores with their IDs and names

        Returns:
            dict with list of stores
        """
        stores = [
            {'store_id': store_id, 'store_name': store_name}
            for store_id, store_name in AVAILABLE_STORES.items()
        ]

        return {
            'success': True,
            'total_stores': len(stores),
            'stores': sorted(stores, key=lambda x: x['store_name']),
            'message': f"Found {len(stores)} available stores"
        }

    def switch_store(self, store_identifier: str) -> Dict:
        """
        Switch to a different store in orderhub.example

        Args:
            store_identifier: Can be store ID (e.g., '70012001') or store name (e.g., 'GROCERY DEMO EASTFIELD')

        Returns:
            dict with success status
        """
        # Initialize Hub bot if needed
        if self.hub_bot is None:
            self.hub_bot = OrderHubScraper(headless=False)

        # Check if identifier is a store ID
        store_id = None
        store_name = None

        if store_identifier in AVAILABLE_STORES:
            store_id = store_identifier
            store_name = AVAILABLE_STORES[store_identifier]
        else:
            # Search by store name (case insensitive)
            for sid, sname in AVAILABLE_STORES.items():
                if sname.upper() == store_identifier.upper():
                    store_id = sid
                    store_name = sname
                    break

        if not store_id:
            # Fuzzy search
            matches = []
            search_term = store_identifier.upper()
            for sid, sname in AVAILABLE_STORES.items():
                if search_term in sname.upper():
                    matches.append({'store_id': sid, 'store_name': sname})

            if len(matches) == 0:
                return {
                    'success': False,
                    'error': f"Store '{store_identifier}' not found. Use list_available_stores to see all options."
                }
            elif len(matches) == 1:
                store_id = matches[0]['store_id']
                store_name = matches[0]['store_name']
            else:
                return {
                    'success': False,
                    'error': f"Multiple stores match '{store_identifier}': {', '.join([m['store_name'] for m in matches])}. Please be more specific."
                }

        # Make sure we're logged in first
        if not self.hub_bot.logged_in:
            if not self.hub_bot.setup_driver():
                return {'success': False, 'error': 'Failed to setup driver'}
            if not self.hub_bot.navigate_to_ordering_hub():
                return {'success': False, 'error': 'Failed to navigate to orderhub.example'}

        # Switch to the store
        if self.hub_bot.switch_to_store(store_id, store_name):
            # Later writes/submits are store-guarded against this store
            self.hub_bot.target_store_id = store_id
            return {
                'success': True,
                'store_id': store_id,
                'store_name': store_name,
                'message': f"Successfully switched to {store_name} (ID: {store_id})"
            }
        else:
            return {
                'success': False,
                'error': f"Failed to switch to store {store_name} (ID: {store_id})"
            }

    def scrape_committed_orders(self, product_id: str, store_id: str = '70012004',
                                days_filter: str = 'Thursday,Friday') -> Dict:
        """
        Scrape committed/greyed orders from orderhub.example (Wednesday/Friday AI workflow)

        This tool reads locked/greyed cells from Hub to get Thu/Fri committed orders.
        Used by AI on Wednesday morning to scrape current week's committed data.

        Args:
            product_id: Product ID to scrape (e.g., '500103')
            store_id: Store ID (default: '70012004' = Market Demo)
            days_filter: Comma-separated day names (default: 'Thursday,Friday')
                        Pass empty string '' to get all greyed cells
                        Examples: 'Monday,Tuesday', 'Friday', 'Monday,Wednesday,Friday'

        Returns:
            dict: {
                'success': bool,
                'product_id': str,
                'committed_orders': {date: quantity},
                'filtered_days': {day_name: {date: quantity}},
                'message': str
            }

        Example Wednesday Usage:
            >>> scrape_committed_orders('500103', '70012004', 'Thursday,Friday')
            {
                'success': True,
                'committed_orders': {
                    '2025-11-13': 50,  # Thursday greyed cell
                    '2025-11-14': 45   # Friday greyed cell
                },
                'filtered_days': {
                    'Thursday': {'2025-11-13': 50},
                    'Friday': {'2025-11-14': 45}
                }
            }
        """
        try:
            # Parse comma-separated days_filter string into list
            if days_filter:
                days_list = [day.strip() for day in days_filter.split(',') if day.strip()]
            else:
                # Empty string means get all greyed cells
                days_list = []

            # Initialize scraper if needed (lazy init with headless mode for automation)
            if self.hub_scraper is None:
                self.hub_scraper = OrderHubScraper(headless=True)

            # Ensure scraper is setup and navigated BEFORE calling scrape_committed_orders
            if not self.hub_scraper.driver:
                if not self.hub_scraper.setup_driver():
                    return {
                        'success': False,
                        'error': 'Failed to initialize Chrome driver for scraper',
                        'product_id': product_id,
                        'store_id': store_id
                    }

            if not self.hub_scraper.logged_in:
                if not self.hub_scraper.navigate_to_ordering_hub():
                    return {
                        'success': False,
                        'error': 'Failed to navigate to orderhub.example',
                        'product_id': product_id,
                        'store_id': store_id
                    }

            # Now safe to call the scraper (driver and navigation are ready)
            result = self.hub_scraper.scrape_committed_orders(
                product_id=product_id,
                store_id=store_id,
                days_filter=days_list
            )

            # Ensure result is always a structured dict with success field
            if not isinstance(result, dict):
                return {
                    'success': False,
                    'error': f"Scraper returned invalid response type: {type(result)}",
                    'product_id': product_id,
                    'store_id': store_id
                }

            # If scraper returned success=False but no error field, add one
            if not result.get('success', False) and 'error' not in result:
                result['error'] = 'Scraper failed without specific error message'

            return result

        except Exception as e:
            # Catch any unhandled exceptions and return structured error
            return {
                'success': False,
                'error': f"Scraping failed with exception: {str(e)}",
                'product_id': product_id,
                'store_id': store_id
            }

    def release_sessions(self) -> Dict:
        """
        Close browser sessions and release resources

        Call this to clean up after scraping/ordering operations complete.
        """
        try:
            closed = []

            if self.hub_bot:
                self.hub_bot.close()
                self.hub_bot = None
                closed.append('hub_bot')

            if self.hub_scraper:
                self.hub_scraper.close()
                self.hub_scraper = None
                closed.append('hub_scraper')

            self._shared_driver = None

            return {
                'success': True,
                'closed_sessions': closed,
                'message': f"Released {len(closed)} browser session(s)"
            }

        except Exception as e:
            return {
                'success': False,
                'error': f"Session cleanup failed: {str(e)}"
            }


class CatalogTools:
    """Tools for working with parsed catalog files (from local Qwen parser)"""

    def __init__(self):
        self.loaded_catalog = None
        self.catalog_file = None

    def load_catalog(self, catalog_path: str) -> Dict:
        """
        Load a parsed catalog JSON file (created by parse_catalog_local.py)

        Args:
            catalog_path: Path to the JSON catalog file

        Returns:
            Success status and catalog metadata
        """
        try:
            import os
            if not os.path.exists(catalog_path):
                return {
                    'success': False,
                    'error': f"Catalog file not found: {catalog_path}"
                }

            with open(catalog_path, 'r') as f:
                self.loaded_catalog = json.load(f)
                self.catalog_file = catalog_path

            metadata = self.loaded_catalog.get('metadata', {})

            return {
                'success': True,
                'catalog_file': catalog_path,
                'source_pdf': metadata.get('source_file', 'unknown'),
                'parsed_date': metadata.get('parsed_date', 'unknown'),
                'total_features': metadata.get('total_features', 0),
                'total_skus': metadata.get('total_skus', 0),
                'message': f"Successfully loaded catalog with {metadata.get('total_features', 0)} features and {metadata.get('total_skus', 0)} SKUs"
            }

        except Exception as e:
            return {
                'success': False,
                'error': f"Failed to load catalog: {str(e)}"
            }

    def get_catalog_products(self, banner: Optional[str] = None, limit: int = 50) -> Dict:
        """
        Get products from loaded catalog

        Args:
            banner: Filter by store banner (optional)
            limit: Maximum number of products to return (default 50)

        Returns:
            List of products from catalog
        """
        if not self.loaded_catalog:
            return {
                'success': False,
                'error': 'No catalog loaded. Use load_catalog first.'
            }

        products = self.loaded_catalog.get('products', [])

        # Filter by banner if specified
        if banner:
            products = [p for p in products if banner.upper() in p.get('banner', '').upper()]

        # Limit results
        products = products[:limit]

        return {
            'success': True,
            'total_products': len(products),
            'products': products
        }

    def search_catalog_products(self, search_term: str) -> Dict:
        """
        Search catalog products by feature name or product ID

        Args:
            search_term: Text to search for in product names or IDs

        Returns:
            Matching products
        """
        if not self.loaded_catalog:
            return {
                'success': False,
                'error': 'No catalog loaded. Use load_catalog first.'
            }

        products = self.loaded_catalog.get('products', [])
        search_upper = search_term.upper()

        matches = []
        for product in products:
            # Search in feature name
            if search_upper in product.get('feature_name', '').upper():
                matches.append(product)
                continue

            # Search in product IDs
            product_ids = product.get('product_ids', [])
            if any(search_term in pid for pid in product_ids):
                matches.append(product)

        return {
            'success': True,
            'total_matches': len(matches),
            'products': matches
        }

    def get_catalog_info(self) -> Dict:
        """
        Get information about the currently loaded catalog

        Returns:
            Catalog metadata and statistics
        """
        if not self.loaded_catalog:
            return {
                'success': False,
                'error': 'No catalog loaded'
            }

        metadata = self.loaded_catalog.get('metadata', {})
        products = self.loaded_catalog.get('products', [])

        # Get unique banners
        banners = list(set(p.get('banner', '') for p in products))

        return {
            'success': True,
            'catalog_file': self.catalog_file,
            'source_pdf': metadata.get('source_file', 'unknown'),
            'parsed_date': metadata.get('parsed_date', 'unknown'),
            'parser': metadata.get('parser', 'unknown'),
            'total_features': len(products),
            'total_skus': metadata.get('total_skus', 0),
            'unique_banners': banners,
            'date_range': {
                'start': min((p.get('start_date', '') for p in products if p.get('start_date')), default='unknown'),
                'end': max((p.get('end_date', '') for p in products if p.get('end_date')), default='unknown')
            }
        }
