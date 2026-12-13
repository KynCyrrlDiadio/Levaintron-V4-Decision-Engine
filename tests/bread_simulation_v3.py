#!/usr/bin/env python3
"""
🍞 Bread Delivery Simulation Game v3
With hidden sales trend, Qwen AI operator, and graphing
"""

import math
import random
from datetime import datetime, timedelta
from collections import defaultdict
import matplotlib.pyplot as plt
import matplotlib.dates as mdates


class BreadSimulatorV3:
    def __init__(self, total_days=60):
        self.total_days = total_days
        self.inventory = []  # List of batches
        self.scheduled_deliveries = {}
        self.current_date = datetime(2026, 1, 26)  # Start Monday
        self.start_date = self.current_date
        self.day = 0
        self.default_quantity = 10
        self.shelf_life = 12
        
        # Statistics tracking
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        
        # Hidden sales trend (AI can't see this!)
        self.hidden_sales_trend = self._generate_sales_trend()
        
        # Observable data (what AI can see)
        self.observed_returns = []  # (date, batch_delivered, quantity_returned, return_pct)
        
        # Daily tracking for graphs
        self.daily_stock = []
        self.daily_sales = []
        self.daily_delivered = []
        self.daily_returns = []
        self.dates = []
        
        # Pre-schedule deliveries
        self._schedule_initial_deliveries(weeks=10)
        
        # Qwen decision log
        self.ai_decisions = []
    
    def _generate_sales_trend(self):
        """
        Generate hidden sales pattern:
        - 28-day cycle (4 weeks)
        - Week 1-2: Ramp up (low to high sales)
        - Week 3-4: Decline (high to low sales)
        - Add random noise for realism
        """
        sales = []
        base_sales = 2      # Minimum daily sales
        amplitude = 6       # Max variation
        
        for day in range(self.total_days + 30):  # Extra buffer
            # 28-day cycle
            cycle_day = day % 28
            
            if cycle_day < 14:
                # Ramp UP (days 0-13): linear increase
                trend = cycle_day / 14.0
            else:
                # Ramp DOWN (days 14-27): linear decrease
                trend = 1.0 - ((cycle_day - 14) / 14.0)
            
            # Scale to sales range
            daily_sales = base_sales + int(amplitude * trend)
            
            # Add noise (-2 to +2)
            noise = random.randint(-2, 2)
            daily_sales = max(0, daily_sales + noise)
            
            sales.append(daily_sales)
        
        return sales
    
    def _is_delivery_day(self, date):
        """Mon=0, Tue=1, Thu=3, Fri=4"""
        return date.weekday() in [0, 1, 3, 4]
    
    def _schedule_initial_deliveries(self, weeks=10):
        """Pre-schedule deliveries"""
        check_date = self.current_date
        for _ in range(weeks * 7):
            if self._is_delivery_day(check_date):
                self.scheduled_deliveries[check_date] = self.default_quantity
            check_date += timedelta(days=1)
    
    def _get_upcoming_delivery_dates(self, count=10):
        """Get next N delivery dates"""
        dates = []
        check_date = self.current_date
        while len(dates) < count:
            if self._is_delivery_day(check_date):
                dates.append(check_date)
            check_date += timedelta(days=1)
        return dates
    
    def _get_editable_dates(self):
        """4th delivery onward is editable"""
        upcoming = self._get_upcoming_delivery_dates(10)
        return upcoming[3:] if len(upcoming) > 3 else []
    
    def get_current_stock(self):
        """Total in-stock inventory"""
        return sum(b['remaining'] for b in self.inventory if b['status'] == 'in_stock')
    
    def deliver_bread(self):
        """Deliver scheduled quantity"""
        qty = self.scheduled_deliveries.get(self.current_date, 0)
        
        if qty > 0:
            expiry = self.current_date + timedelta(days=self.shelf_life)
            self.inventory.append({
                'delivered': self.current_date,
                'expiry': expiry,
                'original_qty': qty,
                'remaining': qty,
                'sold': 0,
                'status': 'in_stock'
            })
            self.total_delivered += qty
            return qty
        return 0
    
    def process_daily_sales(self):
        """
        Hidden sales consume from oldest batches (FIFO)
        Returns the amount sold (but AI doesn't see this directly)
        """
        sales_today = self.hidden_sales_trend[self.day]
        remaining_to_sell = sales_today
        actual_sold = 0
        
        # Sort batches by delivery date (oldest first)
        in_stock = sorted(
            [b for b in self.inventory if b['status'] == 'in_stock'],
            key=lambda x: x['delivered']
        )
        
        for batch in in_stock:
            if remaining_to_sell <= 0:
                break
            
            can_sell = min(batch['remaining'], remaining_to_sell)
            batch['remaining'] -= can_sell
            batch['sold'] += can_sell
            remaining_to_sell -= can_sell
            actual_sold += can_sell
        
        self.total_sold += actual_sold
        return actual_sold
    
    def check_expiry(self):
        """Check for expired batches and record returns"""
        returns_today = 0
        
        for batch in self.inventory:
            if batch['status'] == 'in_stock' and batch['expiry'] <= self.current_date:
                batch['status'] = 'expired'
                returned = batch['remaining']
                returns_today += returned
                self.total_returned += returned
                
                # Calculate return percentage for this batch
                return_pct = (returned / batch['original_qty']) * 100 if batch['original_qty'] > 0 else 0
                
                # Record observable data
                self.observed_returns.append({
                    'date': self.current_date,
                    'batch_delivered': batch['delivered'],
                    'original_qty': batch['original_qty'],
                    'sold': batch['sold'],
                    'returned': returned,
                    'return_pct': return_pct
                })
                
                print(f"\n🎯 EXPIRY REVEAL! Batch from {batch['delivered'].strftime('%b %d')}:")
                print(f"   Delivered: {batch['original_qty']} | Sold: {batch['sold']} | Returned: {returned}")
                print(f"   Return Rate: {return_pct:.1f}%")
        
        return returns_today
    
    def get_ai_observable_data(self):
        """
        Return only what the AI operator can see:
        - Current stock level
        - Historical return observations
        - Upcoming delivery schedule
        """
        return {
            'current_stock': self.get_current_stock(),
            'return_observations': self.observed_returns[-5:],  # Last 5 returns
            'avg_return_rate': self._calculate_avg_return_rate(),
            'upcoming_deliveries': self._get_upcoming_schedule(),
            'editable_dates': [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) 
                              for d in self._get_editable_dates()[:5]]
        }
    
    def _calculate_avg_return_rate(self):
        """Calculate average return rate from observations"""
        if not self.observed_returns:
            return 0.0
        return sum(r['return_pct'] for r in self.observed_returns) / len(self.observed_returns)
    
    def _get_upcoming_schedule(self):
        """Get upcoming delivery schedule"""
        upcoming = self._get_upcoming_delivery_dates(8)
        return [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) for d in upcoming]
    
    def ai_make_decision(self, observable_data):
        """
        AI Operator Decision Logic (placeholder for Qwen integration)
        For now: Simple rule-based logic
        Later: Replace with actual Qwen 7B calls
        """
        decision = None
        reason = ""
        
        avg_return = observable_data['avg_return_rate']
        current_stock = observable_data['current_stock']
        editable = observable_data['editable_dates']
        
        if not editable:
            return None, "No editable dates available"
        
        # Decision rules based on observable data
        if avg_return > 30:
            # High returns - cancel next editable delivery
            target_date = editable[0][0]
            decision = {'date': target_date, 'new_qty': 0}
            reason = f"High return rate ({avg_return:.1f}%) - cancelling delivery"
        
        elif avg_return > 20:
            # Medium returns - reduce quantity
            target_date = editable[0][0]
            current_qty = editable[0][1]
            new_qty = max(0, current_qty - 5)
            decision = {'date': target_date, 'new_qty': new_qty}
            reason = f"Elevated returns ({avg_return:.1f}%) - reducing from {current_qty} to {new_qty}"
        
        elif current_stock > 50:
            # Too much stock - reduce deliveries
            target_date = editable[0][0]
            decision = {'date': target_date, 'new_qty': 5}
            reason = f"High stock ({current_stock}) - reducing delivery to 5"
        
        elif avg_return < 5 and len(self.observed_returns) >= 3:
            # Very low returns - maybe increase
            target_date = editable[0][0]
            current_qty = editable[0][1]
            new_qty = min(20, current_qty + 5)
            if new_qty > current_qty:
                decision = {'date': target_date, 'new_qty': new_qty}
                reason = f"Low returns ({avg_return:.1f}%) - increasing from {current_qty} to {new_qty}"
        
        return decision, reason
    
    def apply_ai_decision(self, decision):
        """Apply AI's decision to modify delivery schedule"""
        if decision:
            target_date = datetime.strptime(decision['date'], '%Y-%m-%d')
            old_qty = self.scheduled_deliveries.get(target_date, 10)
            self.scheduled_deliveries[target_date] = decision['new_qty']
            
            self.ai_decisions.append({
                'day': self.day,
                'date': self.current_date,
                'target_date': target_date,
                'old_qty': old_qty,
                'new_qty': decision['new_qty']
            })
            return True
        return False
    
    def record_daily_stats(self):
        """Record stats for graphing"""
        self.dates.append(self.current_date)
        self.daily_stock.append(self.get_current_stock())
        self.daily_sales.append(self.hidden_sales_trend[self.day])
        
        delivered = self.scheduled_deliveries.get(self.current_date, 0)
        self.daily_delivered.append(delivered if self._is_delivery_day(self.current_date) else 0)
    
    def run_simulation(self, use_ai=True, verbose=True):
        """Run the full simulation"""
        print("\n" + "🍞"*30)
        print("   BREAD SIMULATION v3 - AI OPERATOR MODE")
        print("🍞"*30)
        print(f"\nDuration: {self.total_days} days")
        print(f"AI Operator: {'ENABLED' if use_ai else 'DISABLED'}")
        print(f"Sales trend: HIDDEN (only returns visible)")
        print("="*60)
        
        for day in range(self.total_days):
            self.day = day
            
            # 1. Record start-of-day stats
            self.record_daily_stats()
            
            # 2. Deliver if it's a delivery day
            delivered = self.deliver_bread() if self._is_delivery_day(self.current_date) else 0
            
            # 3. Process hidden sales (FIFO)
            sales = self.process_daily_sales()
            
            # 4. Check for expiries (reveal returns)
            returns = self.check_expiry()
            
            # 5. AI makes decision based on observable data
            if use_ai:
                observable = self.get_ai_observable_data()
                decision, reason = self.ai_make_decision(observable)
                
                if decision:
                    self.apply_ai_decision(decision)
                    if verbose:
                        print(f"\n🤖 AI DECISION: {reason}")
                        print(f"   Modified: {decision['date']} → {decision['new_qty']} loaves")
            
            if verbose and day % 7 == 0:  # Weekly summary
                print(f"\n--- Day {day} ({self.current_date.strftime('%b %d')}) ---")
                print(f"Stock: {self.get_current_stock()} | "
                      f"Delivered: {self.total_delivered} | "
                      f"Sold: {self.total_sold} | "
                      f"Returned: {self.total_returned}")
            
            # Advance day
            self.current_date += timedelta(days=1)
        
        # Generate final report and graphs
        self.final_report()
        self.generate_graphs()
    
    def final_report(self):
        """Print final statistics"""
        print("\n" + "="*60)
        print("🏆 FINAL SIMULATION REPORT")
        print("="*60)
        print(f"📅 Days Simulated: {self.total_days}")
        print(f"📦 Total Delivered: {self.total_delivered}")
        print(f"💰 Total Sold: {self.total_sold}")
        print(f"🔄 Total Returned: {self.total_returned}")
        
        if self.total_delivered > 0:
            return_rate = (self.total_returned / self.total_delivered) * 100
            sell_rate = (self.total_sold / self.total_delivered) * 100
            print(f"\n📊 Final Return Rate: {return_rate:.1f}%")
            print(f"📊 Sell-Through Rate: {sell_rate:.1f}%")
            
            if return_rate <= 5:
                print("\n🌟 EXCELLENT! Master-level performance!")
            elif return_rate <= 10:
                print("\n✅ GOOD! Within target range.")
            elif return_rate <= 20:
                print("\n⚠️  Needs improvement.")
            else:
                print("\n❌ High waste - AI needs tuning.")
        
        print(f"\n🤖 AI Decisions Made: {len(self.ai_decisions)}")
        for d in self.ai_decisions[:10]:
            print(f"   Day {d['day']}: {d['target_date'].strftime('%b %d')} "
                  f"{d['old_qty']} → {d['new_qty']}")
    
    def generate_graphs(self):
        """Generate visualization graphs"""
        fig, axes = plt.subplots(3, 1, figsize=(14, 10), sharex=True)
        
        # Convert dates for plotting
        plot_dates = self.dates
        
        # Graph 1: Stock Levels
        ax1 = axes[0]
        ax1.fill_between(plot_dates, self.daily_stock, alpha=0.3, color='blue')
        ax1.plot(plot_dates, self.daily_stock, 'b-', linewidth=2, label='Current Stock')
        ax1.set_ylabel('Stock Level')
        ax1.set_title('📦 Daily Stock Levels')
        ax1.legend(loc='upper right')
        ax1.grid(True, alpha=0.3)
        
        # Graph 2: Hidden Sales Trend (revealed after simulation)
        ax2 = axes[1]
        sales_data = self.hidden_sales_trend[:len(plot_dates)]
        ax2.bar(plot_dates, sales_data, color='green', alpha=0.6, label='Daily Sales (Hidden)')
        ax2.plot(plot_dates, sales_data, 'g-', linewidth=1)
        ax2.set_ylabel('Units Sold')
        ax2.set_title('💰 Hidden Sales Trend (Revealed Post-Simulation)')
        ax2.legend(loc='upper right')
        ax2.grid(True, alpha=0.3)
        
        # Graph 3: Deliveries and Returns
        ax3 = axes[2]
        # Deliveries
        delivery_dates = [d for d, qty in zip(plot_dates, self.daily_delivered) if qty > 0]
        delivery_qtys = [qty for qty in self.daily_delivered if qty > 0]
        ax3.bar(delivery_dates, delivery_qtys, color='blue', alpha=0.6, label='Deliveries', width=0.8)
        
        # Returns (from observations)
        if self.observed_returns:
            return_dates = [r['date'] for r in self.observed_returns]
            return_qtys = [r['returned'] for r in self.observed_returns]
            ax3.bar(return_dates, return_qtys, color='red', alpha=0.6, label='Returns', width=0.8)
        
        ax3.set_ylabel('Units')
        ax3.set_xlabel('Date')
        ax3.set_title('📊 Deliveries vs Returns')
        ax3.legend(loc='upper right')
        ax3.grid(True, alpha=0.3)
        
        # Format x-axis
        for ax in axes:
            ax.xaxis.set_major_locator(mdates.WeekdayLocator(interval=1))
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        # Save graph
        filename = f"bread_simulation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        plt.savefig(filename, dpi=150, bbox_inches='tight')
        print(f"\n📈 Graph saved: {filename}")
        plt.show()


if __name__ == "__main__":
    # Run simulation with AI operator
    sim = BreadSimulatorV3(total_days=60)  # 2 months
    sim.run_simulation(use_ai=True, verbose=True)
