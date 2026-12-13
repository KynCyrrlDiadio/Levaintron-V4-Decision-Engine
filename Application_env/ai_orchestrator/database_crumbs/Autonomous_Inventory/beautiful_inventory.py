#!/usr/bin/env python3
"""
Beautiful Inventory Viewer
Displays inventory data in formatted tables with colors
"""

from config import get_database, STORE_ID, CURRENT_BASELINE_DATE
from datetime import datetime, timedelta


# Color codes for terminal
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    END = '\033[0m'


def print_header(title):
    """Print a formatted header"""
    width = 80
    print("\n" + "=" * width)
    print(f"{Colors.BOLD}{Colors.CYAN}{title.center(width)}{Colors.END}")
    print("=" * width + "\n")


def print_table(headers, rows, col_widths=None):
    """Print a formatted table"""

    if not rows:
        print(f"{Colors.YELLOW}No data to display{Colors.END}\n")
        return

    # Auto-calculate column widths if not provided
    if col_widths is None:
        col_widths = [len(str(h)) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                col_widths[i] = max(col_widths[i], len(str(cell)))

    # Print header
    header_line = "  ".join(
        f"{Colors.BOLD}{Colors.BLUE}{str(h).ljust(w)}{Colors.END}"
        for h, w in zip(headers, col_widths)
    )
    print(header_line)
    print("  ".join("-" * w for w in col_widths))

    # Print rows
    for row in rows:
        # Color code based on stock level (if first column is numeric)
        try:
            stock = int(row[0]) if row else 0
            if stock == 0:
                color = Colors.RED
            elif stock < 10:
                color = Colors.YELLOW
            else:
                color = Colors.GREEN
        except (ValueError, IndexError):
            color = ""

        row_line = "  ".join(
            f"{color}{str(cell).ljust(w)}{Colors.END}"
            for cell, w in zip(row, col_widths)
        )
        print(row_line)

    print()


def view_stock_levels(sort_by='asc'):
    """View all products by stock level"""

    db = get_database()
    cursor = db.cursor

    order = 'ASC' if sort_by == 'asc' else 'DESC'

    cursor.execute(f'''
        SELECT 
            COUNT(*) as stock,
            p.product_name,
            p.tray_factor,
            p.reorder_point,
            MIN(pt.expiration_date) as next_expiry
        FROM product_tokens pt
        JOIN products p ON pt.product_id = p.product_id
        WHERE pt.status = 'in_stock' AND pt.store_id = %s
        GROUP BY p.product_name, p.tray_factor, p.reorder_point
        ORDER BY stock {order}
    ''', (STORE_ID,))

    rows = cursor.fetchall()

    print_header("📊 CURRENT STOCK LEVELS")

    # Summary stats
    total_products = len(rows)
    total_units = sum(row['stock'] for row in rows)
    low_stock = sum(1 for row in rows if row['reorder_point'] and row['stock'] < row['reorder_point'])

    print(f"{Colors.BOLD}Summary:{Colors.END}")
    print(f"  Total Products: {Colors.CYAN}{total_products}{Colors.END}")
    print(f"  Total Units: {Colors.CYAN}{total_units}{Colors.END}")
    print(f"  Low Stock Items: {Colors.YELLOW}{low_stock}{Colors.END}")
    print()

    # Format table
    headers = ["Stock", "Product Name", "Tray", "Reorder", "Next Expiry"]
    table_rows = []

    for row in rows:
        table_rows.append([
            row['stock'],
            row['product_name'][:45],  # Truncate long names
            row['tray_factor'],
            row['reorder_point'],
            row['next_expiry']
        ])

    print_table(headers, table_rows, [8, 47, 6, 8, 12])

    db.close()


def view_expiring_soon(days=3):
    """View products expiring soon"""

    db = get_database()
    cursor = db.cursor

    cutoff_date = datetime.now().strftime('%Y-%m-%d')
    future_date = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                   + timedelta(days=days)).strftime('%Y-%m-%d')

    cursor.execute('''
                   SELECT p.product_name,
                          COUNT(*)                            as quantity,
                          pt.expiration_date,
                          (pt.expiration_date - CURRENT_DATE) as days_left
                   FROM product_tokens pt
                            JOIN products p ON pt.product_id = p.product_id
                   WHERE pt.status = 'in_stock'
                     AND pt.store_id = %s
                     AND pt.expiration_date <= CURRENT_DATE + INTERVAL '%s days'
                   GROUP BY p.product_name, pt.expiration_date
                   ORDER BY pt.expiration_date ASC, quantity DESC
                   ''', (STORE_ID, days))

    rows = cursor.fetchall()

    print_header(f"⏰ PRODUCTS EXPIRING IN NEXT {days} DAYS")

    if not rows:
        print(f"{Colors.GREEN}✅ No products expiring in the next {days} days!{Colors.END}\n")
        db.close()
        return

    total_expiring = sum(row['quantity'] for row in rows)
    print(f"{Colors.YELLOW}Total Units Expiring: {total_expiring}{Colors.END}\n")

    headers = ["Product Name", "Quantity", "Expires On", "Days Left"]
    table_rows = []

    for row in rows:
        days_left = int(row['days_left'])
        if days_left < 0:
            days_str = f"{Colors.RED}EXPIRED{Colors.END}"
        elif days_left == 0:
            days_str = f"{Colors.RED}TODAY{Colors.END}"
        elif days_left == 1:
            days_str = f"{Colors.YELLOW}TOMORROW{Colors.END}"
        else:
            days_str = f"{days_left} days"

        table_rows.append([
            row['product_name'][:40],
            row['quantity'],
            row['expiration_date'],
            days_left
        ])

    print_table(headers, table_rows, [42, 10, 12, 12])

    db.close()


