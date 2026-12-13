#!/usr/bin/env python3
"""
Return Tracker CLI - Record and analyze returns
"""

import sys
import argparse
import json
from return_tracker import ReturnTracker
from return_chart_generator import ReturnChartGenerator


def record_return_cmd(args):
    """CLI: Record a return event"""
    tracker = ReturnTracker()
    try:
        result = tracker.record_return_event(
            product_id=args.product_id,
            batch_id=args.batch_id,
            return_date=args.return_date,
            quantity=args.quantity,
            reason_code=args.reason,
            reason_detail=args.detail
        )
        print(json.dumps(result, indent=2))
    finally:
        tracker.close()


def analyze_patterns_cmd(args):
    """CLI: Analyze return patterns for a date"""
    tracker = ReturnTracker()
    try:
        result = tracker.analyze_return_patterns(
            product_id=args.product_id,
            analysis_date=args.date
        )
        print(json.dumps(result, indent=2, default=str))
    finally:
        tracker.close()


def generate_report_cmd(args):
    """CLI: Generate return report"""
    tracker = ReturnTracker()
    try:
        result = tracker.generate_return_report(
            product_id=args.product_id,
            days_back=args.days
        )
        print(json.dumps(result, indent=2, default=str))
    finally:
        tracker.close()


def plot_volume_cmd(args):
    """CLI: Plot returns volume over time"""
    generator = ReturnChartGenerator()
    try:
        filename = generator.plot_returns_over_time(
            product_id=args.product_id,
            days_back=args.days
        )
        print(json.dumps({
            'success': True,
            'chart': 'returns_volume',
            'file': filename,
            'message': f'Volume chart saved to {filename}'
        }, indent=2))
    finally:
        generator.close()


def plot_reason_cmd(args):
    """CLI: Plot returns by reason"""
    generator = ReturnChartGenerator()
    try:
        filename = generator.plot_returns_by_reason(
            product_id=args.product_id,
            days_back=args.days
        )
        print(json.dumps({
            'success': True,
            'chart': 'returns_by_reason',
            'file': filename,
            'message': f'Reason breakdown chart saved to {filename}'
        }, indent=2))
    finally:
        generator.close()


def plot_weekday_cmd(args):
    """CLI: Plot returns by day of week"""
    generator = ReturnChartGenerator()
    try:
        filename = generator.plot_day_of_week_pattern(
            product_id=args.product_id,
            days_back=args.days
        )
        print(json.dumps({
            'success': True,
            'chart': 'day_of_week_pattern',
            'file': filename,
            'message': f'Day-of-week chart saved to {filename}'
        }, indent=2))
    finally:
        generator.close()


def plot_batch_age_cmd(args):
    """CLI: Plot batch age vs returns"""
    generator = ReturnChartGenerator()
    try:
        filename = generator.plot_batch_age_vs_returns(
            product_id=args.product_id,
            days_back=args.days
        )
        print(json.dumps({
            'success': True,
            'chart': 'batch_age_correlation',
            'file': filename,
            'message': f'Batch age chart saved to {filename}'
        }, indent=2))
    finally:
        generator.close()


def main():
    parser = argparse.ArgumentParser(
        description='Return Tracker - Deep return analysis'
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Command: record return
    record_parser = subparsers.add_parser('record', help='Record a return event')
    record_parser.add_argument('--product-id', required=True, help='Product ID')
    record_parser.add_argument('--batch-id', required=True, help='Batch ID')
    record_parser.add_argument('--return-date', required=True, help='Return date (YYYY-MM-DD)')
    record_parser.add_argument('--quantity', type=int, required=True, help='Units returned')
    record_parser.add_argument('--reason', required=True, 
                              choices=['expired', 'damaged', 'customer_return', 'overstock', 'quality_issue', 'other'],
                              help='Return reason')
    record_parser.add_argument('--detail', help='Additional details')
    record_parser.set_defaults(func=record_return_cmd)
    
    # Command: analyze patterns
    patterns_parser = subparsers.add_parser('patterns', help='Analyze return patterns')
    patterns_parser.add_argument('--product-id', required=True, help='Product ID')
    patterns_parser.add_argument('--date', help='Analysis date (YYYY-MM-DD), defaults to today')
    patterns_parser.set_defaults(func=analyze_patterns_cmd)
    
    # Command: generate report
    report_parser = subparsers.add_parser('report', help='Generate return report')
    report_parser.add_argument('--product-id', required=True, help='Product ID')
    report_parser.add_argument('--days', type=int, default=30, help='Days to analyze (default 30)')
    report_parser.set_defaults(func=generate_report_cmd)
    
    # Command: plot volume
    volume_parser = subparsers.add_parser('plot-volume', help='Plot returns volume over time')
    volume_parser.add_argument('--product-id', required=True, help='Product ID')
    volume_parser.add_argument('--days', type=int, default=30, help='Days to chart (default 30)')
    volume_parser.set_defaults(func=plot_volume_cmd)
    
    # Command: plot by reason
    reason_parser = subparsers.add_parser('plot-reason', help='Plot returns by reason')
    reason_parser.add_argument('--product-id', required=True, help='Product ID')
    reason_parser.add_argument('--days', type=int, default=30, help='Days to chart (default 30)')
    reason_parser.set_defaults(func=plot_reason_cmd)
    
    # Command: plot weekday pattern
    weekday_parser = subparsers.add_parser('plot-weekday', help='Plot returns by day of week')
    weekday_parser.add_argument('--product-id', required=True, help='Product ID')
    weekday_parser.add_argument('--days', type=int, default=30, help='Days to analyze (default 30)')
    weekday_parser.set_defaults(func=plot_weekday_cmd)
    
    # Command: plot batch age correlation
    batch_parser = subparsers.add_parser('plot-batch-age', help='Plot batch age vs returns')
    batch_parser.add_argument('--product-id', required=True, help='Product ID')
    batch_parser.add_argument('--days', type=int, default=30, help='Days to analyze (default 30)')
    batch_parser.set_defaults(func=plot_batch_age_cmd)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    args.func(args)


if __name__ == '__main__':
    main()
