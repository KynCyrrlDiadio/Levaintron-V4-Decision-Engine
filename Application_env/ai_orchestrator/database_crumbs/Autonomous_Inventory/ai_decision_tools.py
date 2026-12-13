#!/usr/bin/env python3
"""
AI Decision Tools - Inventory Analysis for Autonomous Ordering
Provides real-time inventory insights for Groq AI to make ordering decisions
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent))

from config import get_database
from datetime import datetime, timedelta
from typing import Dict, List, Optional

def serialize_date(d):
    """Convert date object to string if needed"""
    if d is None:
        return None
    return str(d) if hasattr(d, 'strftime') else d


class InventoryAnalyzer:
    """Analyzes inventory for autonomous ordering decisions"""

    def __init__(self, store_id='70012004'):
        """
        Initialize inventory analyzer

        Args:
            store_id: Store identifier (default: Market Demo)
        """
        self.db = get_database()
        self.store_id = store_id

    def get_current_stock(self, product_id) -> Dict:
        
        """
        
        Get current stock level for a product

        Returns:
            dict with total_units, expiring_soon, oldest_expiry, newest_expiry
        """
        product_id = str(product_id)  # Ensure string type
        self.db.cursor.execute('''
            SELECT 
                COUNT(*) as total_units,
                MIN(expiration_date) as oldest_expiry,
                MAX(expiration_date) as newest_expiry
            FROM product_tokens
            WHERE product_id = %s AND status = 'in_stock'
        ''', (product_id,))

        result = self.db.cursor.fetchone()

        if not result or result['total_units'] == 0:
            return {
                'product_id': product_id,
                'total_units': 0,
                'expiring_soon': 0,
                'oldest_expiry': None,
                'newest_expiry': None,
                'status': 'OUT_OF_STOCK'
            }

        total_units = result['total_units']
        oldest_expiry = result['oldest_expiry']
        newest_expiry = result['newest_expiry']

        # Count units expiring in next 3 days
        three_days_from_now = (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%d')

        self.db.cursor.execute('''
            SELECT COUNT(*) as count
            FROM product_tokens
            WHERE product_id = %s 
            AND status = 'in_stock'
            AND expiration_date <= %s
        ''', (product_id, three_days_from_now))

        expiring_soon = self.db.cursor.fetchone()['count']

        # Get product info
        self.db.cursor.execute('''
            SELECT product_name, shelf_life_days
            FROM products
            WHERE product_id = %s
        ''', (product_id,))

        product_info = self.db.cursor.fetchone()

        return {
            'product_id': product_id,
            'product_name': product_info['product_name'] if product_info else 'Unknown',
            'total_units': total_units,
            'expiring_soon_3days': expiring_soon,
            'oldest_expiry': serialize_date(oldest_expiry),
            'newest_expiry': serialize_date(newest_expiry),
            'shelf_life_days': product_info['shelf_life_days'] if product_info else 12,
            'status': 'IN_STOCK'
        }

    def get_expiring_products(self, days_threshold: int = 3) -> List[Dict]:
        """
        Get all products with units expiring soon

        Args:
            days_threshold: Number of days to look ahead (default: 3)

        Returns:
            List of products with expiring units
        """
        try:
            threshold_date = (datetime.now() + timedelta(days=days_threshold)).strftime('%Y-%m-%d')

            self.db.cursor.execute('''
                                   SELECT t.product_id,
                                          p.product_name,
                                          t.expiration_date,
                                          COUNT(*) as units_expiring
                                   FROM product_tokens t
                                            LEFT JOIN products p ON t.product_id = p.product_id
                                   WHERE t.status = 'in_stock'
                                     AND t.expiration_date <= %s
                                   GROUP BY t.product_id, p.product_name, t.expiration_date
                                   ORDER BY t.expiration_date, units_expiring DESC
                                   ''', (threshold_date,))

            results = []
            for row in self.db.cursor.fetchall():
                results.append({
                    'product_id': row['product_id'],
                    'product_name': row['product_name'],
                    'expiration_date': serialize_date(row['expiration_date']),
                    'units_expiring': row['units_expiring'],
                    'days_until_expiry': (row['expiration_date'] - datetime.now().date()).days if hasattr(
                        row['expiration_date'], 'strftime') else (datetime.strptime(str(row['expiration_date']),
                                                                                    '%Y-%m-%d').date() - datetime.now().date()).days
                })

            return results

        except Exception as e:
            try:
                self.db.conn.rollback()
            except:
                pass
            raise e  # Re-raise so caller sees the error



    def get_stock_by_expiry_date(self, product_id: str) -> List[Dict]:
        """
        product_id = str(product_id)
        Get stock breakdown by expiration date for a product

        Returns:
            List of batches with expiry dates and quantities
        """
        product_id = str(product_id)  # Ensure string type
        self.db.cursor.execute('''
            SELECT 
                expiration_date,
                COUNT(*) as units,
                MIN(arrival_date) as earliest_arrival
            FROM product_tokens
            WHERE product_id = %s AND status = 'in_stock'
            GROUP BY expiration_date
            ORDER BY expiration_date
        ''', (product_id,))

        batches = []
        for row in self.db.cursor.fetchall():
            exp_date = row['expiration_date']
            if hasattr(exp_date, 'strftime'):  # Already a date object
                days_until_expiry = (exp_date - datetime.now().date()).days
            else:  # String, needs parsing
                days_until_expiry = (datetime.strptime(str(exp_date), '%Y-%m-%d').date() - datetime.now().date()).days

            batches.append({
                'expiration_date': serialize_date(row['expiration_date']),
                'units': row['units'],
                'earliest_arrival': serialize_date(row['earliest_arrival']),
                'days_until_expiry': days_until_expiry,
                'fifo_priority': 1 if days_until_expiry <= 3 else 2 if days_until_expiry <= 7 else 3
            })

        return batches

    def calculate_reorder_recommendation(self, product_id: str,
                                         target_days_coverage: int = 7) -> Dict:
        """
        product_id = str(product_id)
        Calculate if product needs reordering using STAGE 1: Simple Reorder Logic

        STAGE 1: Conservative approach (no sales data required)
        - If current_stock <= reorder_point: order reorder_quantity
        - Both reorder_point and reorder_quantity = tray_factor × 2
        - Safe 2-tray buffer prevents stockouts

        STAGE 3 (FUTURE): Will use real sales data for smart ordering

        Args:
            product_id: Product to analyze
            target_days_coverage: Desired days of inventory coverage (not used in Stage 1)

        Returns:
            Recommendation with order quantity
        """
        stock_info = self.get_current_stock(product_id)
        batches = self.get_stock_by_expiry_date(product_id)

        total_units = stock_info['total_units']
        expiring_soon = stock_info.get('expiring_soon_3days', 0)

        # Get reorder parameters from products table
        self.db.cursor.execute('''
            SELECT reorder_point, reorder_quantity, tray_factor
            FROM products
            WHERE product_id = %s
        ''', (product_id,))

        reorder_params = self.db.cursor.fetchone()

        if not reorder_params:
            # Product not in master data - use conservative defaults
            reorder_point = 18  # 2 trays worth (assuming tray_factor=9)
            reorder_quantity = 18
        else:
            reorder_point = reorder_params['reorder_point'] or (reorder_params['tray_factor'] * 2)
            reorder_quantity = reorder_params['reorder_quantity'] or (reorder_params['tray_factor'] * 2)

        # STAGE 1 LOGIC: Pure threshold-based ordering
        # ONLY order when stock <= reorder_point (no exceptions)
        should_order = False
        urgency = 'NORMAL'
        reason = ''
        recommended_qty = 0

        if total_units == 0:
            # Critical: Out of stock
            should_order = True
            urgency = 'CRITICAL'
            reason = 'OUT OF STOCK'
            recommended_qty = reorder_quantity

        elif total_units <= reorder_point:
            # At or below reorder threshold - trigger order
            should_order = True

            # Calculate urgency based on stock level
            if total_units <= reorder_point * 0.5:
                urgency = 'HIGH'
                reason = f'Stock at {total_units} units (50% below reorder point of {reorder_point})'
            else:
                urgency = 'MEDIUM'
                reason = f'Stock at {total_units} units (at/below reorder point of {reorder_point})'

            recommended_qty = reorder_quantity

        else:
            # Above reorder point - NO ORDER (Stage 1 is strict threshold)
            should_order = False
            reason = f'Sufficient stock: {total_units} units (above reorder point of {reorder_point})'
            recommended_qty = 0

            # Note: Stage 3 will add smart logic for expiring stock
            # For now, Stage 1 is conservative threshold-only

        return {
            'product_id': product_id,
            'product_name': stock_info.get('product_name', 'Unknown'),
            'should_order': should_order,
            'urgency': urgency,
            'reason': reason,
            'recommended_quantity': int(recommended_qty),
            'current_stock': total_units,
            'expiring_soon': expiring_soon,
            'reorder_point': reorder_point,
            'reorder_quantity': reorder_quantity,
            'stage': 'STAGE_1_SIMPLE',  # Identifier for which logic is being used
            'batches': batches
        }

    def get_all_products_status(self) -> List[Dict]:
        """Get stock status for all products in inventory"""

        self.db.cursor.execute('''
            SELECT DISTINCT product_id
            FROM product_tokens
            WHERE status = 'in_stock'
        ''')

        products = [row['product_id'] for row in self.db.cursor.fetchall()]

        status_list = []
        for product_id in products:
            stock = self.get_current_stock(product_id)
            recommendation = self.calculate_reorder_recommendation(product_id)

            status_list.append({
                'product_id': product_id,
                'product_name': stock['product_name'],
                'current_stock': stock['total_units'],
                'expiring_soon': stock['expiring_soon_3days'],
                'should_order': recommendation['should_order'],
                'urgency': recommendation['urgency'],
                'recommended_quantity': recommendation['recommended_quantity']
            })

        status_list.sort(key=lambda x: (
            0 if x['urgency'] == 'CRITICAL' else
            1 if x['urgency'] == 'HIGH' else
            2 if x['urgency'] == 'MEDIUM' else
            3 if x['urgency'] == 'LOW' else 4
        ))

        return status_list

    def get_ordering_summary(self) -> Dict:
        """Get summary of what needs to be ordered today"""

        all_products = self.get_all_products_status()

        needs_ordering = [p for p in all_products if p['should_order']]

        critical = [p for p in needs_ordering if p['urgency'] == 'CRITICAL']
        high = [p for p in needs_ordering if p['urgency'] == 'HIGH']
        medium = [p for p in needs_ordering if p['urgency'] == 'MEDIUM']
        low = [p for p in needs_ordering if p['urgency'] == 'LOW']

        return {
            'total_products': len(all_products),
            'needs_ordering': len(needs_ordering),
            'critical': len(critical),
            'high': len(high),
            'medium': len(medium),
            'low': len(low),
            'critical_products': critical,
            'high_priority_products': high,
            'medium_priority_products': medium,
            'low_priority_products': low
        }

    def close(self):
        """Close database connection"""
        self.db.close()


def get_inventory_tools_for_groq():
    """
    Get tool definitions for Groq AI orchestrator

    Returns:
        dict: Tool registry for AI decision-making
    """
    analyzer = InventoryAnalyzer()

    tools = {
        'get_current_stock': {
            'description': 'Get current stock level for a specific product',
            'parameters': {
                'product_id': 'str - Product ID to query'
            },
            'function': lambda product_id: analyzer.get_current_stock(product_id)
        },

        'get_expiring_products': {
            'description': 'Get all products with units expiring soon',
            'parameters': {
                'days_threshold': 'int - Number of days to look ahead (default: 3)'
            },
            'function': lambda days_threshold=3: analyzer.get_expiring_products(days_threshold)
        },

        'get_stock_by_expiry': {
            'description': 'Get stock breakdown by expiration date for a product',
            'parameters': {
                'product_id': 'str - Product ID to analyze'
            },
            'function': lambda product_id: analyzer.get_stock_by_expiry_date(product_id)
        },

        'calculate_reorder': {
            'description': 'Calculate if a product needs reordering and recommended quantity',
            'parameters': {
                'product_id': 'str - Product ID to analyze',
                'target_days_coverage': 'int - Desired days of inventory coverage (default: 7)'
            },
            'function': lambda product_id, target_days_coverage=7:
            analyzer.calculate_reorder_recommendation(product_id, target_days_coverage)
        },

        'get_all_products_status': {
            'description': 'Get stock status for all products in inventory',
            'parameters': {},
            'function': lambda: analyzer.get_all_products_status()
        },

        'get_ordering_summary': {
            'description': 'Get summary of what needs to be ordered today',
            'parameters': {},
            'function': lambda: analyzer.get_ordering_summary()
        }
    }

    return tools


if __name__ == '__main__':
    analyzer = InventoryAnalyzer()

    print("\n" + "=" * 70)
    print("INVENTORY ANALYSIS - AUTONOMOUS ORDERING SYSTEM")
    print("=" * 70)

    summary = analyzer.get_ordering_summary()

    print(f"\n📊 ORDERING SUMMARY:")
    print(f"   Total Products: {summary['total_products']}")
    print(f"   Needs Ordering: {summary['needs_ordering']}")
    print(f"   Critical: {summary['critical']}")
    print(f"   High Priority: {summary['high']}")
    print(f"   Medium Priority: {summary['medium']}")
    print(f"   Low Priority: {summary['low']}")

    if summary['critical'] > 0:
        print(f"\n🚨 CRITICAL - OUT OF STOCK:")
        for p in summary['critical_products']:
            print(f"   • {p['product_name']}: {p['recommended_quantity']} units needed")

    if summary['high'] > 0:
        print(f"\n⚠️  HIGH PRIORITY - EXPIRING SOON:")
        for p in summary['high_priority_products'][:5]:
            print(f"   • {p['product_name']}: {p['current_stock']} units, {p['expiring_soon']} expiring")

    analyzer.close()
