#!/usr/bin/env python3
"""
Return Tracker - Deep analysis of product returns
Track returns by reason, batch, and day to reverse-engineer actual sales
"""

import psycopg2
from psycopg2.extras import RealDictCursor
import uuid
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional


class ReturnTracker:
    """Track and analyze returns to infer true sales patterns"""
    
    def __init__(self, database_url=None):
        """Initialize PostgreSQL connection"""
        if database_url is None:
            database_url = os.environ.get('DEMO_DATABASE_URL')
            if not database_url:
                raise ValueError("DEMO_DATABASE_URL environment variable not set")
        
        self.database_url = database_url
        self.conn = psycopg2.connect(database_url)
        self.conn.autocommit = False
        self.cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        self._create_tables()
    
    def _create_tables(self):
        """Create return tracking tables"""
        
        # Table 1: Return Events (granular)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS return_events (
                event_id VARCHAR PRIMARY KEY,
                product_id VARCHAR NOT NULL,
                batch_id VARCHAR NOT NULL,
                
                return_date DATE NOT NULL,
                quantity_returned INTEGER NOT NULL,
                
                reason_code VARCHAR NOT NULL,
                reason_detail TEXT,
                
                batch_age_days INTEGER,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                
                CONSTRAINT check_reason CHECK (reason_code IN ('expired', 'damaged', 'customer_return', 'overstock', 'quality_issue', 'other'))
            )
        ''')
        
        # Table 2: Return Patterns (daily aggregates)
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS return_patterns (
                pattern_id VARCHAR PRIMARY KEY,
                product_id VARCHAR NOT NULL,
                
                observation_date DATE NOT NULL,
                day_of_week VARCHAR,
                
                total_returned INTEGER,
                expired_qty INTEGER,
                damaged_qty INTEGER,
                customer_return_qty INTEGER,
                overstock_qty INTEGER,
                
                batches_affected INTEGER,
                average_batch_age_days FLOAT,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                
                UNIQUE(product_id, observation_date)
            )
        ''')
        
        # Table 3: Return Analytics
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS return_analytics (
                analytics_id VARCHAR PRIMARY KEY,
                product_id VARCHAR NOT NULL,
                
                period_start DATE NOT NULL,
                period_end DATE NOT NULL,
                
                total_returns INTEGER,
                inferred_retail_sales INTEGER,
                
                return_rate_pct FLOAT,
                waste_rate_pct FLOAT,
                
                peak_return_reason VARCHAR,
                peak_return_day_of_week VARCHAR,
                
                average_return_qty_per_event FLOAT,
                
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Indexes
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_return_events_date 
            ON return_events(return_date, product_id)
        ''')
        
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_return_events_batch 
            ON return_events(batch_id)
        ''')
        
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_return_events_reason 
            ON return_events(reason_code)
        ''')
        
        self.cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_return_patterns_date 
            ON return_patterns(observation_date, product_id)
        ''')
        
        self.conn.commit()
    
    def record_return_event(self, product_id: str, batch_id: str, return_date: str,
                           quantity: int, reason_code: str, 
                           reason_detail: str = None) -> Dict:
        """
        Record a detailed return event
        
        Args:
            product_id: Product ID (500103)
            batch_id: Batch ID (500103-YYYY-MM-DD)
            return_date: When returned (YYYY-MM-DD)
            quantity: Units returned
            reason_code: expired|damaged|customer_return|overstock|quality_issue|other
            reason_detail: Additional notes
        
        Returns:
            dict with event details and inferred sales
        """
        try:
            event_id = str(uuid.uuid4())
            
            # Parse dates
            return_dt = datetime.strptime(return_date, '%Y-%m-%d')
            
            # Extract batch delivery date from batch_id
            batch_parts = batch_id.split('-')
            delivery_date_str = f"{batch_parts[-3]}-{batch_parts[-2]}-{batch_parts[-1]}"
            delivery_dt = datetime.strptime(delivery_date_str, '%Y-%m-%d')
            batch_age = (return_dt - delivery_dt).days
            
            # Record event
            self.cursor.execute('''
                INSERT INTO return_events 
                (event_id, product_id, batch_id, return_date, quantity_returned,
                 reason_code, reason_detail, batch_age_days)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ''', (event_id, product_id, batch_id, return_date, quantity,
                  reason_code, reason_detail, batch_age))
            
            self.conn.commit()
            
            return {
                'success': True,
                'event_id': event_id,
                'batch_id': batch_id,
                'quantity_returned': quantity,
                'batch_age_days': batch_age,
                'reason': reason_code,
                'message': f"Recorded return: {quantity} units ({reason_code}), batch age {batch_age} days"
            }
        
        except Exception as e:
            self.conn.rollback()
            return {
                'success': False,
                'error': str(e)
            }
    
    def analyze_return_patterns(self, product_id: str, analysis_date: str = None) -> Dict:
        """
        Analyze return patterns for a date
        
        Args:
            product_id: Product ID
            analysis_date: Date to analyze (YYYY-MM-DD), defaults to today
        
        Returns:
            dict with patterns and insights
        """
        try:
            if analysis_date is None:
                analysis_date = datetime.now().date()
            else:
                analysis_date = datetime.strptime(analysis_date, '%Y-%m-%d').date()
            
            # Get all returns for this date
            self.cursor.execute('''
                SELECT reason_code, SUM(quantity_returned) as qty, COUNT(*) as events
                FROM return_events 
                WHERE product_id = %s AND return_date = %s
                GROUP BY reason_code
                ORDER BY qty DESC
            ''', (product_id, analysis_date))
            
            reason_breakdown = self.cursor.fetchall()
            
            # Get daily aggregates
            self.cursor.execute('''
                SELECT SUM(quantity_returned) as total_returned,
                       SUM(CASE WHEN reason_code = 'expired' THEN quantity_returned ELSE 0 END) as expired_qty,
                       SUM(CASE WHEN reason_code = 'damaged' THEN quantity_returned ELSE 0 END) as damaged_qty,
                       SUM(CASE WHEN reason_code = 'customer_return' THEN quantity_returned ELSE 0 END) as customer_qty,
                       SUM(CASE WHEN reason_code = 'overstock' THEN quantity_returned ELSE 0 END) as overstock_qty,
                       COUNT(DISTINCT batch_id) as batches_affected,
                       AVG(batch_age_days) as avg_batch_age
                FROM return_events 
                WHERE product_id = %s AND return_date = %s
            ''', (product_id, analysis_date))
            
            daily_stats = self.cursor.fetchone()
            
            # Save pattern
            pattern_id = str(uuid.uuid4())
            day_of_week = analysis_date.strftime('%A')
            
            self.cursor.execute('''
                INSERT INTO return_patterns 
                (pattern_id, product_id, observation_date, day_of_week,
                 total_returned, expired_qty, damaged_qty, customer_return_qty, overstock_qty,
                 batches_affected, average_batch_age_days)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (product_id, observation_date) DO UPDATE SET
                    total_returned = EXCLUDED.total_returned,
                    expired_qty = EXCLUDED.expired_qty,
                    damaged_qty = EXCLUDED.damaged_qty,
                    customer_return_qty = EXCLUDED.customer_return_qty,
                    overstock_qty = EXCLUDED.overstock_qty,
                    batches_affected = EXCLUDED.batches_affected,
                    average_batch_age_days = EXCLUDED.average_batch_age_days
            ''', (pattern_id, product_id, analysis_date, day_of_week,
                  daily_stats['total_returned'], daily_stats['expired_qty'],
                  daily_stats['damaged_qty'], daily_stats['customer_qty'],
                  daily_stats['overstock_qty'], daily_stats['batches_affected'],
                  daily_stats['avg_batch_age']))
            
            self.conn.commit()
            
            return {
                'success': True,
                'observation_date': str(analysis_date),
                'day_of_week': day_of_week,
                'total_returned': daily_stats['total_returned'] or 0,
                'reason_breakdown': [
                    {
                        'reason': row['reason_code'],
                        'quantity': row['qty'],
                        'events': row['events']
                    }
                    for row in reason_breakdown
                ],
                'batches_affected': daily_stats['batches_affected'],
                'average_batch_age_days': round(daily_stats['avg_batch_age'], 1) if daily_stats['avg_batch_age'] else 0
            }
        
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
    
    def generate_return_report(self, product_id: str, days_back: int = 30) -> Dict:
        """
        Generate comprehensive return analysis report
        
        Args:
            product_id: Product ID
            days_back: How many days to analyze (default 30)
        
        Returns:
            dict with analytics and trends
        """
        try:
            end_date = datetime.now().date()
            start_date = end_date - timedelta(days=days_back)
            
            # Total returns analysis
            self.cursor.execute('''
                SELECT 
                    SUM(quantity_returned) as total_returns,
                    COUNT(DISTINCT batch_id) as unique_batches,
                    AVG(batch_age_days) as avg_batch_age,
                    MAX(quantity_returned) as max_single_return,
                    COUNT(*) as total_events
                FROM return_events 
                WHERE product_id = %s AND return_date BETWEEN %s AND %s
            ''', (product_id, start_date, end_date))
            
            overall_stats = self.cursor.fetchone()
            
            # Return reason breakdown
            self.cursor.execute('''
                SELECT reason_code, SUM(quantity_returned) as qty, COUNT(*) as events
                FROM return_events 
                WHERE product_id = %s AND return_date BETWEEN %s AND %s
                GROUP BY reason_code
                ORDER BY qty DESC
            ''', (product_id, start_date, end_date))
            
            reason_stats = self.cursor.fetchall()
            
            # Day of week trends
            self.cursor.execute('''
                SELECT day_of_week, SUM(total_returned) as qty
                FROM return_patterns 
                WHERE product_id = %s AND observation_date BETWEEN %s AND %s
                GROUP BY day_of_week
                ORDER BY qty DESC
            ''', (product_id, start_date, end_date))
            
            day_trends = self.cursor.fetchall()
            
            # Save analytics report
            analytics_id = str(uuid.uuid4())
            
            total_returns = overall_stats['total_returns'] or 0
            
            self.cursor.execute('''
                INSERT INTO return_analytics 
                (analytics_id, product_id, period_start, period_end,
                 total_returns, peak_return_reason, peak_return_day_of_week,
                 average_return_qty_per_event)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ''', (analytics_id, product_id, start_date, end_date,
                  total_returns,
                  reason_stats[0]['reason_code'] if reason_stats else 'unknown',
                  day_trends[0]['day_of_week'] if day_trends else 'unknown',
                  round(total_returns / (overall_stats['total_events'] or 1), 1)))
            
            self.conn.commit()
            
            return {
                'success': True,
                'product_id': product_id,
                'period': f"{start_date} to {end_date}",
                'statistics': {
                    'total_returns': total_returns,
                    'unique_batches': overall_stats['unique_batches'],
                    'avg_batch_age_days': round(overall_stats['avg_batch_age'], 1) if overall_stats['avg_batch_age'] else 0,
                    'total_events': overall_stats['total_events'],
                    'avg_per_event': round(total_returns / (overall_stats['total_events'] or 1), 1)
                },
                'reason_breakdown': [
                    {'reason': row['reason_code'], 'quantity': row['qty'], 'events': row['events']}
                    for row in reason_stats
                ],
                'day_of_week_trends': [
                    {'day': row['day_of_week'], 'total_returned': row['qty']}
                    for row in day_trends
                ]
            }
        
        except Exception as e:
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
