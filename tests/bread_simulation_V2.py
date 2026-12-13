#!/usr/bin/env python3
"""
🍞 Bread Delivery Simulation Game v2
With order modification for 3rd delivery and beyond
"""

import random
from datetime import datetime, timedelta
from collections import defaultdict


class BreadSimulatorV2:
    def __init__(self):
        self.inventory = []
        self.scheduled_deliveries = {}  # date -> quantity
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        self.day = 0
        self.current_date = datetime(2026, 1, 26)  # Start on Monday
        self.default_quantity = 10
        self.shelf_life = 12
        
        # Pre-schedule deliveries for 6 weeks
        self._schedule_initial_deliveries(weeks=6)
    
    def _is_delivery_day(self, date):
        """Mon=0, Tue=1, Thu=3, Fri=4 (skip Wed=2, Sat=5, Sun=6)"""
        return date.weekday() in [0, 1, 3, 4]
    
    def _get_day_name(self, date):
        return date.strftime('%A')
    
    def _schedule_initial_deliveries(self, weeks=6):
        """Pre-schedule all deliveries with default quantity"""
        check_date = self.current_date
        for _ in range(weeks * 7):
            if self._is_delivery_day(check_date):
                self.scheduled_deliveries[check_date] = self.default_quantity
            check_date += timedelta(days=1)
    
    def _get_upcoming_delivery_dates(self, count=10):
        """Get next N delivery dates from today"""
        dates = []
        check_date = self.current_date
        while len(dates) < count:
            if self._is_delivery_day(check_date):
                dates.append(check_date)
            check_date += timedelta(days=1)
        return dates
    
    def _get_editable_dates(self):
        """Get dates that can be modified (3rd delivery onward)"""
        upcoming = self._get_upcoming_delivery_dates(10)
        # Skip first 2 (committed), return rest
        return upcoming[3:] if len(upcoming) > 3 else []
    
    def _get_committed_dates(self):
        """Get dates that are locked (today + next delivery)"""
        upcoming = self._get_upcoming_delivery_dates(4)
        return upcoming[:3] if len(upcoming) >= 3 else upcoming
    
    def show_delivery_schedule(self):
        """Display upcoming deliveries with edit status"""
        print(f"\n📅 DELIVERY SCHEDULE:")
        print("-" * 50)
        
        upcoming = self._get_upcoming_delivery_dates(8)
        committed = self._get_committed_dates()
        
        for i, date in enumerate(upcoming, 1):
            qty = self.scheduled_deliveries.get(date, self.default_quantity)
            day_name = self._get_day_name(date)
            date_str = date.strftime('%b %d')
            
            if date in committed:
                status = "🔒 COMMITTED"
            else:
                status = "✏️  EDITABLE"
            
            position = ""
            if i == 1:
                position = "(TODAY)" if date == self.current_date else "(NEXT)"
            elif i == 2:
                position = "(2nd)"
            elif i == 3:
                position = "(3rd)"
            elif i == 4:
                position = "(4th EARLIEST EDITABLE DAY)"
            
            print(f"  {i}. {day_name:9} {date_str} | {qty:2} loaves | {status} {position}")
    
    def modify_delivery(self):
        """Interactive menu to modify future deliveries"""
        editable = self._get_editable_dates()
        
        if not editable:
            print("❌ No editable dates available!")
            return
        
        print(f"\n✏️  MODIFY DELIVERY")
        print("-" * 50)
        print("Editable dates (3rd delivery onward):\n")
        
        for i, date in enumerate(editable, 1):
            qty = self.scheduled_deliveries.get(date, self.default_quantity)
            day_name = self._get_day_name(date)
            print(f"  {i}. {day_name} {date.strftime('%b %d')} - Currently: {qty} loaves")
        
        print(f"\n  0. Cancel")
        
        try:
            choice = input("\nSelect date to modify (1-{}, 0=cancel): ".format(len(editable)))
            if choice == '0' or choice == '':
                print("Cancelled.")
                return
            
            idx = int(choice) - 1
            if 0 <= idx < len(editable):
                selected_date = editable[idx]
                current_qty = self.scheduled_deliveries.get(selected_date, self.default_quantity)
                
                print(f"\n📦 Modifying {self._get_day_name(selected_date)} {selected_date.strftime('%b %d')}")
                print(f"   Current quantity: {current_qty}")
                print(f"   Options: 0 (cancel delivery), 5, 10, 15, 20, 25")
                
                new_qty = input("New quantity (or 'c' to cancel): ").strip()
                
                if new_qty.lower() == 'c':
                    print("Cancelled.")
                    return
                
                new_qty = int(new_qty)
                if new_qty < 0:
                    print("❌ Quantity cannot be negative!")
                    return
                
                self.scheduled_deliveries[selected_date] = new_qty
                
                if new_qty == 0:
                    print(f"✅ Cancelled delivery for {selected_date.strftime('%b %d')}")
                else:
                    print(f"✅ Updated: {selected_date.strftime('%b %d')} → {new_qty} loaves")
            else:
                print("Invalid selection.")
                
        except ValueError:
            print("Invalid input.")
    
    def deliver_bread(self):
        """Deliver scheduled quantity"""
        qty = self.scheduled_deliveries.get(self.current_date, 0)
        
        if qty > 0:
            expiry = self.current_date + timedelta(days=self.shelf_life)
            self.inventory.append({
                'delivered': self.current_date,
                'expiry': expiry,
                'quantity': qty,
                'status': 'in_stock'
            })
            self.total_delivered += qty
            print(f"📦 DELIVERED: {qty} loaves | Expires: {expiry.strftime('%a %b %d')}")
        elif self._is_delivery_day(self.current_date):
            print(f"📭 Delivery CANCELLED for today (was modified to 0)")
    
    def check_expiry_and_reveal_sales(self):
        """Check for expired batches and reveal random sales"""
        for batch in self.inventory:
            if batch['status'] == 'in_stock' and batch['expiry'] <= self.current_date:
                available = batch['quantity']
                # Random sales: weighted toward selling more (realistic)
                sales = random.randint(int(available * 0.3), available)
                returns = available - sales
                
                batch['status'] = 'processed'
                batch['sold'] = sales
                batch['returned'] = returns
                
                self.total_sold += sales
                self.total_returned += returns
                
                print(f"\n🎲 EXPIRY REVEAL! Batch from {batch['delivered'].strftime('%a %b %d')}:")
                print(f"   📊 Sales: {sales} loaves SOLD")
                print(f"   🔄 Returns: {returns} loaves RETURNED")
    
    def get_current_stock(self):
        return sum(b['quantity'] for b in self.inventory if b['status'] == 'in_stock')
    
    def display_status(self):
        print(f"\n{'='*60}")
        print(f"📅 Day {self.day}: {self.current_date.strftime('%A, %B %d, %Y')}")
        print(f"{'='*60}")
        print(f"📦 Current Stock: {self.get_current_stock()} loaves")
        print(f"📈 Delivered: {self.total_delivered} | 💰 Sold: {self.total_sold} | 🔄 Returned: {self.total_returned}")
        
        if self.total_delivered > 0:
            return_rate = (self.total_returned / self.total_delivered) * 100
            print(f"📊 Return Rate: {return_rate:.1f}%")
    
    def show_inventory_detail(self):
        in_stock = [b for b in self.inventory if b['status'] == 'in_stock']
        if in_stock:
            print(f"\n📋 Active Inventory:")
            for b in in_stock:
                days_left = (b['expiry'] - self.current_date).days
                print(f"   • {b['quantity']} loaves | From: {b['delivered'].strftime('%b %d')} | Expires in {days_left} days")
    
    def advance_day(self):
        self.day += 1
        self.current_date += timedelta(days=1)
    
    def run_simulation(self, weeks=4):
        print("\n" + "🍞"*30)
        print("   BREAD DELIVERY SIMULATION v2")
        print("🍞"*30)
        print(f"\nRules:")
        print(f"  • Deliver on Mon, Tue, Thu, Fri (skip Wed, Sat, Sun)")
        print(f"  • 12-day shelf life")
        print(f"  • Can modify 4th delivery onward")
        print(f"  • Today + Next two deliveries = COMMITTED (locked)")
        print(f"  • Goal: Keep returns under 10%!\n")
        
        input("Press Enter to start...")
        
        total_days = weeks * 7
        
        for _ in range(total_days):
            self.display_status()
            self.check_expiry_and_reveal_sales()
            
            if self._is_delivery_day(self.current_date):
                self.deliver_bread()
            else:
                day_name = self._get_day_name(self.current_date)
                print(f"📭 No delivery ({day_name})")
            
            self.show_inventory_detail()
            self.show_delivery_schedule()
            
            # User menu
            print(f"\n[ENTER] Next day | [M] Modify delivery | [Q] Quit")
            choice = input("> ").strip().lower()
            
            if choice == 'm':
                self.modify_delivery()
                input("\nPress Enter to continue...")
            elif choice == 'q':
                break
            
            self.advance_day()
        
        self.final_report()
    
    def final_report(self):
        print("\n" + "="*60)
        print("🏆 FINAL REPORT")
        print("="*60)
        print(f"📅 Days: {self.day}")
        print(f"📦 Delivered: {self.total_delivered}")
        print(f"💰 Sold: {self.total_sold}")
        print(f"🔄 Returned: {self.total_returned}")
        
        if self.total_delivered > 0:
            return_rate = (self.total_returned / self.total_delivered) * 100
            print(f"\n📊 Final Return Rate: {return_rate:.1f}%")
            
            if return_rate <= 5:
                print("🌟 EXCELLENT! Master-level inventory management!")
            elif return_rate <= 10:
                print("✅ GOOD! Within acceptable range.")
            elif return_rate <= 20:
                print("⚠️  Needs improvement. Try reducing orders.")
            else:
                print("❌ High waste. Order less on slow days.")


if __name__ == "__main__":
    sim = BreadSimulatorV2()
    sim.run_simulation(weeks=4)
