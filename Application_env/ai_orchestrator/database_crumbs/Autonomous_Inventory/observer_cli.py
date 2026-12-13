#!/usr/bin/env python3
"""
Observer CLI - Command-line tools for product observation
Record deliveries, returns, and generate reports for product 500103
"""

import sys
import argparse
import json
from datetime import datetime
from observer_database import ObserverDatabase


def record_delivery_cmd(args):
    """CLI: Record a delivery"""
    db = ObserverDatabase()
    try:
        result = db.record_delivery(
            product_id=args.product_id,
            delivery_date=args.delivery_date,
            quantity=args.quantity,
            delivery_day=args.day
        )
        print(json.dumps(result, indent=2))
    finally:
        db.close()


def record_returns_cmd(args):
    """CLI: Record returns"""
    db = ObserverDatabase()
    try:
        result = db.record_returns(
            product_id=args.product_id,
            return_date=args.return_date,
            quantity_returned=args.quantity
        )
        print(json.dumps(result, indent=2))
    finally:
        db.close()


def get_batches_cmd(args):
    """CLI: View active batches"""
    db = ObserverDatabase()
    try:
        result = db.get_active_batches(product_id=args.product_id)
        print(json.dumps(result, indent=2, default=str))
    finally:
        db.close()


def generate_report_cmd(args):
    """CLI: Generate observer report"""
    db = ObserverDatabase()
    try:
        result = db.generate_observer_report(product_id=args.product_id)
        print(json.dumps(result, indent=2, default=str))
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description='AI Product Observer - Token Tracking CLI'
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Command: record delivery
    delivery_parser = subparsers.add_parser('delivery', help='Record a delivery')
    delivery_parser.add_argument('--product-id', required=True, help='Product ID (e.g., 500103)')
    delivery_parser.add_argument('--delivery-date', required=True, help='Delivery date (YYYY-MM-DD)')
    delivery_parser.add_argument('--quantity', type=int, required=True, help='Units delivered')
    delivery_parser.add_argument('--day', help='Day of week (Mon, Tue, Thu, Fri)')
    delivery_parser.set_defaults(func=record_delivery_cmd)
    
    # Command: record returns
    returns_parser = subparsers.add_parser('returns', help='Record returns')
    returns_parser.add_argument('--product-id', required=True, help='Product ID')
    returns_parser.add_argument('--return-date', required=True, help='Return date (YYYY-MM-DD)')
    returns_parser.add_argument('--quantity', type=int, required=True, help='Units returned')
    returns_parser.set_defaults(func=record_returns_cmd)
    
    # Command: view batches
    batches_parser = subparsers.add_parser('batches', help='View active batches')
    batches_parser.add_argument('--product-id', required=True, help='Product ID')
    batches_parser.set_defaults(func=get_batches_cmd)
    
    # Command: generate report
    report_parser = subparsers.add_parser('report', help='Generate observer report')
    report_parser.add_argument('--product-id', required=True, help='Product ID')
    report_parser.set_defaults(func=generate_report_cmd)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    args.func(args)


if __name__ == '__main__':
    main()
