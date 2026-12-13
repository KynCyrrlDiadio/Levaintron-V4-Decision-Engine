#!/usr/bin/env python3
"""
AI Product Observer Database - Token Tracking & Sales Velocity Analysis
Tracks deliveries, returns, and infers retail sales for product 500103
Multi-batch overlapping system with Day 10 returns processing
"""

import psycopg2
from psycopg2.extras import RealDictCursor
import uuid
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple


class ObserverDatabase:
    """Manages observer token tracking for product 500103"""

    def __init__(self, database_url=None, timeout=10):
        """Initialize PostgreSQL connection"""
        if database_url is None:
            database_url = os.environ.get('DEMO_DATABASE_URL')
            if not database_url:
                raise ValueError("DEMO_DATABASE_URL environment variable not set")

        self.database_url = database_url
        try:
            self.conn = psycopg2.connect(database_url, connect_timeout=timeout)
            self.conn.autocommit = False
            self.cursor = self.conn.cursor(cursor_factory=RealDictCursor)
            self._create_tables()
        except psycopg2.OperationalError as e:
            print(f"❌ Database connection error: {str(e)}")
            print("   Check if PostgreSQL is running and DEMO_DATABASE_URL is correct")
            raise

    def _kill_stuck_sessions(self):
        """Kill any stuck PostgreSQL sessions for this database"""
        try:
            # Get database name from connection
            self.cursor.execute("SELECT current_database()")
            db_name = self.cursor.fetchone()[0]

            # Create a temporary connection with autocommit to kill sessions
            temp_conn = psycopg2.connect(self.database_url, connect_timeout=5)
            temp_conn.autocommit = True
            temp_cursor = temp_conn.cursor()

            # Kill all other connections to this database
            temp_cursor.execute(f"""
                SELECT pg_terminate_backend(pid) 
                FROM pg_stat_activity 
                WHERE datname = %s AND pid <> pg_backend_pid()
            """, (db_name,))

            temp_cursor.close()
            temp_conn.close()
        except Exception as e:
            # Silently fail - this is just a cleanup attempt
            pass

    def _create_tables(self):
        """Create observer tracking tables"""

        # Table 1: Delivery Token Batches
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS observer_token_batches (
                batch_id VARCHAR PRIMARY KEY,
                product_id VARCHAR NOT NULL,
                delivery_date DATE NOT NULL,
                quantity_delivered INTEGER NOT NULL,

                expected_returns_date DATE NOT NULL,
                actual_returns_date DATE,

                status VARCHAR DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT check_status CHECK (status IN ('active', 'partial_returned', 'returned', 'completed'))
            )
        ''')

        # Table 2: Individual Tokens
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS observer_tokens (
                token_id VARCHAR PRIMARY KEY,
                batch_id VARCHAR NOT NULL REFERENCES observer_token_batches(batch_id),
                product_id VARCHAR NOT NULL,

                delivery_date DATE NOT NULL,
                expiration_date DATE NOT NULL,

                status VARCHAR DEFAULT 'active',
                status_date DATE,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT check_token_status CHECK (status IN ('active', 'inferred_sold', 'returned', 'expired'))
            )
        ''')

        # Table 3: Returns Records (Day 10)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS observer_returns (
                return_id VARCHAR PRIMARY KEY,
                batch_id VARCHAR NOT NULL REFERENCES observer_token_batches(batch_id),
                product_id VARCHAR NOT NULL,

                delivery_date DATE NOT NULL,
                return_date DATE NOT NULL,
                quantity_returned INTEGER NOT NULL,

                tokens_returned TEXT,
                inferred_retail_sales INTEGER,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Table 4: Observer Reports
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS observer_reports (
                report_id VARCHAR PRIMARY KEY,
                product_id VARCHAR NOT NULL,

                report_date DATE NOT NULL,
                report_type VARCHAR,

                total_delivered INTEGER,
                total_returned INTEGER,
                inferred_retail_sales INTEGER,

                active_batches INTEGER,
                batches_day_10 INTEGER,

                unaccounted_units INTEGER,
                waste_percentage FLOAT,

                alerts TEXT,

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Indexes
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_batches_delivery_date 
            ON observer_token_batches(delivery_date)
        ''')

        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_batches_status 
            ON observer_token_batches(status)
        ''')

        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_tokens_batch 
            ON observer_tokens(batch_id, status)
        ''')

        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_returns_batch 
            ON observer_returns(batch_id, return_date)
        ''')

        self.conn.commit()

    def record_delivery(self, product_id: str, delivery_date: str,
                        quantity: int, delivery_day: str = None,
                        actual_returns_date: str = None) -> Dict:
        """
        Record a delivery and create token batch

        Args:
            product_id: Product ID (e.g., '500103')
            delivery_date: Delivery date (YYYY-MM-DD)
            quantity: Units delivered
            delivery_day: Day of week (Mon, Tue, Thu, Fri) - for reference
            actual_returns_date: Actual return date (YYYY-MM-DD) - if None, uses delivery_date + 10 days

        Returns:
            dict with batch_id and status
        """
        try:
            batch_id = f"{product_id}-{delivery_date}"

            # Calculate dates
            delivery_dt = datetime.strptime(delivery_date, '%Y-%m-%d')
            expected_returns = (delivery_dt + timedelta(days=10)).date()

            # Use actual return date if provided, otherwise use expected
            actual_returns = None
            if actual_returns_date:
                actual_returns = datetime.strptime(actual_returns_date, '%Y-%m-%d').date()

            # Create batch
            self.cursor.execute('''
                INSERT INTO observer_token_batches 
                (batch_id, product_id, delivery_date, quantity_delivered, 
                 expected_returns_date, actual_returns_date, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'active')
                ON CONFLICT (batch_id) DO NOTHING
            ''', (batch_id, product_id, delivery_date, quantity, expected_returns, actual_returns))

            # Create individual tokens
            for i in range(1, quantity + 1):
                token_id = f"{batch_id}-{i:03d}"
                expiration_date = (delivery_dt + timedelta(days=13)).date()

                self.cursor.execute('''
                    INSERT INTO observer_tokens 
                    (token_id, batch_id, product_id, delivery_date, 
                     expiration_date, status)
                    VALUES (%s, %s, %s, %s, %s, 'active')
                    ON CONFLICT (token_id) DO NOTHING
                ''', (token_id, batch_id, product_id, delivery_date, expiration_date))

            self.conn.commit()

            return {
                'success': True,
                'batch_id': batch_id,
                'product_id': product_id,
                'delivery_date': delivery_date,
                'quantity': quantity,
                'expected_returns_date': str(expected_returns),
                'actual_returns_date': str(actual_returns) if actual_returns else None,
                'tokens_created': quantity,
                'message': f"Created batch {batch_id} with {quantity} tokens"
            }

        except Exception as e:
            self.conn.rollback()
            return {
                'success': False,
                'error': str(e)
            }

    def update_batch_return_date(self, batch_id: str, actual_returns_date: str) -> Dict:
        """
        Update actual return date for a batch

        Args:
            batch_id: Batch ID (product-YYYY-MM-DD)
            actual_returns_date: Actual return date (YYYY-MM-DD)

        Returns:
            dict with success status
        """
        try:
            actual_returns = datetime.strptime(actual_returns_date, '%Y-%m-%d').date()

            self.cursor.execute('''
                UPDATE observer_token_batches 
                SET actual_returns_date = %s, updated_at = CURRENT_TIMESTAMP
                WHERE batch_id = %s
                RETURNING batch_id, delivery_date, expected_returns_date, actual_returns_date
            ''', (actual_returns, batch_id))

            result = self.cursor.fetchone()
            self.conn.commit()

            if not result:
                return {
                    'success': False,
                    'error': f"Batch {batch_id} not found"
                }

            return {
                'success': True,
                'batch_id': batch_id,
                'expected_returns_date': str(result['expected_returns_date']),
                'actual_returns_date': str(result['actual_returns_date']),
                'message': f"Updated return date for batch {batch_id}"
            }

        except Exception as e:
            self.conn.rollback()
            return {
                'success': False,
                'error': str(e)
            }

    def record_returns(self, product_id: str, return_date: str,
                       quantity_returned: int) -> Dict:
        """
        Record returns invoice (Day 10 of oldest batch)

        Args:
            product_id: Product ID
            return_date: Date of returns (YYYY-MM-DD)
            quantity_returned: Units returned

        Returns:
            dict with processing details
        """
        try:
            return_dt = datetime.strptime(return_date, '%Y-%m-%d')

            # Find batch that's exactly 10 days old (oldest first)
            delivery_date = (return_dt - timedelta(days=10)).date()
            batch_id = f"{product_id}-{delivery_date}"

            # Get batch info
            self.cursor.execute('''
                SELECT * FROM observer_token_batches 
                WHERE batch_id = %s
            ''', (batch_id,))

            batch = self.cursor.fetchone()

            if not batch:
                return {
                    'success': False,
                    'error': f"Batch {batch_id} not found for return date {return_date}"
                }

            # Mark newest tokens as returned (reverse FIFO) using CTE for PostgreSQL
            self.cursor.execute('''
                WITH tokens_to_update AS (
                    SELECT token_id FROM observer_tokens 
                    WHERE batch_id = %s AND status = 'active'
                    ORDER BY token_id DESC
                    LIMIT %s
                )
                UPDATE observer_tokens 
                SET status = 'returned', status_date = %s, updated_at = CURRENT_TIMESTAMP
                WHERE token_id IN (SELECT token_id FROM tokens_to_update)
                RETURNING token_id
            ''', (batch_id, quantity_returned, return_date))

            returned_tokens = [row['token_id'] for row in self.cursor.fetchall()]

            # Calculate inferred retail sales
            inferred_sales = batch['quantity_delivered'] - quantity_returned

            # Record return
            return_id = str(uuid.uuid4())
            self.cursor.execute('''
                INSERT INTO observer_returns 
                (return_id, batch_id, product_id, delivery_date, return_date, 
                 quantity_returned, tokens_returned, inferred_retail_sales)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ''', (return_id, batch_id, product_id, str(delivery_date), return_date,
                  quantity_returned, ','.join(returned_tokens), inferred_sales))

            # Update batch status
            if quantity_returned == batch['quantity_delivered']:
                new_status = 'returned'
            else:
                new_status = 'partial_returned'

            self.cursor.execute('''
                UPDATE observer_token_batches 
                SET status = %s, actual_returns_date = %s, updated_at = CURRENT_TIMESTAMP
                WHERE batch_id = %s
            ''', (new_status, return_date, batch_id))

            self.conn.commit()

            return {
                'success': True,
                'return_id': return_id,
                'batch_id': batch_id,
                'delivery_date': str(delivery_date),
                'return_date': return_date,
                'quantity_delivered': batch['quantity_delivered'],
                'quantity_returned': quantity_returned,
                'inferred_retail_sales': inferred_sales,
                'waste_percentage': round((quantity_returned / batch['quantity_delivered']) * 100, 1),
                'tokens_returned': len(returned_tokens),
                'message': f"Processed returns for batch {batch_id}: {inferred_sales} units inferred sold"
            }

        except Exception as e:
            self.conn.rollback()
            return {
                'success': False,
                'error': str(e)
            }

    def get_active_batches(self, product_id: str) -> Dict:
        """Get all currently active batches"""
        try:
            self.cursor.execute('''
                SELECT 
                    batch_id, product_id, delivery_date, quantity_delivered,
                    expected_returns_date, actual_returns_date, status,
                    CURRENT_DATE - delivery_date as days_in_market
                FROM observer_token_batches 
                WHERE product_id = %s AND status IN ('active', 'partial_returned')
                ORDER BY delivery_date ASC
            ''', (product_id,))

            batches = self.cursor.fetchall()

            return {
                'success': True,
                'product_id': product_id,
                'active_batches': len(batches),
                'batches': [dict(row) for row in batches]
            }

        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }

    def generate_observer_report(self, product_id: str) -> Dict:
        """Generate comprehensive observer report"""
        try:
            # Get all batches (active + completed)
            self.cursor.execute('''
                SELECT COUNT(*) as total_batches,
                       SUM(quantity_delivered) as total_delivered
                FROM observer_token_batches 
                WHERE product_id = %s
            ''', (product_id,))

            batch_stats = self.cursor.fetchone()

            # Get all returns
            self.cursor.execute('''
                SELECT COUNT(*) as return_count,
                       SUM(quantity_returned) as total_returned,
                       SUM(inferred_retail_sales) as total_inferred_sales
                FROM observer_returns 
                WHERE product_id = %s
            ''', (product_id,))

            returns_stats = self.cursor.fetchone()

            # Get active batches
            self.cursor.execute('''
                SELECT COUNT(*) as active_count,
                       COUNT(CASE WHEN CURRENT_DATE - delivery_date >= 10 
                                  THEN 1 END) as day_10_plus
                FROM observer_token_batches 
                WHERE product_id = %s AND status IN ('active', 'partial_returned')
            ''', (product_id,))

            active_stats = self.cursor.fetchone()

            # Calculate metrics
            total_delivered = batch_stats['total_delivered'] or 0
            total_returned = returns_stats['total_returned'] or 0
            total_inferred_sales = returns_stats['total_inferred_sales'] or 0

            waste_pct = (total_returned / total_delivered * 100) if total_delivered > 0 else 0

            # Generate alerts
            alerts = []
            if waste_pct > 30:
                alerts.append(f"🔴 High waste: {waste_pct:.1f}% returns")
            elif waste_pct < 5:
                alerts.append(f"🟡 Low waste: {waste_pct:.1f}% (possible stockout signal)")
            else:
                alerts.append(f"🟢 Optimal waste: {waste_pct:.1f}%")

            if active_stats['active_count'] > 0:
                alerts.append(f"📦 {active_stats['active_count']} active batches")

            if active_stats['day_10_plus'] > 0:
                alerts.append(f"⏰ {active_stats['day_10_plus']} batches at/past Day 10")

            # Save report
            report_id = str(uuid.uuid4())
            self.cursor.execute('''
                INSERT INTO observer_reports 
                (report_id, product_id, report_date, report_type, 
                 total_delivered, total_returned, inferred_retail_sales,
                 active_batches, batches_day_10, waste_percentage, alerts)
                VALUES (%s, %s, CURRENT_DATE, 'daily_summary',
                        %s, %s, %s, %s, %s, %s, %s)
            ''', (report_id, product_id, total_delivered, total_returned,
                  total_inferred_sales, active_stats['active_count'],
                  active_stats['day_10_plus'], waste_pct, '|'.join(alerts)))

            self.conn.commit()

            return {
                'success': True,
                'report_id': report_id,
                'product_id': product_id,
                'report_date': str(datetime.now().date()),
                'statistics': {
                    'total_batches': batch_stats['total_batches'],
                    'total_delivered': total_delivered,
                    'total_returned': total_returned,
                    'inferred_retail_sales': total_inferred_sales,
                    'waste_percentage': round(waste_pct, 1),
                    'active_batches': active_stats['active_count'],
                    'day_10_plus_batches': active_stats['day_10_plus']
                },
                'alerts': alerts
            }

        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }

    def reset_database(self) -> Dict:
        """⚠️ DANGEROUS: Drop all tables and start fresh"""
        import time

        try:
            print("  📋 Step 1: Closing current connection (may be broken)...")
            try:
                self.cursor.close()
            except:
                pass
            try:
                self.conn.close()
            except:
                pass
            print("  ✅ Current connection closed")

            time.sleep(0.5)

            print("  📋 Step 2: Creating fresh connection with autocommit...")
            fresh_conn = psycopg2.connect(self.database_url, connect_timeout=10)
            fresh_conn.autocommit = True
            fresh_cursor = fresh_conn.cursor()
            print("  ✅ Fresh connection established")

            print("  📋 Step 3: Killing other stuck connections...")
            try:
                fresh_cursor.execute("""
                    SELECT pg_terminate_backend(pid) 
                    FROM pg_stat_activity 
                    WHERE datname = current_database() AND pid <> pg_backend_pid()
                """)
                fresh_conn.commit()
                print("  ✅ Stuck connections terminated")
            except Exception as e:
                print(f"  ⚠️  Could not kill other connections: {str(e)[:40]}")

            time.sleep(0.5)

            print("  📋 Step 4: Dropping all tables...")
            tables_to_drop = [
                'observer_returns',
                'observer_tokens',
                'observer_token_batches',
                'observer_reports',
                'return_events'
            ]

            for table in tables_to_drop:
                try:
                    print(f"    🗑️  Dropping {table}...", end='', flush=True)
                    fresh_cursor.execute(f'DROP TABLE IF EXISTS {table} CASCADE')
                    print(" ✅")
                except Exception as e:
                    print(f" ⚠️  {str(e)[:30]}")

            print("  ✅ All tables dropped")

            print("  📋 Step 5: Recreating empty tables...")
            # Switch to non-autocommit for table creation
            fresh_conn.autocommit = False
            fresh_cursor = fresh_conn.cursor(cursor_factory=RealDictCursor)

            # Recreate all tables
            fresh_cursor.execute('''
                CREATE TABLE IF NOT EXISTS observer_token_batches (
                    batch_id VARCHAR PRIMARY KEY,
                    product_id VARCHAR NOT NULL,
                    delivery_date DATE NOT NULL,
                    quantity_delivered INTEGER NOT NULL,
                    expected_returns_date DATE NOT NULL,
                    actual_returns_date DATE,
                    status VARCHAR DEFAULT 'active',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT check_status CHECK (status IN ('active', 'partial_returned', 'returned', 'completed'))
                )
            ''')

            fresh_cursor.execute('''
                CREATE TABLE IF NOT EXISTS observer_tokens (
                    token_id VARCHAR PRIMARY KEY,
                    batch_id VARCHAR NOT NULL REFERENCES observer_token_batches(batch_id),
                    product_id VARCHAR NOT NULL,
                    delivery_date DATE NOT NULL,
                    expiration_date DATE NOT NULL,
                    status VARCHAR DEFAULT 'active',
                    status_date DATE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT check_token_status CHECK (status IN ('active', 'inferred_sold', 'returned', 'expired'))
                )
            ''')

            fresh_cursor.execute('''
                CREATE TABLE IF NOT EXISTS observer_returns (
                    return_id VARCHAR PRIMARY KEY,
                    batch_id VARCHAR NOT NULL REFERENCES observer_token_batches(batch_id),
                    product_id VARCHAR NOT NULL,
                    delivery_date DATE NOT NULL,
                    return_date DATE NOT NULL,
                    quantity_returned INTEGER NOT NULL,
                    tokens_returned TEXT,
                    inferred_retail_sales INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            fresh_cursor.execute('''
                CREATE TABLE IF NOT EXISTS observer_reports (
                    report_id VARCHAR PRIMARY KEY,
                    product_id VARCHAR NOT NULL,
                    report_date DATE NOT NULL,
                    report_type VARCHAR,
                    total_delivered INTEGER,
                    total_returned INTEGER,
                    inferred_retail_sales INTEGER,
                    active_batches INTEGER,
                    batches_day_10 INTEGER,
                    unaccounted_units INTEGER,
                    waste_percentage FLOAT,
                    alerts TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            fresh_conn.commit()
            print("  ✅ Tables recreated")

            print("  📋 Step 6: Reconnecting application...")
            fresh_cursor.close()
            fresh_conn.close()

            # Reconnect this object
            self.conn = psycopg2.connect(self.database_url, connect_timeout=10)
            self.conn.autocommit = False
            self.cursor = self.conn.cursor(cursor_factory=RealDictCursor)
            print("  ✅ Application reconnected")

            return {
                'success': True,
                'message': '✅ Database reset complete - all tables cleared and recreated empty'
            }

        except Exception as e:
            print(f"\n  ❌ Error during reset: {str(e)}")
            try:
                self.conn = psycopg2.connect(self.database_url, connect_timeout=10)
                self.cursor = self.conn.cursor(cursor_factory=RealDictCursor)
            except:
                pass
            return {
                'success': False,
                'error': str(e)
            }

    def close(self):
        """Close database connection"""
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()