def view_low_stock():
    """View products below reorder point"""

    db = get_database()
    cursor = db.cursor

    cursor.execute('''
        SELECT 
            p.product_name,
            COUNT(*) as current_stock,
            p.reorder_point,
            p.reorder_quantity,
            (p.reorder_point - COUNT(*)) as shortfall
        FROM products p
        LEFT JOIN product_tokens pt ON p.product_id = pt.product_id 
            AND pt.status = 'in_stock' 
            AND pt.store_id = %s
        GROUP BY p.product_id, p.product_name, p.reorder_point, p.reorder_quantity
        HAVING COUNT(*) <= p.reorder_point
        ORDER BY shortfall DESC
    ''', (STORE_ID,))

    rows = cursor.fetchall()

    print_header("⚠️  LOW STOCK ALERT - NEEDS REORDER")

    if not rows:
        print(f"{Colors.GREEN}✅ All products above reorder point!{Colors.END}\n")
        db.close()
        return

    print(f"{Colors.RED}Products needing reorder: {len(rows)}{Colors.END}\n")

    headers = ["Product Name", "Current", "Reorder At", "Order Qty", "Shortfall"]
    table_rows = []

    for row in rows:
        table_rows.append([
            row['product_name'][:40],
            row['current_stock'],
            row['reorder_point'],
            row['reorder_quantity'],
            row['shortfall']
        ])

    print_table(headers, table_rows, [42, 10, 12, 10, 10])

    db.close()


