#!/usr/bin/env python3
"""
🍞 Bread Delivery Simulation Game
Simulates real-world bread distribution with random sales
"""

import random
from datetime import datetime, timedelta
from collections import defaultdict

class BreadSimulator:
    def __init__(self):
        self.inventory = []  # List of (delivery_date, expiry_date, quantity)
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        self.day = 0
        self.current_date = datetime(2026, 1, 6)  # Start on a Monday
        
    def is_delivery_day(self, date):
        """Mon=0, Tue=1, Thu=3, Fri=4"""
        return date.weekday() in [0, 1, 3, 4]
    
    def deliver_bread(self):
        """Deliver 10 loaves with 12-day expiry"""
        expiry = self.current_date + timedelta(days=12)
        self.inventory.append({
            'delivered': self.current_date,
            'expiry': expiry,
            'quantity': 10,
            'status': 'in_stock'
        })
        self.total_delivered += 10
        print(f"📦 DELIVERED: 10 loaves | Expires: {expiry.strftime('%a %b %d')}")
    
    def check_expiry_and_reveal_sales(self):
        """Check for expired batches and reveal random sales"""
        expired_batches = []
        
        for batch in self.inventory:
            if batch['status'] == 'in_stock' and batch['expiry'] <= self.current_date:
                # REVEAL TIME! Random sales between 0 and quantity
                available = batch['quantity']
                sales = random.randint(0, available)
                returns = available - sales
                
                batch['status'] = 'processed'
                batch['sold'] = sales
                batch['returned'] = returns
                
                self.total_sold += sales
                self.total_returned += returns
                
                expired_batches.append((batch, sales, returns))
        
        for batch, sales, returns in expired_batches:
            print(f"\n🎲 EXPIRY REVEAL for batch from {batch['delivered'].strftime('%a %b %d')}:")
            print(f"   📊 Random Sales: {sales} loaves SOLD")
            print(f"   🔄 Returns: {returns} loaves RETURNED")
    
    def get_current_stock(self):
        """Count all in_stock inventory"""
        return sum(b['quantity'] for b in self.inventory if b['status'] == 'in_stock')
    
    def display_status(self):
        """Show current game status"""
        print(f"\n{'='*60}")
        print(f"📅 Day {self.day}: {self.current_date.strftime('%A, %B %d, %Y')}")
        print(f"{'='*60}")
        print(f"📦 Current Stock: {self.get_current_stock()} loaves")
        print(f"📈 Total Delivered: {self.total_delivered}")
        print(f"💰 Total Sold: {self.total_sold}")
        print(f"🔄 Total Returned: {self.total_returned}")
        if self.total_delivered > 0:
            sell_rate = (self.total_sold / self.total_delivered) * 100
            return_rate = (self.total_returned / self.total_delivered) * 100
            print(f"📊 Sell Rate: {sell_rate:.1f}% | Return Rate: {return_rate:.1f}%")
    
    def show_inventory_detail(self):
        """Show all batches in inventory"""
        in_stock = [b for b in self.inventory if b['status'] == 'in_stock']
        if in_stock:
            print(f"\n📋 Active Inventory ({len(in_stock)} batches):")
            for b in in_stock:
                days_left = (b['expiry'] - self.current_date).days
                print(f"   • {b['quantity']} loaves | Delivered: {b['delivered'].strftime('%b %d')} | Expires in {days_left} days")
    
    def advance_day(self):
        """Move to next day"""
        self.day += 1
        self.current_date += timedelta(days=1)
    
    def run_simulation(self, weeks=4):
        """Run the simulation for X weeks"""
        print("\n" + "🍞"*30)
        print("   BREAD DELIVERY SIMULATION GAME")
        print("🍞"*30)
        print(f"\nRules:")
        print(f"  • Deliver 10 loaves on Mon, Tue, Thu, Fri")
        print(f"  • 12-day shelf life")
        print(f"  • Sales revealed randomly at expiry")
        print(f"  • Goal: Minimize returns!\n")
        
        input("Press Enter to start the simulation...")
        
        total_days = weeks * 7
        
        for _ in range(total_days):
            self.display_status()
            
            # Check expiries first (reveal sales)
            self.check_expiry_and_reveal_sales()
            
            # Deliver if it's a delivery day
            if self.is_delivery_day(self.current_date):
                self.deliver_bread()
            else:
                print(f"📭 No delivery today ({self.current_date.strftime('%A')})")
            
            self.show_inventory_detail()
            
            # Pause for user
            input("\n[Press Enter for next day...]")
            self.advance_day()
        
        # Final summary
        self.final_report()
    
    def final_report(self):
        """Show final game results"""
        print("\n" + "="*60)
        print("🏆 FINAL SIMULATION REPORT")
        print("="*60)
        print(f"📅 Days Simulated: {self.day}")
        print(f"📦 Total Delivered: {self.total_delivered} loaves")
        print(f"💰 Total Sold: {self.total_sold} loaves")
        print(f"🔄 Total Returned: {self.total_returned} loaves")
        
        if self.total_delivered > 0:
            sell_rate = (self.total_sold / self.total_delivered) * 100
            return_rate = (self.total_returned / self.total_delivered) * 100
            
            print(f"\n📊 PERFORMANCE:")
            print(f"   Sell Rate: {sell_rate:.1f}%")
            print(f"   Return Rate: {return_rate:.1f}%")
            
            if return_rate <= 5:
                print("\n🌟 EXCELLENT! Under 5% returns - optimal performance!")
            elif return_rate <= 10:
                print("\n✅ GOOD! Under 10% returns - acceptable range.")
            elif return_rate <= 20:
                print("\n⚠️  CAUTION! 10-20% returns - needs improvement.")
            else:
                print("\n❌ POOR! Over 20% returns - order quantities need adjustment.")


if __name__ == "__main__":
    sim = BreadSimulator()
    sim.run_simulation(weeks=4)  # Run for 4 weeks

