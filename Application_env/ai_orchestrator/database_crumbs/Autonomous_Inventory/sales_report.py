#!/usr/bin/env python3
"""
Sales Data Collection Report (STAGE 2)
View collected sales data from FIFO token tracking system
"""

from config import get_database, STORE_ID
from timezone_utils import format_timestamp
from datetime import datetime, timedelta
import sys


def print_header(title):
    """Print formatted section header"""
    print("\n" + "=" * 70)
    print(title.center(70))
    print("=" * 70)


def show_sales_summary(db, store_id, days_back=7):
    """Display overall sales summary"""

    summary = db.get_all_sales_summary(store_id, days_back)

    print_header(f"SALES SUMMARY - {summary['period'].upper()}")
    print(f"\nPeriod: {summary['start_date']} to {summary['end_date']}")
    print(f"Store ID: {summary['store_id']}")
    print("\n" + "-" * 70)
    print(f"{'Metric':<40} {'Value':>30}")
    print("-" * 70)
    print(f"{'Total Units Sold':<40} {summary['total_units_sold']:>30,}")
    print(f"{'Products with Sales':<40} {summary['products_sold']:>30}")
    print(f"{'Days with Sales Activity':<40} {summary['days_with_sales']:>30}")
    print(f"{'Average Daily Sales (all products)':<40} {summary['avg_daily_sales']:>30.2f}")
    print("-" * 70)


def show_sales_by_product(db, store_id, days_back=7, limit=20):
    """Display sales breakdown by product"""

    end_date = datetime.now().strftime('%Y-%m-%d')
    start_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')

    products = db.get_sales_by_product(store_id, start_date, end_date)

    if not products:
        print_header("NO SALES DATA AVAILABLE")
        print("\n⚠️  No sales recorded in the selected period.")
        print("   Sales are tracked when tokens are marked as 'sold'.")
        print("   This happens when:")
        print("   1. Products survive 12 days without returns (daily_sales_cleanup.py)")
        print("   2. Predicted sales are applied (apply_predicted_sales)")
        return

    print_header(f"SALES BY PRODUCT - LAST {days_back} DAYS")
    print(f"\nPeriod: {start_date} to {end_date}")
    print(f"Showing top {min(limit, len(products))} of {len(products)} products")
    print("\n" + "-" * 110)
    print(
        f"{'Product ID':<12} {'Product Name':<35} {'Units Sold':>12} {'Days Active':>12} {'First Sale':<15} {'Last Sale':<15}")
    print("-" * 110)

    for i, product in enumerate(products[:limit], 1):
        print(f"{product['product_id']:<12} {product['product_name'][:35]:<35} "
              f"{product['units_sold']:>12,} {product['days_with_sales']:>12} "
              f"{product['first_sale'] or 'N/A':<15} {product['last_sale'] or 'N/A':<15}")

    print("-" * 110)
    print(f"\nTotal Units Sold (top {min(limit, len(products))}): {sum(p['units_sold'] for p in products[:limit]):,}")


def show_product_detail(db, product_id, store_id, days_back=14):
    """Show detailed sales for a specific product"""

    end_date = datetime.now().strftime('%Y-%m-%d')
    start_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y-%m-%d')

    # Get sales data
    report = db.get_sales_report(product_id, store_id, start_date, end_date)

    # Get average
    avg_daily = db.get_avg_daily_sales(product_id, store_id, days_back)

    # Get product name
    db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
    row = db.cursor.fetchone()
    product_name = row['product_name'] if row else 'Unknown'

    print_header(f"PRODUCT DETAIL: {product_name}")
    print(f"\nProduct ID: {product_id}")
    print(f"Period: {start_date} to {end_date} ({days_back} days)")
    print("\n" + "-" * 70)
    print(f"{'Metric':<40} {'Value':>30}")
    print("-" * 70)
    print(f"{'Total Units Sold':<40} {report['units_sold']:>30,}")
    print(f"{'Average Daily Sales':<40} {avg_daily:>30.2f}")
    print(f"{'First Sale Date':<40} {report['first_sale'] or 'N/A':>30}")
    print(f"{'Last Sale Date':<40} {report['last_sale'] or 'N/A':>30}")
    print("-" * 70)

    # Get daily breakdown
    db.cursor.execute('''
        SELECT 
            DATE(consumed_date) as sale_date,
            COUNT(*) as units_sold
        FROM product_tokens
        WHERE product_id = %s
          AND store_id = %s
          AND status = 'sold'
          AND consumed_date BETWEEN ? AND ?
        GROUP BY DATE(consumed_date)
        ORDER BY sale_date DESC
    ''', (product_id, store_id, start_date, end_date))

    daily_sales = db.cursor.fetchall()

    if daily_sales:
        print("\n" + "-" * 70)
        print("DAILY BREAKDOWN:")
        print("-" * 70)
        print(f"{'Date':<20} {'Units Sold':>20}")
        print("-" * 70)
        for row in daily_sales:
            print(f"{row['sale_date']:<20} {row['units_sold']:>20,}")
        print("-" * 70)