def view_inventory_summary():
    """View overall inventory summary"""

    db = get_database()
    cursor = db.cursor

    print_header("📦 INVENTORY SUMMARY")

    # Total products and units
    cursor.execute('''
        SELECT COUNT(DISTINCT product_id) as total_products
        FROM products
    ''')
    total_products = cursor.fetchone()['total_products']

    cursor.execute('''
        SELECT COUNT(*) as total_units
        FROM product_tokens
        WHERE status = 'in_stock' AND store_id = %s
    ''', (STORE_ID,))
    total_units = cursor.fetchone()['total_units']

    # By status
    cursor.execute('''
        SELECT status, COUNT(*) as count
        FROM product_tokens
        WHERE store_id = %s
        GROUP BY status
        ORDER BY count DESC
    ''', (STORE_ID,))
    status_counts = cursor.fetchall()

    # Expiring soon
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM product_tokens
        WHERE status = 'in_stock' 
          AND store_id = %s
          AND expiration_date <= CURRENT_DATE + INTERVAL '3 days'
    ''', (STORE_ID,))
    expiring_soon = cursor.fetchone()['count']

    # Low stock count
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM (
            SELECT p.product_id, COUNT(*) as stock
            FROM products p
            LEFT JOIN product_tokens pt ON p.product_id = pt.product_id 
                AND pt.status = 'in_stock' 
                AND pt.store_id = %s
            GROUP BY p.product_id
            HAVING COUNT(*) <= p.reorder_point
        )
    ''', (STORE_ID,))
    low_stock = cursor.fetchone()['count']

    # Display summary
    print(f"{Colors.BOLD}Overall:{Colors.END}")
    print(f"  Total Products: {Colors.CYAN}{total_products}{Colors.END}")
    print(f"  Total Units in Stock: {Colors.GREEN}{total_units}{Colors.END}")
    print(f"  Baseline Date: {Colors.CYAN}{CURRENT_BASELINE_DATE}{Colors.END}")
    print()

    print(f"{Colors.BOLD}Token Status:{Colors.END}")
    for row in status_counts:
        status_color = Colors.GREEN if row['status'] == 'in_stock' else Colors.YELLOW
        print(f"  {status_color}{row['status'].capitalize()}: {row['count']}{Colors.END}")
    print()

    print(f"{Colors.BOLD}Alerts:{Colors.END}")
    expiring_color = Colors.RED if expiring_soon > 0 else Colors.GREEN
    print(f"  {expiring_color}Expiring in 3 days: {expiring_soon}{Colors.END}")

    low_stock_color = Colors.RED if low_stock > 0 else Colors.GREEN
    print(f"  {low_stock_color}Below reorder point: {low_stock}{Colors.END}")
    print()

    db.close()


def main():
    """Main menu"""

    while True:
        print("\n" + "=" * 80)
        print(f"{Colors.BOLD}{Colors.CYAN}📊 INVENTORY VIEWER - BEAUTIFUL DISPLAY{Colors.END}")
        print("=" * 80)
        print("\nChoose a view:")
        print(f"  {Colors.BOLD}1.{Colors.END} Summary (overview)")
        print(f"  {Colors.BOLD}2.{Colors.END} Stock Levels (lowest to highest)")
        print(f"  {Colors.BOLD}3.{Colors.END} Stock Levels (highest to lowest)")
        print(f"  {Colors.BOLD}4.{Colors.END} Low Stock Alert (needs reorder)")
        print(f"  {Colors.BOLD}5.{Colors.END} Expiring Soon (next 3 days)")
        print(f"  {Colors.BOLD}6.{Colors.END} Expiring Soon (next 7 days)")
        print(f"  {Colors.BOLD}q.{Colors.END} Quit")
        print()

        choice = input(f"{Colors.BOLD}Select option:{Colors.END} ").strip().lower()

        if choice == '1':
            view_inventory_summary()
        elif choice == '2':
            view_stock_levels('asc')
        elif choice == '3':
            view_stock_levels('desc')
        elif choice == '4':
            view_low_stock()
        elif choice == '5':
            view_expiring_soon(3)
        elif choice == '6':
            view_expiring_soon(7)
        elif choice == 'q':
            print(f"\n{Colors.GREEN}✅ Goodbye!{Colors.END}\n")
            break
        else:
            print(f"{Colors.RED}Invalid choice. Try again.{Colors.END}")


if __name__ == "__main__":
    main()
