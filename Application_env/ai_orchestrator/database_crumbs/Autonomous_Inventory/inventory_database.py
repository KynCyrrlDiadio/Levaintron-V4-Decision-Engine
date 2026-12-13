#!/usr/bin/env python3
"""
Autonomous Inventory Database System
Real-time inventory tracking with product tokenization and expiration management
"""

import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from pathlib import Path


class InventoryDatabase:
    """Manages autonomous inventory tracking for Market Demo store"""

    def __init__(self, db_path=None):
        """Initialize database connection and create tables if needed"""
        # Smart path detection - always default to simple path
        if db_path is None:
            # Default to simple path (no nested folder)
            db_path = 'market_demo_inventory.db'

        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()
        self._create_tables()

    def _create_tables(self):
        """Create all database tables for inventory tracking"""

        # Table 1: Product Tokens (Individual Units with Expiration)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS product_tokens (
                token_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                product_name TEXT,
                store_id TEXT NOT NULL,

                arrival_date DATE NOT NULL,
                expiration_date DATE NOT NULL,

                status TEXT NOT NULL DEFAULT 'in_stock',
                status_date DATE NOT NULL,
                consumed_date DATE,

                batch_id TEXT,
                notes TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                CHECK (status IN ('in_stock', 'sold', 'expired', 'returned'))
            )
        ''')

        # Add consumed_date column if it doesn't exist (migration)
        try:
            self.cursor.execute('SELECT consumed_date FROM product_tokens LIMIT 1')
        except sqlite3.OperationalError:
            self.cursor.execute('ALTER TABLE product_tokens ADD COLUMN consumed_date DATE')

        # Index for fast queries
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_product_tokens_status 
            ON product_tokens(product_id, store_id, status)
        ''')

        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_product_tokens_expiration 
            ON product_tokens(expiration_date, status)
        ''')

        # Table 2: Inventory Transactions (All movements)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS inventory_transactions (
                transaction_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                store_id TEXT NOT NULL,

                transaction_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                transaction_date DATE NOT NULL,

                source TEXT NOT NULL,
                source_reference TEXT,

                notes TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                CHECK (transaction_type IN ('delivery', 'sale', 'return', 'expired', 'physical_count', 'adjustment'))
            )
        ''')

        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_transactions_date 
            ON inventory_transactions(product_id, store_id, transaction_date)
        ''')

        # Table 3: Sales Predictions (Year-over-Year Data)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS sales_predictions (
                prediction_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                store_id TEXT NOT NULL,

                historical_date DATE NOT NULL,
                predicted_date DATE NOT NULL,
                predicted_quantity INTEGER NOT NULL,

                confidence REAL DEFAULT 1.0,
                actual_quantity INTEGER,
                variance INTEGER,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                UNIQUE(product_id, store_id, predicted_date)
            )
        ''')

        # Table 4: Physical Counts (Snapshot Baselines)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS physical_counts (
                count_id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                store_id TEXT NOT NULL,

                count_date DATE NOT NULL,
                quantity_counted INTEGER NOT NULL,

                calculated_quantity INTEGER,
                variance INTEGER,

                count_method TEXT,
                photo_path TEXT,
                notes TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                CHECK (count_method IN ('manual', 'photo_ai', 'photo_manual', 'system'))
            )
        ''')

        # Table 5: Product Master Data
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS products (
                product_id TEXT PRIMARY KEY,
                product_name TEXT NOT NULL,
                category TEXT,

                shelf_life_days INTEGER DEFAULT 12,
                reorder_point INTEGER,
                reorder_quantity INTEGER,

                tray_factor INTEGER,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Table 6: Store Information
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS stores (
                store_id TEXT PRIMARY KEY,
                store_name TEXT NOT NULL,
                store_type TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        self.conn.commit()

    def add_product(self, product_id: str, product_name: str,
                    shelf_life_days: int = 12, tray_factor: int = 1,
                    reorder_point: int = None, reorder_quantity: int = None,
                    category: str = 'bread') -> bool:
        """Add or update product master data"""
        try:
            self.cursor.execute('''
                INSERT OR REPLACE INTO products 
                (product_id, product_name, category, shelf_life_days, tray_factor, 
                 reorder_point, reorder_quantity, updated_at)
                VALUES (?, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ''', (product_id, product_name, category, shelf_life_days, tray_factor,
                  reorder_point, reorder_quantity))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding product: {e}")
            return False

    def add_store(self, store_id: str, store_name: str, store_type: str = 'retail') -> bool:
        """Add store information"""
        try:
            self.cursor.execute('''
                INSERT OR REPLACE INTO stores (store_id, store_name, store_type)
                VALUES (?, %s, %s)
            ''', (store_id, store_name, store_type))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding store: {e}")
            return False

    def insert_physical_count(self, product_id: str, store_id: str,
                              quantity: int, count_date: str = None,
                              count_method: str = 'manual',
                              photo_path: str = None, notes: str = None) -> str:
        """
        Insert a physical inventory count (baseline snapshot)

        Args:
            product_id: Product SKU
            store_id: Store identifier
            quantity: Actual counted quantity
            count_date: Date of count (defaults to today)
            count_method: 'manual', 'photo_ai', 'photo_manual'
            photo_path: Path to photo if photo-based count
            notes: Additional notes

        Returns:
            count_id: Unique identifier for this count
        """
        if count_date is None:
            count_date = datetime.now().strftime('%Y-%m-%d')

        count_id = f"count_{uuid.uuid4().hex[:12]}"

        # Calculate what the system thinks inventory should be
        calculated = self.calculate_current_inventory(product_id, store_id)
        variance = quantity - calculated if calculated is not None else None

        try:
            self.cursor.execute('''
                INSERT INTO physical_counts 
                (count_id, product_id, store_id, count_date, quantity_counted,
                 calculated_quantity, variance, count_method, photo_path, notes)
                VALUES (?, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ''', (count_id, product_id, store_id, count_date, quantity,
                  calculated, variance, count_method, photo_path, notes))

            # Also record as transaction
            self._add_transaction(
                product_id, store_id, 'physical_count', quantity, count_date,
                'physical_count', count_id,
                f"Physical count: {quantity} units (variance: {variance})"
            )

            self.conn.commit()
            return count_id
        except Exception as e:
            print(f"Error inserting physical count: {e}")
            self.conn.rollback()
            return None

    def _add_transaction(self, product_id: str, store_id: str,
                         transaction_type: str, quantity: int,
                         transaction_date: str, source: str,
                         source_reference: str = None, notes: str = None) -> str:
        """Internal method to add inventory transaction"""
        transaction_id = f"txn_{uuid.uuid4().hex[:12]}"

        self.cursor.execute('''
            INSERT INTO inventory_transactions
            (transaction_id, product_id, store_id, transaction_type, quantity,
             transaction_date, source, source_reference, notes)
            VALUES (?, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (transaction_id, product_id, store_id, transaction_type, quantity,
              transaction_date, source, source_reference, notes))

        return transaction_id

    def record_delivery(self, product_id: str, store_id: str,
                        quantity: int, delivery_date: str = None,
                        invoice_number: str = None,
                        expiration_date: str = None) -> Tuple[str, List[str]]:
        """
        Record product delivery and create individual tokens

        Args:
            product_id: Product SKU
            store_id: Store identifier
            quantity: Number of units delivered
            delivery_date: Date of delivery (defaults to today)
            invoice_number: Supplier invoice reference
            expiration_date: Override expiration (defaults to shelf_life_days from product)

        Returns:
            (transaction_id, list of token_ids)
        """
        if delivery_date is None:
            delivery_date = datetime.now().strftime('%Y-%m-%d')

        # Get product shelf life
        self.cursor.execute('SELECT shelf_life_days FROM products WHERE product_id = %s',
                            (product_id,))
        row = self.cursor.fetchone()
        shelf_life = row['shelf_life_days'] if row else 12

        # Calculate expiration if not provided
        if expiration_date is None:
            delivery_dt = datetime.strptime(delivery_date, '%Y-%m-%d')
            exp_dt = delivery_dt + timedelta(days=shelf_life)
            expiration_date = exp_dt.strftime('%Y-%m-%d')

        try:
            # Record transaction
            txn_id = self._add_transaction(
                product_id, store_id, 'delivery', quantity, delivery_date,
                'invoice', invoice_number,
                f"Delivery: {quantity} units, expires {expiration_date}"
            )

            # Create individual product tokens
            batch_id = f"batch_{uuid.uuid4().hex[:8]}"
            token_ids = []

            for i in range(quantity):
                token_id = f"{product_id}_{uuid.uuid4().hex[:8]}"

                self.cursor.execute('''
                    INSERT INTO product_tokens
                    (token_id, product_id, store_id, arrival_date, expiration_date,
                     status, status_date, batch_id)
                    VALUES (?, %s, %s, %s, %s, 'in_stock', %s, %s)
                ''', (token_id, product_id, store_id, delivery_date, expiration_date,
                      delivery_date, batch_id))

                token_ids.append(token_id)

            self.conn.commit()
            return (txn_id, token_ids)
        except Exception as e:
            print(f"Error recording delivery: {e}")
            self.conn.rollback()
            return (None, [])

    def record_sales_prediction(self, product_id: str, store_id: str,
                                historical_date: str, predicted_date: str,
                                predicted_quantity: int,
                                confidence: float = 1.0) -> str:
        """
        Record year-over-year sales prediction

        Args:
            product_id: Product SKU
            store_id: Store identifier
            historical_date: Last year's date (e.g., "2024-11-02")
            predicted_date: This year's date (e.g., "2025-11-02")
            predicted_quantity: Expected sales units
            confidence: Prediction confidence (0.0 to 1.0)

        Returns:
            prediction_id
        """
        prediction_id = f"pred_{uuid.uuid4().hex[:12]}"

        try:
            self.cursor.execute('''
                INSERT OR REPLACE INTO sales_predictions
                (prediction_id, product_id, store_id, historical_date, 
                 predicted_date, predicted_quantity, confidence)
                VALUES (?, %s, %s, %s, %s, %s, %s)
            ''', (prediction_id, product_id, store_id, historical_date,
                  predicted_date, predicted_quantity, confidence))

            self.conn.commit()
            return prediction_id
        except Exception as e:
            print(f"Error recording sales prediction: {e}")
            self.conn.rollback()
            return None

    def apply_predicted_sales(self, product_id: str, store_id: str,
                              sale_date: str) -> int:
        """
        Apply predicted sales for a specific date (marks tokens as sold)

        Args:
            product_id: Product SKU
            store_id: Store identifier
            sale_date: Date to apply sales for

        Returns:
            Number of units marked as sold
        """
        # Get prediction for this date
        self.cursor.execute('''
            SELECT predicted_quantity FROM sales_predictions
            WHERE product_id = %s AND store_id = %s AND predicted_date = %s
        ''', (product_id, store_id, sale_date))

        row = self.cursor.fetchone()
        if not row:
            return 0

        predicted_qty = row['predicted_quantity']

        # Get oldest in-stock tokens (FIFO)
        self.cursor.execute('''
            SELECT token_id FROM product_tokens
            WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
            ORDER BY arrival_date ASC, token_id ASC
            LIMIT ?
        ''', (product_id, store_id, predicted_qty))

        tokens = self.cursor.fetchall()
        sold_count = 0

        try:
            for token in tokens:
                self.cursor.execute('''
                    UPDATE product_tokens
                    SET status = 'sold', status_date = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE token_id = %s
                ''', (sale_date, token['token_id']))
                sold_count += 1

            # Record transaction
            if sold_count > 0:
                self._add_transaction(
                    product_id, store_id, 'sale', sold_count, sale_date,
                    'prediction', None,
                    f"Predicted sales: {sold_count} units"
                )

            self.conn.commit()
            return sold_count
        except Exception as e:
            print(f"Error applying predicted sales: {e}")
            self.conn.rollback()
            return 0

    def record_returns(self, product_id: str, store_id: str,
                       quantity: int, return_date: str = None,
                       invoice_number: str = None, reason: str = 'expired') -> str:
        """
        Record product returns/expirations

        Args:
            product_id: Product SKU
            store_id: Store identifier
            quantity: Number of units returned
            return_date: Date of return (defaults to today)
            invoice_number: Return invoice reference
            reason: 'expired', 'damaged', 'other'

        Returns:
            transaction_id
        """
        if return_date is None:
            return_date = datetime.now().strftime('%Y-%m-%d')

        # Mark tokens as expired/returned (oldest first)
        self.cursor.execute('''
            SELECT token_id FROM product_tokens
            WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
            ORDER BY expiration_date ASC, arrival_date ASC
            LIMIT ?
        ''', (product_id, store_id, quantity))

        tokens = self.cursor.fetchall()

        try:
            for token in tokens:
                status = 'returned'  # All returns marked as 'returned' (FIFO removal)
                self.cursor.execute('''
                    UPDATE product_tokens
                    SET status = %s, status_date = %s, consumed_date = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE token_id = %s
                ''', (status, return_date, return_date, token['token_id']))

            # Record transaction
            txn_id = self._add_transaction(
                product_id, store_id, 'return', quantity, return_date,
                'invoice', invoice_number,
                f"Return: {quantity} units ({reason})"
            )

            self.conn.commit()
            return txn_id
        except Exception as e:
            print(f"Error recording returns: {e}")
            self.conn.rollback()
            return None

    def calculate_current_inventory(self, product_id: str, store_id: str) -> int:
        """
        Calculate current inventory based on in-stock tokens

        Returns:
            Number of units currently in stock
        """
        self.cursor.execute('''
            SELECT COUNT(*) as count FROM product_tokens
            WHERE product_id = %s AND store_id = %s AND status = 'in_stock'
        ''', (product_id, store_id))

        row = self.cursor.fetchone()
        return row['count'] if row else 0

    def get_expiring_products(self, store_id: str, days_ahead: int = 2) -> List[Dict]:
        """
        Get products expiring within specified days

        Args:
            store_id: Store identifier
            days_ahead: Number of days to look ahead

        Returns:
            List of products with expiration info
        """
        cutoff_date = (datetime.now() + timedelta(days=days_ahead)).strftime('%Y-%m-%d')

        self.cursor.execute('''
            SELECT product_id, expiration_date, COUNT(*) as quantity
            FROM product_tokens
            WHERE store_id = %s AND status = 'in_stock' 
              AND expiration_date <= %s
            GROUP BY product_id, expiration_date
            ORDER BY expiration_date ASC
        ''', (store_id, cutoff_date))

        return [dict(row) for row in self.cursor.fetchall()]

    def get_inventory_summary(self, store_id: str) -> List[Dict]:
        """Get current inventory summary by product"""
        self.cursor.execute('''
            SELECT 
                pt.product_id,
                p.product_name,
                COUNT(*) as current_stock,
                MIN(pt.expiration_date) as earliest_expiration,
                MAX(pt.expiration_date) as latest_expiration
            FROM product_tokens pt
            LEFT JOIN products p ON pt.product_id = p.product_id
            WHERE pt.store_id = %s AND pt.status = 'in_stock'
            GROUP BY pt.product_id
            ORDER BY p.product_name
        ''', (store_id,))

        return [dict(row) for row in self.cursor.fetchall()]

    def create_product_token(self, product_id: str, store_id: str,
                             arrival_date: str, shelf_life_days: int = 12,
                             batch_id: str = None) -> str:
        """
        Create a single product token (for token generation system)

        Args:
            product_id: Product SKU
            store_id: Store identifier
            arrival_date: Date product arrived/counted
            shelf_life_days: Days until expiration (default 12 = 1.7 weeks)
            batch_id: Batch identifier

        Returns:
            token_id
        """
        token_id = f"{product_id}_{uuid.uuid4().hex[:8]}"

        # Calculate expiration date
        arrival_dt = datetime.strptime(arrival_date, '%Y-%m-%d')
        exp_dt = arrival_dt + timedelta(days=shelf_life_days)
        expiration_date = exp_dt.strftime('%Y-%m-%d')

        # Get product name
        self.cursor.execute('SELECT product_name FROM products WHERE product_id = %s',
                            (product_id,))
        row = self.cursor.fetchone()
        product_name = row['product_name'] if row else None

        self.cursor.execute('''
            INSERT INTO product_tokens
            (token_id, product_id, product_name, store_id, arrival_date, 
             expiration_date, status, status_date, batch_id)
            VALUES (?, %s, %s, %s, %s, %s, 'in_stock', %s, %s)
        ''', (token_id, product_id, product_name, store_id, arrival_date,
              expiration_date, arrival_date, batch_id))

        return token_id

    def process_daily_cleanup(self, store_id: str = None,
                              as_of_date: str = None) -> Dict[str, int]:
        """
        Daily cleanup: Mark expired unsold tokens as 'sold' (sales tracking)

        This is the core of the FIFO sales tracking system:
        - Tokens that reach expiration without being in returns invoice = SOLD
        - These represent customer purchases

        Args:
            store_id: Store to process (None = all stores)
            as_of_date: Process as of specific date (defaults to today)

        Returns:
            Dictionary with stats: {'total_sold': N, 'products_affected': M}
        """
        if as_of_date is None:
            as_of_date = datetime.now().strftime('%Y-%m-%d')

        # Find tokens that expired but are still marked "in_stock"
        # These are products that survived without being returned = SALES!
        query = '''
            SELECT token_id, product_id, expiration_date
            FROM product_tokens
            WHERE status = 'in_stock' 
              AND expiration_date < ?
        '''
        params = [as_of_date]

        if store_id:
            query += ' AND store_id = %s'
            params.append(store_id)

        self.cursor.execute(query, params)
        expired_tokens = self.cursor.fetchall()

        if not expired_tokens:
            return {'total_sold': 0, 'products_affected': 0}

        # Mark these as SOLD (survived expiration = customer bought them)
        sold_count = 0
        products_affected = set()

        try:
            for token in expired_tokens:
                # Mark as sold with consumed_date = expiration_date
                self.cursor.execute('''
                    UPDATE product_tokens
                    SET status = 'sold', 
                        status_date = %s,
                        consumed_date = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE token_id = %s
                ''', (as_of_date, token['expiration_date'], token['token_id']))

                sold_count += 1
                products_affected.add(token['product_id'])

            self.conn.commit()

            return {
                'total_sold': sold_count,
                'products_affected': len(products_affected),
                'date_processed': as_of_date
            }
        except Exception as e:
            print(f"Error in daily cleanup: {e}")
            self.conn.rollback()
            return {'total_sold': 0, 'products_affected': 0, 'error': str(e)}

    def get_sales_report(self, product_id: str, store_id: str,
                         start_date: str, end_date: str) -> Dict:
        """
        Get sales report for a product (tokens marked as 'sold')

        Args:
            product_id: Product SKU
            store_id: Store identifier
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)

        Returns:
            Dictionary with sales stats
        """
        self.cursor.execute('''
            SELECT COUNT(*) as units_sold,
                   MIN(consumed_date) as first_sale,
                   MAX(consumed_date) as last_sale
            FROM product_tokens
            WHERE product_id = %s 
              AND store_id = %s
              AND status = 'sold'
              AND consumed_date BETWEEN ? AND ?
        ''', (product_id, store_id, start_date, end_date))

        row = self.cursor.fetchone()

        return {
            'product_id': product_id,
            'store_id': store_id,
            'period': f"{start_date} to {end_date}",
            'units_sold': row['units_sold'] or 0,
            'first_sale': row['first_sale'],
            'last_sale': row['last_sale']
        }

    def get_sales_by_product(self, store_id: str, start_date: str, end_date: str) -> List[Dict]:
        """
        Get sales summary for all products (STAGE 2: Sales Data Collection)

        Args:
            store_id: Store identifier
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)

        Returns:
            List of products with sales counts
        """
        self.cursor.execute('''
            SELECT 
                t.product_id,
                p.product_name,
                COUNT(*) as units_sold,
                MIN(t.consumed_date) as first_sale,
                MAX(t.consumed_date) as last_sale,
                COUNT(DISTINCT DATE(t.consumed_date)) as days_with_sales
            FROM product_tokens t
            LEFT JOIN products p ON t.product_id = p.product_id
            WHERE t.store_id = %s
              AND t.status = 'sold'
              AND t.consumed_date BETWEEN ? AND ?
            GROUP BY t.product_id, p.product_name
            ORDER BY units_sold DESC
        ''', (store_id, start_date, end_date))

        results = []
        for row in self.cursor.fetchall():
            results.append({
                'product_id': row['product_id'],
                'product_name': row['product_name'] or 'Unknown',
                'units_sold': row['units_sold'],
                'first_sale': row['first_sale'],
                'last_sale': row['last_sale'],
                'days_with_sales': row['days_with_sales']
            })

        return results

    def get_avg_daily_sales(self, product_id: str, store_id: str, days_back: int = 14) -> float:
        """
        Calculate average daily sales for a product (STAGE 3: Smart Ordering)

        Args:
            product_id: Product SKU
            store_id: Store identifier
            days_back: Number of days to look back (default: 14)

        Returns:
            Average units sold per day (0.0 if no sales data)
        """
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')

        self.cursor.execute('''
            SELECT 
                COUNT(*) as total_sold,
                COUNT(DISTINCT DATE(consumed_date)) as days_with_sales
            FROM product_tokens
            WHERE product_id = %s
              AND store_id = %s
              AND status = 'sold'
              AND consumed_date BETWEEN ? AND ?
        ''', (product_id, store_id, start_date, end_date))

        row = self.cursor.fetchone()

        total_sold = row['total_sold'] or 0
        days_with_sales = row['days_with_sales'] or 0

        if days_back == 0:
            return 0.0

        # Return average across ALL days (including zero-sale days)
        return round(total_sold / days_back, 2)

    def get_all_sales_summary(self, store_id: str, days_back: int = 7) -> Dict:
        """
        Get system-wide sales summary (STAGE 2: Monitoring)

        Args:
            store_id: Store identifier
            days_back: Number of days to analyze

        Returns:
            Dictionary with overall sales stats
        """
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')

        self.cursor.execute('''
            SELECT 
                COUNT(*) as total_units_sold,
                COUNT(DISTINCT product_id) as products_sold,
                COUNT(DISTINCT DATE(consumed_date)) as days_with_sales
            FROM product_tokens
            WHERE store_id = %s
              AND status = 'sold'
              AND consumed_date BETWEEN ? AND ?
        ''', (store_id, start_date, end_date))

        row = self.cursor.fetchone()

        return {
            'store_id': store_id,
            'period': f"Last {days_back} days",
            'start_date': start_date,
            'end_date': end_date,
            'total_units_sold': row['total_units_sold'] or 0,
            'products_sold': row['products_sold'] or 0,
            'days_with_sales': row['days_with_sales'] or 0,
            'avg_daily_sales': round((row['total_units_sold'] or 0) / days_back, 2)
        }

    def close(self):
        """Close database connection"""
        self.conn.close()
