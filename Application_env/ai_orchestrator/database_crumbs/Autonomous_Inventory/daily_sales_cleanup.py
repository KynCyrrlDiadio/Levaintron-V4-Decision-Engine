#!/usr/bin/env python3
"""
Daily Sales Cleanup Script
Marks expired unsold tokens as 'sold' - these are your SALES!

FIFO Logic:
- Tokens that survive 1.7 weeks (12 days) without being in returns = SOLD to customers
- Returns invoice removes oldest tokens first (FIFO)
- Whatever remains after expiration = customer purchases

Run this daily (or backfill for historical dates)
"""

from config import get_database
from datetime import datetime, timedelta
import sys


def run_daily_cleanup(store_id='70012004', as_of_date=None, show_details=True):
    """
    Run daily sales cleanup
    
    Args:
        store_id: Store to process
        as_of_date: Process as of specific date (defaults to today)
        show_details: Show detailed results
    """
    
    if as_of_date is None:
        as_of_date = datetime.now().strftime('%Y-%m-%d')
    
    print("=" * 70)
    print("📊 DAILY SALES CLEANUP - FIFO SALES TRACKING")
    print("=" * 70)
    print(f"Processing date: {as_of_date}")
    print(f"Store: MARKET DEMO ({store_id})")
    print()
    print("Logic: Tokens that expired without being returned = SOLD to customers")
    print("=" * 70)
    
    db = get_database()
    
    # Find tokens ready for cleanup
    db.cursor.execute('''
                      SELECT product_id, COUNT(*) as count
                      FROM product_tokens
                      WHERE store_id = %s
                        AND status = 'in_stock'
                        AND expiration_date <= %s:: date + INTERVAL '3 days'
                      GROUP BY product_id
                      ORDER BY product_id
                      ''', (store_id, as_of_date))
    
    products_to_process = db.cursor.fetchall()
    
    if not products_to_process:
        print("\n✅ No tokens to process (all tokens either active or already marked)")
        print("=" * 70)
        db.close()
        return
    
    if show_details:
        print("\nTokens to mark as SOLD:")
        for prod in products_to_process:
            # Get product name
            db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s',
                            (prod['product_id'],))
            prod_row = db.cursor.fetchone()
            prod_name = prod_row['product_name'] if prod_row else prod['product_id']
            print(f"  - {prod_name}: {prod['count']} units")
    
    print()
    confirm = input("Mark these as SOLD (sales)? (y/n): ").strip().lower()
    
    if confirm != 'y':
        print("❌ Cleanup cancelled")
        db.close()
        return
    
    # Process cleanup
    print("\n" + "=" * 70)
    print("PROCESSING SALES...")
    print("=" * 70)
    
    results = db.process_daily_cleanup(store_id=store_id, as_of_date=as_of_date)
    
    print(f"\n✅ CLEANUP COMPLETE!")
    print(f"   Total units sold: {results.get('tokens_marked_sold', 0)}")
    print(f"   Products affected: {len(results.get('products_affected', set()))}")
    print(f"   Date processed: {results.get('date', as_of_date)}")
    
    # Show sales summary by product
    if results['total_sold'] > 0:
        print("\n" + "=" * 70)
        print("SALES SUMMARY")
        print("=" * 70)
        
        db.cursor.execute('''
            SELECT p.product_name, COUNT(*) as units
            FROM product_tokens pt
            JOIN products p ON pt.product_id = p.product_id
            WHERE pt.store_id = %s
              AND pt.status = 'sold'
              AND pt.status_date = %s
            GROUP BY p.product_name
            ORDER BY units DESC
        ''', (store_id, as_of_date))
        
        for row in db.cursor.fetchall():
            print(f"  {row['product_name']}: {row['units']} units")
    
    print("=" * 70)
    
    db.close()


def backfill_cleanup(store_id='70012004', start_date='2025-10-30', end_date=None):
    """
    Backfill sales cleanup for historical dates
    
    Args:
        store_id: Store to process
        start_date: Start date for backfill
        end_date: End date (defaults to yesterday)
    """
    if end_date is None:
        end_date = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    
    print("=" * 70)
    print("📅 BACKFILL SALES CLEANUP")
    print("=" * 70)
    print(f"Date range: {start_date} to {end_date}")
    print(f"Store: MARKET DEMO ({store_id})")
    print("=" * 70)
    
    start_dt = datetime.strptime(start_date, '%Y-%m-%d')
    end_dt = datetime.strptime(end_date, '%Y-%m-%d')
    
    current_dt = start_dt
    total_sales = 0
    
    while current_dt <= end_dt:
        date_str = current_dt.strftime('%Y-%m-%d')
        print(f"\nProcessing: {date_str}")
        
        db = get_database()
        results = db.process_daily_cleanup(store_id=store_id, as_of_date=date_str)
        db.close()
        
        if results['total_sold'] > 0:
            print(f"  ✅ Marked {results['total_sold']} units as sold")
            total_sales += results['total_sold']
        else:
            print(f"  ⚪ No tokens to process")
        
        current_dt += timedelta(days=1)
    
    print("\n" + "=" * 70)
    print("✅ BACKFILL COMPLETE!")
    print(f"   Total sales marked: {total_sales} units")
    print("=" * 70)


def main():
    """Main entry point"""
    print("\n" + "=" * 70)
    print("DAILY SALES CLEANUP WIZARD")
    print("=" * 70)
    print("\n1. Run cleanup for today")
    print("2. Run cleanup for specific date")
    print("3. Backfill historical dates")
    print("4. Exit")
    
    choice = input("\nSelect option (1-4): ").strip()
    
    if choice == '1':
        run_daily_cleanup()
    
    elif choice == '2':
        date_str = input("Enter date (YYYY-MM-DD): ").strip()
        run_daily_cleanup(as_of_date=date_str)
    
    elif choice == '3':
        start = input("Start date (YYYY-MM-DD) [default: 2025-10-30]: ").strip()
        if not start:
            start = '2025-10-30'
        
        end = input("End date (YYYY-MM-DD) [default: yesterday]: ").strip()
        if not end:
            end = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        
        backfill_cleanup(start_date=start, end_date=end)
    
    else:
        print("Exiting...")


if __name__ == "__main__":
    main()
