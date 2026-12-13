#!/usr/bin/env python3
"""
Observer Interactive Terminal - Easy input interface
Prompt-based system for tracking deliveries and returns
"""

import json
from datetime import datetime, timedelta, date
from observer_database import ObserverDatabase
from return_tracker import ReturnTracker

try:
    from return_chart_generator import ReturnChartGenerator

    CHARTS_AVAILABLE = True
except ImportError:
    CHARTS_AVAILABLE = False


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


class ObserverInteractive:
    """Interactive terminal interface for observer system"""

    def __init__(self):
        self.db = ObserverDatabase()
        self.tracker = ReturnTracker()
        self.product_id = '500103'  # Default product

    def clear_screen(self):
        """Clear terminal screen"""
        import os
        os.system('clear' if os.name == 'posix' else 'cls')

    def print_header(self, title):
        """Print formatted header"""
        print("\n" + "=" * 70)
        print(f"  {title}")
        print("=" * 70 + "\n")

    def print_menu(self):
        """Display main menu"""
        self.clear_screen()
        self.print_header("🍞 ORDER HUB - PRODUCT OBSERVER")
        print("Current Product: 500103 (Bread)\n")
        print("MAIN MENU:")
        print("  1️⃣  Record Delivery")
        print("  2️⃣  Record Returns")
        print("  3️⃣  View Active Batches")
        print("  4️⃣  Record Return Event (with reason)")
        print("  5️⃣  Update Batch Return Date")
        print("  6️⃣  View Batch Tokens (Color-Coded)")
        print("  7️⃣  Generate Observer Report")
        print("  8️⃣  Generate Return Report")
        if CHARTS_AVAILABLE:
            print("  9️⃣  Generate Return Charts")
            print("  🔟  Reset Database (Wipe Clean)")
            print("  1️⃣1️⃣  Exit")
        else:
            print("  9️⃣  Reset Database (Wipe Clean)")
            print("  🔟  Exit")
        print()

    def input_product_id(self):
        """Get product ID from user"""
        product_id = input("Enter Product ID (default 500103): ").strip()
        return product_id if product_id else '500103'

    def input_date(self, prompt="Enter date (YYYY-MM-DD)"):
        """Get and validate date from user"""
        while True:
            date_str = input(f"{prompt}: ").strip()
            try:
                datetime.strptime(date_str, '%Y-%m-%d')
                return date_str
            except ValueError:
                print("❌ Invalid date format. Please use YYYY-MM-DD")

    def input_day(self):
        """Get day of week from user"""
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
        print("\nDay of Week:")
        for i, day in enumerate(days, 1):
            print(f"  {i}. {day}")
        while True:
            choice = input("Select day (1-5, or press Enter to skip): ").strip()
            if choice == '':
                return None
            if choice.isdigit() and 1 <= int(choice) <= len(days):
                return days[int(choice) - 1]
            print("❌ Invalid choice")

    def input_quantity(self, prompt="Enter quantity"):
        """Get and validate quantity from user"""
        while True:
            qty_str = input(f"{prompt}: ").strip()
            try:
                qty = int(qty_str)
                if qty > 0:
                    return qty
                print("❌ Quantity must be greater than 0")
            except ValueError:
                print("❌ Please enter a valid number")

    def input_reason(self):
        """Get return reason from user"""
        reasons = ['expired', 'damaged', 'customer_return', 'overstock', 'quality_issue', 'other']
        print("\nReturn Reason:")
        for i, reason in enumerate(reasons, 1):
            print(f"  {i}. {reason}")
        while True:
            choice = input("Select reason (1-6): ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(reasons):
                return reasons[int(choice) - 1]
            print("❌ Invalid choice")

    def cmd_record_delivery(self):
        """Interactive: Record delivery"""
        self.print_header("📦 RECORD DELIVERY")

        product_id = self.input_product_id()
        delivery_date = self.input_date("Enter delivery date")
        quantity = self.input_quantity("Enter quantity")
        day = self.input_day()

        # Ask for actual return date
        print("\n🔄 ACTUAL RETURN DATE")
        print("(This varies by factory - input the actual date you'll receive returns)")
        actual_returns_date = self.input_date("Enter actual return date")

        result = self.db.record_delivery(product_id, delivery_date, quantity, day, actual_returns_date)

        if result['success']:
            print(f"\n✅ {result['message']}")
            print(f"   Batch ID: {result['batch_id']}")
            print(f"   Quantity: {result['quantity']}")
            print(f"   Expected Returns: {result['expected_returns_date']}")
            if result['actual_returns_date']:
                print(f"   Actual Returns: {result['actual_returns_date']}")
        else:
            print(f"\n❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_record_returns(self):
        """Interactive: Record returns"""
        self.print_header("💳 RECORD RETURNS")

        product_id = self.input_product_id()
        return_date = self.input_date("Enter return date (Day 10)")
        quantity = self.input_quantity("Enter quantity returned")

        result = self.db.record_returns(product_id, return_date, quantity)

        if result['success']:
            print(f"\n✅ {result['message']}")
            print(f"   Batch: {result['batch_id']}")
            print(f"   Delivered: {result['quantity_delivered']} units")
            print(f"   Returned: {result['quantity_returned']} units")
            print(f"   Inferred Sold: {result['inferred_retail_sales']} units")
            print(f"   Waste: {result['waste_percentage']}%")
        else:
            print(f"\n❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_view_batches(self):
        """Interactive: View active batches"""
        self.print_header("📊 ACTIVE BATCHES")

        product_id = self.input_product_id()
        result = self.db.get_active_batches(product_id)

        if result['success']:
            print(f"Product: {result['product_id']}")
            print(f"Active Batches: {result['active_batches']}\n")

            if result['batches']:
                for batch in result['batches']:
                    print(f"  📦 {batch['batch_id']}")
                    print(f"     Delivered: {batch['quantity_delivered']} units")
                    print(f"     Status: {batch['status']}")
                    print(f"     Days in market: {batch['days_in_market']}")
                    print()
            else:
                print("No active batches")
        else:
            print(f"❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_view_batch_tokens(self):
        """Interactive: View batch tokens with color coding by expiry"""
        self.print_header("🎨 BATCH TOKENS - COLOR-CODED BY EXPIRY")

        print("VIEW OPTIONS:")
        print("  1. Single Batch")
        print("  2. All Batches in Database")
        print()

        view_choice = input("Select view (1-2): ").strip()

        if view_choice == '1':
            self._view_single_batch()
        elif view_choice == '2':
            self._view_all_batches()
        else:
            print("❌ Invalid choice")
            input("\nPress Enter to continue...")

    def _view_single_batch(self):
        """View tokens for a single batch"""
        self.print_header("🎨 SINGLE BATCH TOKENS")

        product_id = self.input_product_id()
        print(f"\nBatch ID format: {product_id}-YYYY-MM-DD")
        batch_id = input("Enter batch ID to view: ").strip()

        try:
            # Get batch info
            self.db.cursor.execute('''
                SELECT batch_id, delivery_date, actual_returns_date, quantity_delivered, status
                FROM observer_token_batches 
                WHERE batch_id = %s
            ''', (batch_id,))

            batch = self.db.cursor.fetchone()

            if not batch:
                print(f"\n❌ Batch {batch_id} not found")
                input("\nPress Enter to continue...")
                return

            # Get all tokens in batch
            self.db.cursor.execute('''
                SELECT token_id, delivery_date, expiration_date, status
                FROM observer_tokens 
                WHERE batch_id = %s
                ORDER BY token_id
            ''', (batch_id,))

            tokens = self.db.cursor.fetchall()

            # Display batch info
            print(f"\n{Colors.BOLD}Batch Information:{Colors.END}")
            print(f"  Batch ID: {batch['batch_id']}")
            print(f"  Delivery: {batch['delivery_date']}")
            print(f"  Returns: {batch['actual_returns_date']}")
            print(f"  Quantity: {batch['quantity_delivered']}")
            print(f"  Status: {batch['status']}")

            # Display tokens with color coding
            print(f"\n{Colors.BOLD}Tokens ({len(tokens)} total):{Colors.END}\n")

            today = datetime.now().date()

            # Color legend
            print(
                f"{Colors.GREEN}🟢 Fresh (>3 days)  {Colors.YELLOW}🟡 Expiring Soon (1-3 days)  {Colors.RED}🔴 Expired/Critical (<1 day){Colors.END}\n")

            # Helper function to get date object
            def get_exp_date(exp_date_value):
                if isinstance(exp_date_value, str):
                    return datetime.strptime(exp_date_value, '%Y-%m-%d').date()
                return exp_date_value

            # Display tokens in rows of 10
            for i, token in enumerate(tokens, 1):
                exp_date = get_exp_date(token['expiration_date'])
                days_left = (exp_date - today).days

                # Determine color
                if days_left < 1:
                    color = Colors.RED
                    status_icon = "🔴"
                elif days_left <= 3:
                    color = Colors.YELLOW
                    status_icon = "🟡"
                else:
                    color = Colors.GREEN
                    status_icon = "🟢"

                # Token display
                token_num = f"{i:03d}"
                token_display = f"{color}{status_icon} Token {token_num} (Exp: {exp_date}, {days_left}d left){Colors.END}"

                print(token_display)

                # Line break every 10 tokens for readability
                if i % 10 == 0 and i < len(tokens):
                    print()

            # Summary
            print(f"\n{Colors.BOLD}Summary:{Colors.END}")
            expired = sum(1 for t in tokens if (get_exp_date(t['expiration_date']) - today).days < 1)
            soon = sum(1 for t in tokens if 1 <= (get_exp_date(t['expiration_date']) - today).days <= 3)
            fresh = len(tokens) - expired - soon

            print(f"  {Colors.GREEN}Fresh: {fresh}{Colors.END}")
            print(f"  {Colors.YELLOW}Expiring Soon: {soon}{Colors.END}")
            print(f"  {Colors.RED}Expired/Critical: {expired}{Colors.END}")

        except Exception as e:
            print(f"\n❌ Error: {str(e)}")

        input("\nPress Enter to continue...")

    def _view_all_batches(self):
        """View all batches with their tokens"""
        self.print_header("🎨 ALL BATCHES - COMPLETE INVENTORY")

        product_id = self.input_product_id()

        try:
            # Get all batches for product
            self.db.cursor.execute('''
                SELECT batch_id, delivery_date, actual_returns_date, quantity_delivered, status
                FROM observer_token_batches 
                WHERE product_id = %s
                ORDER BY delivery_date DESC
            ''', (product_id,))

            batches = self.db.cursor.fetchall()

            if not batches:
                print(f"\n❌ No batches found for product {product_id}")
                input("\nPress Enter to continue...")
                return

            # Helper function to get date object
            def get_exp_date(exp_date_value):
                if isinstance(exp_date_value, str):
                    return datetime.strptime(exp_date_value, '%Y-%m-%d').date()
                return exp_date_value

            today = datetime.now().date()

            # Summary stats across all batches
            total_batches = len(batches)
            total_tokens = 0
            total_fresh = 0
            total_soon = 0
            total_expired = 0

            print(f"\n{Colors.BOLD}Database Summary:{Colors.END}")
            print(f"  Product ID: {product_id}")
            print(f"  Total Batches: {total_batches}\n")

            # Color legend
            print(
                f"{Colors.GREEN}🟢 Fresh (>3 days)  {Colors.YELLOW}🟡 Expiring Soon (1-3 days)  {Colors.RED}🔴 Expired/Critical (<1 day){Colors.END}\n")

            # Display each batch
            for batch in batches:
                print(f"{Colors.BOLD}{'=' * 70}{Colors.END}")
                print(f"{Colors.BOLD}Batch: {batch['batch_id']}{Colors.END}")
                print(
                    f"  Delivery: {batch['delivery_date']} | Returns: {batch['actual_returns_date']} | Status: {batch['status']}")

                # Get tokens for this batch
                self.db.cursor.execute('''
                    SELECT token_id, expiration_date, status
                    FROM observer_tokens 
                    WHERE batch_id = %s
                    ORDER BY token_id
                ''', (batch['batch_id'],))

                tokens = self.db.cursor.fetchall()
                batch_fresh = 0
                batch_soon = 0
                batch_expired = 0

                print(f"  Tokens ({len(tokens)} total):")

                # Display tokens in rows of 10
                for i, token in enumerate(tokens, 1):
                    exp_date = get_exp_date(token['expiration_date'])
                    days_left = (exp_date - today).days

                    # Determine color
                    if days_left < 1:
                        color = Colors.RED
                        status_icon = "🔴"
                        batch_expired += 1
                        total_expired += 1
                    elif days_left <= 3:
                        color = Colors.YELLOW
                        status_icon = "🟡"
                        batch_soon += 1
                        total_soon += 1
                    else:
                        color = Colors.GREEN
                        status_icon = "🟢"
                        batch_fresh += 1
                        total_fresh += 1

                    # Token display (only show every 5th token number to save space)
                    token_num = f"{i:03d}"
                    token_display = f"{color}{status_icon} {token_num}{Colors.END}"
                    print(f"    {token_display}", end="")

                    # Line break every 10 tokens
                    if i % 10 == 0:
                        print()

                if len(tokens) % 10 != 0:
                    print()

                print(
                    f"  Summary: {Colors.GREEN}{batch_fresh}🟢{Colors.END} {Colors.YELLOW}{batch_soon}🟡{Colors.END} {Colors.RED}{batch_expired}🔴{Colors.END}")
                print()

                total_tokens += len(tokens)

            # Grand summary
            print(f"{Colors.BOLD}{'=' * 70}{Colors.END}")
            print(f"{Colors.BOLD}GRAND SUMMARY:{Colors.END}")
            print(f"  Total Batches: {total_batches}")
            print(f"  Total Tokens: {total_tokens}")
            print(f"  {Colors.GREEN}Fresh: {total_fresh}{Colors.END}")
            print(f"  {Colors.YELLOW}Expiring Soon: {total_soon}{Colors.END}")
            print(f"  {Colors.RED}Expired/Critical: {total_expired}{Colors.END}")

        except Exception as e:
            print(f"\n❌ Error: {str(e)}")

        input("\nPress Enter to continue...")

    def cmd_update_return_date(self):
        """Interactive: Update actual return date for a batch"""
        self.print_header("🔄 UPDATE BATCH RETURN DATE")

        product_id = self.input_product_id()
        print(f"\nBatch ID format: {product_id}-YYYY-MM-DD")
        batch_id = input("Enter batch ID to update: ").strip()

        # Get existing batch info first
        self.db.cursor.execute('''
            SELECT batch_id, delivery_date, expected_returns_date, actual_returns_date
            FROM observer_token_batches 
            WHERE batch_id = %s
        ''', (batch_id,))
        batch = self.db.cursor.fetchone()

        if not batch:
            print(f"\n❌ Batch {batch_id} not found")
            input("\nPress Enter to continue...")
            return

        print(f"\nCurrent Batch Info:")
        print(f"  Batch ID: {batch['batch_id']}")
        print(f"  Delivery Date: {batch['delivery_date']}")
        print(f"  Expected Returns: {batch['expected_returns_date']}")
        if batch['actual_returns_date']:
            print(f"  Current Actual Returns: {batch['actual_returns_date']}")
        else:
            print(f"  Current Actual Returns: (not set)")

        # Input new return date
        new_return_date = self.input_date("\nEnter new actual return date")

        result = self.db.update_batch_return_date(batch_id, new_return_date)

        if result['success']:
            print(f"\n✅ {result['message']}")
            print(f"   Expected: {result['expected_returns_date']}")
            print(f"   Updated to: {result['actual_returns_date']}")
        else:
            print(f"\n❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_record_return_event(self):
        """Interactive: Record return event with reason"""
        self.print_header("🏷️  RECORD RETURN EVENT")

        product_id = self.input_product_id()
        print(f"\nBatch ID format: {product_id}-YYYY-MM-DD")
        batch_id = input("Enter batch ID: ").strip()
        return_date = self.input_date("Enter return date")
        quantity = self.input_quantity("Enter quantity returned")
        reason = self.input_reason()
        detail = input("\nEnter additional details (optional): ").strip()

        result = self.tracker.record_return_event(
            product_id, batch_id, return_date, quantity, reason, detail if detail else None
        )

        if result['success']:
            print(f"\n✅ {result['message']}")
            print(f"   Event ID: {result['event_id']}")
            print(f"   Batch Age: {result['batch_age_days']} days")
        else:
            print(f"\n❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_observer_report(self):
        """Interactive: Generate observer report"""
        self.print_header("📋 OBSERVER REPORT")

        product_id = self.input_product_id()
        result = self.db.generate_observer_report(product_id)

        if result['success']:
            stats = result['statistics']
            print(f"Product: {result['product_id']}")
            print(f"Report Date: {result['report_date']}\n")
            print("Statistics:")
            print(f"  Total Batches: {stats['total_batches']}")
            print(f"  Total Delivered: {stats['total_delivered']} units")
            print(f"  Total Returned: {stats['total_returned']} units")
            print(f"  Inferred Retail Sales: {stats['inferred_retail_sales']} units")
            print(f"  Waste Rate: {stats['waste_percentage']}%")
            print(f"  Active Batches: {stats['active_batches']}")
            print(f"  Day 10+ Batches: {stats['day_10_plus_batches']}\n")
            print("Alerts:")
            for alert in result['alerts']:
                print(f"  {alert}")
        else:
            print(f"❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_return_report(self):
        """Interactive: Generate return report"""
        self.print_header("📊 RETURN ANALYSIS REPORT")

        product_id = self.input_product_id()
        days = input("Enter number of days to analyze (default 30): ").strip()
        days = int(days) if days.isdigit() else 30

        result = self.tracker.generate_return_report(product_id, days)

        if result['success']:
            stats = result['statistics']
            print(f"Product: {result['product_id']}")
            print(f"Period: {result['period']}\n")
            print("Statistics:")
            print(f"  Total Returns: {stats['total_returns']} units")
            print(f"  Unique Batches: {stats['unique_batches']}")
            print(f"  Avg Batch Age: {stats['avg_batch_age_days']} days")
            print(f"  Total Events: {stats['total_events']}")
            print(f"  Avg per Event: {stats['avg_per_event']} units\n")

            print("Return Reasons:")
            for reason in result['reason_breakdown']:
                print(f"  {reason['reason']}: {reason['quantity']} units ({reason['events']} events)")

            print("\nDay of Week Trends:")
            for trend in result['day_of_week_trends']:
                print(f"  {trend['day']}: {trend['total_returned']} units")
        else:
            print(f"❌ Error: {result['error']}")

        input("\nPress Enter to continue...")

    def cmd_generate_charts(self):
        """Interactive: Generate return charts"""
        self.print_header("📈 GENERATE RETURN CHARTS")

        product_id = self.input_product_id()
        days = input("Enter number of days to chart (default 30): ").strip()
        days = int(days) if days.isdigit() else 30

        print("\nGenerating charts...")
        generator = ReturnChartGenerator()

        charts = [
            ('plot_returns_over_time', 'Returns Volume Over Time'),
            ('plot_returns_by_reason', 'Returns by Reason'),
            ('plot_day_of_week_pattern', 'Day-of-Week Pattern'),
            ('plot_batch_age_vs_returns', 'Batch Age Correlation'),
        ]

        for method_name, title in charts:
            try:
                method = getattr(generator, method_name)
                filename = method(product_id, days)
                print(f"  ✅ {title}: {filename}")
            except Exception as e:
                print(f"  ❌ {title}: {str(e)}")

        generator.close()
        print("\n✅ All charts generated to ./charts/ folder")
        input("\nPress Enter to continue...")

    def cmd_reset_database(self):
        """Interactive: Reset database with confirmation"""
        self.print_header("⚠️  DATABASE RESET - DANGER ZONE")

        print(f"{Colors.RED}{Colors.BOLD}WARNING: This will PERMANENTLY DELETE all data:{Colors.END}")
        print("  ❌ All batches")
        print("  ❌ All tokens")
        print("  ❌ All returns")
        print("  ❌ All reports")
        print()

        confirm1 = input("Type 'DELETE' to confirm: ").strip()
        if confirm1 != 'DELETE':
            print("\n❌ Reset cancelled")
            input("Press Enter to continue...")
            return

        confirm2 = input("Type 'YES I UNDERSTAND' to proceed: ").strip()
        if confirm2 != 'YES I UNDERSTAND':
            print("\n❌ Reset cancelled")
            input("Press Enter to continue...")
            return

        print("\n🔄 Resetting database...")
        print("  ⏳ Dropping tables...")
        result = self.db.reset_database()

        if result['success']:
            print(f"\n{Colors.GREEN}{Colors.BOLD}{result['message']}{Colors.END}")
            print("✅ All tables recreated empty and ready for fresh data")
            print("✅ Database is now ready to record fresh deliveries!")
        else:
            print(f"\n{Colors.RED}❌ Error: {result['error']}{Colors.END}")

        input("\nPress Enter to continue...")

    def run(self):
        """Main interactive loop"""
        while True:
            self.print_menu()
            max_option = 11 if CHARTS_AVAILABLE else 10
            choice = input(f"Select option (1-{max_option}): ").strip()

            if choice == '1':
                self.cmd_record_delivery()
            elif choice == '2':
                self.cmd_record_returns()
            elif choice == '3':
                self.cmd_view_batches()
            elif choice == '4':
                self.cmd_record_return_event()
            elif choice == '5':
                self.cmd_update_return_date()
            elif choice == '6':
                self.cmd_view_batch_tokens()
            elif choice == '7':
                self.cmd_observer_report()
            elif choice == '8':
                self.cmd_return_report()
            elif choice == '9' and CHARTS_AVAILABLE:
                self.cmd_generate_charts()
            elif choice == '10' and CHARTS_AVAILABLE:
                self.cmd_reset_database()
            elif choice == '9' and not CHARTS_AVAILABLE:
                self.cmd_reset_database()
            elif (choice == '10' and CHARTS_AVAILABLE) or (choice == '11' and CHARTS_AVAILABLE) or (
                    choice == '10' and not CHARTS_AVAILABLE):
                if (choice == '10' and not CHARTS_AVAILABLE) or choice == '11':
                    print("\n👋 Goodbye!\n")
                    break
            elif choice == '11' and CHARTS_AVAILABLE:
                print("\n👋 Goodbye!\n")
                break
            else:
                print("❌ Invalid option. Please try again.")
                input("Press Enter to continue...")

    def close(self):
        """Close database connections"""
        self.db.close()
        self.tracker.close()


if __name__ == '__main__':
    interactive = ObserverInteractive()
    try:
        interactive.run()
    finally:
        interactive.close()