def main():
    """Main entry point"""

    print("\n" + "=" * 70)
    print("STAGE 2: SALES DATA COLLECTION REPORT")
    print("=" * 70)
    print("\nThis report shows sales data collected from your FIFO token system.")
    print("Sales are tracked when tokens are marked as 'sold'.")
    print("=" * 70)

    db = get_database()
    store_id = STORE_ID

    # Check if we have any sales data
    db.cursor.execute('''
        SELECT COUNT(*) as count FROM product_tokens WHERE status = 'sold'
    ''')
    sales_count = db.cursor.fetchone()['count']

    if sales_count == 0:
        print("\n⚠️  NO SALES DATA YET")
        print("\nYour system is ready to collect sales data!")
        print("\nHow sales tracking works:")
        print("  1. Products are tokenized when delivered")
        print("  2. Tokens expire after 12 days")
        print("  3. Products that survive 12 days (not returned) = SOLD to customers")
        print("  4. Run daily_sales_cleanup.py to mark expired tokens as 'sold'")
        print("\nOnce you have sales data, this report will show:")
        print("  - Total units sold per product")
        print("  - Average daily sales")
        print("  - Sales trends over time")
        print("\nNext steps:")
        print("  1. Let your inventory run for 12+ days")
        print("  2. Run daily_sales_cleanup.py daily")
        print("  3. Return here to see sales patterns")
        print("\n✅ Stage 2 sales tracking is READY!")
        db.close()
        return

    # Show menu
    while True:
        print("\n" + "=" * 70)
        print("SALES REPORT OPTIONS:")
        print("=" * 70)
        print("  1. Sales summary (last 7 days)")
        print("  2. Sales summary (last 14 days)")
        print("  3. Sales summary (last 30 days)")
        print("  4. Sales by product (top 20)")
        print("  5. Detailed product sales (enter product ID)")
        print("  6. Export sales data to CSV")
        print("  q. Quit")
        print("=" * 70)

        choice = input("\nEnter your choice: ").strip().lower()

        if choice == 'q':
            print("\n✅ Goodbye!")
            break

        elif choice == '1':
            show_sales_summary(db, store_id, days_back=7)
            show_sales_by_product(db, store_id, days_back=7, limit=10)

        elif choice == '2':
            show_sales_summary(db, store_id, days_back=14)
            show_sales_by_product(db, store_id, days_back=14, limit=10)

        elif choice == '3':
            show_sales_summary(db, store_id, days_back=30)
            show_sales_by_product(db, store_id, days_back=30, limit=10)

        elif choice == '4':
            days_input = input("How many days back? (default: 7): ").strip()
            days = int(days_input) if days_input.isdigit() else 7
            show_sales_by_product(db, store_id, days_back=days, limit=20)

        elif choice == '5':
            product_id = input("Enter product ID: ").strip()
            days_input = input("How many days back? (default: 14): ").strip()
            days = int(days_input) if days_input.isdigit() else 14
            show_product_detail(db, product_id, store_id, days_back=days)

        elif choice == '6':
            days_input = input("How many days back? (default: 30): ").strip()
            days = int(days_input) if days_input.isdigit() else 30

            end_date = datetime.now().strftime('%Y-%m-%d')
            start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')

            products = db.get_sales_by_product(store_id, start_date, end_date)

            from timezone_utils import now_mst
            timestamp = now_mst().strftime('%Y%m%d_%H%M%S')
            filename = f'sales_report_{timestamp}_MST.csv'

            with open(filename, 'w') as f:
                f.write("Product ID,Product Name,Units Sold,Days with Sales,First Sale,Last Sale\n")
                for p in products:
                    f.write(f"{p['product_id']},{p['product_name']},{p['units_sold']},"
                            f"{p['days_with_sales']},{p['first_sale'] or 'N/A'},{p['last_sale'] or 'N/A'}\n")

            print(f"\n✅ Exported to: {filename}")
            print(f"   Products: {len(products)}")
            print(f"   Period: {start_date} to {end_date}")

        else:
            print("\n❌ Invalid choice")

    db.close()


if __name__ == '__main__':
    main()
