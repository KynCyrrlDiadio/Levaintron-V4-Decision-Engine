#!/usr/bin/env python3
"""
Bread Delivery Simulation - MLP Version (v3 - Fixed)
- Uses trained MLP (~3K params) instead of DeepSeek/Qwen LLM
- Lightning fast: microseconds vs seconds per decision
- v2 FIXES: Seasonal-aware initial orders, stockout override

For Levaintron-V4-Decision-Engine project.
"""

import math
import random
import json
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, List, Tuple
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Import MLP decision tools
try:
    from Application_env.ai_orchestrator.mlp_decision_tools import mlp_order_decision
    MLP_AVAILABLE = True
    print("MLP Engine loaded successfully!")
except ImportError as e:
    print(f"Warning: MLP not available ({e}), using rule-based fallback")
    MLP_AVAILABLE = False


class MLPBreadOperator:
    """MLP-based AI operator for bread ordering decisions - FAST!"""

    def __init__(self):
        self.available = MLP_AVAILABLE
        self.decision_history = []
        self.modified_dates = set()
        self.consecutive_stockout_days = 0

    def _get_seasonal_info(self, current_day: int, start_date: datetime) -> Dict:
        """Calculate seasonal demand information."""
        current_date = start_date + timedelta(days=current_day)
        day_of_year = current_date.timetuple().tm_yday

        # v7: INVERTED sine wave - winter peak, summer trough
        seasonal_multiplier = 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi / 2)

        month = current_date.month
        if month in [11, 12, 1, 2]:
            season = 'winter'
            demand_level = 'peak'
            recommended_base = 10
        elif month in [3, 4, 5]:
            season = 'spring'
            demand_level = 'falling'
            recommended_base = 7 if month == 4 else (10 if month == 3 else 5)
        elif month in [6, 7, 8]:
            season = 'summer'
            demand_level = 'low'
            recommended_base = 5
        else:
            season = 'fall'
            demand_level = 'rising'
            recommended_base = 10 if month >= 10 else 7

        return {
            'season': season,
            'demand_level': demand_level,
            'seasonal_multiplier': seasonal_multiplier,
            'recommended_base': recommended_base,
            'month': current_date.strftime('%B'),
            'day_of_year': day_of_year
        }

    def _snap_to_increment(self, qty: int) -> int:
        """Snap quantity to nearest 5-unit increment (0, 5, 10)"""
        valid_quantities = [0, 5, 10]
        return min(valid_quantities, key=lambda x: abs(x - qty))

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """Get MLP-based decisions - FAST!"""
        
        # Extract observable features
        current_stock = observable_data.get('current_stock', 15)
        biweekly_rate = observable_data.get('biweekly_return_rate', 
                                             observable_data.get('avg_return_rate', 12))
        seasonal_info = observable_data.get('seasonal_info', {})
        editable_dates = observable_data.get('editable_dates', [])
        
        # Track stockout severity
        if current_stock == 0:
            self.consecutive_stockout_days += 1
        else:
            self.consecutive_stockout_days = 0
        
        # CRITICAL: Stockout override - clear cooldowns if we're out of stock!
        critical_stockout = current_stock == 0 or self.consecutive_stockout_days > 2
        if critical_stockout and biweekly_rate < 10:
            # Clear cooldowns to allow emergency reordering
            self.modified_dates.clear()
        
        # Convert return rate to approximate sales rate
        estimated_sales_rate = max(1.0, 6.0 - (biweekly_rate / 5.0))
        
        # Weather score from seasonal info
        weather_score = seasonal_info.get('seasonal_multiplier', 0.7)
        
        # Check if holiday season
        season = seasonal_info.get('season', 'unknown')
        is_holiday = season == 'winter'
        recommended_base = seasonal_info.get('recommended_base', 5)
        
        decisions = []
        
        if not self.available:
            return self._fallback_decisions(observable_data)
        
        # Get MLP recommendation for current situation
        result = mlp_order_decision(
            current_inventory=current_stock,
            recent_sales_rate=estimated_sales_rate,
            weather_score=weather_score,
            is_holiday=is_holiday
        )
        
        mlp_decision = result['decision']
        confidence = result['confidence']
        
        # Determine target order quantity
        # TARGET STOCK RANGE: 7-15 loaves
        
        if critical_stockout:
            # TRUE EMERGENCY: Actually out of stock - maximize orders
            target_qty = 10
            change_reason = "STOCKOUT EMERGENCY"
        elif current_stock > 20:
            # WAY OVER TARGET: Stop ordering completely
            target_qty = 0
            change_reason = "OVERSTOCK >20 - stopping orders"
        elif current_stock > 15:
            # ABOVE TARGET (15): Reduce to minimum or stop
            target_qty = 0
            change_reason = "Above target (>15) - stopping orders"
        elif current_stock > 12:
            # NEAR TOP OF RANGE: Order conservatively
            target_qty = 5
            change_reason = "Near target ceiling - order 5"
        elif current_stock < 5:
            # CRITICALLY LOW: Need to order max
            target_qty = 10
            change_reason = "Critically low stock"
        elif current_stock < 7:
            # BELOW TARGET: Need to build stock
            target_qty = 10
            change_reason = "Below target (<7) - order 10"
        elif current_stock < 10:
            # LOW END OF RANGE: Order more
            target_qty = 10 if mlp_decision >= 5 else 5
            change_reason = "Low range (7-10) - ordering more"
        else:
            # IN SWEET SPOT (10-12): Trust MLP but be moderate
            target_qty = mlp_decision if confidence > 0.5 else 5
            change_reason = f"MLP decision ({confidence:.0%})"
        
        # Apply to multiple editable deliveries if needed
        changes_made = 0
        max_changes = 3 if critical_stockout else 1
        
        for date_info in editable_dates[:7]:
            if changes_made >= max_changes:
                break
                
            if isinstance(date_info, (list, tuple)):
                date, current_qty = date_info[0], date_info[1]
            else:
                continue
                
            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
            
            # Skip already modified dates (unless critical stockout)
            if date_str in self.modified_dates and not critical_stockout:
                continue
            
            # Check if change is needed
            if target_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': target_qty})
                self.modified_dates.add(date_str)
                changes_made += 1
        
        reasoning = (f"{change_reason}. MLP: {mlp_decision} ({confidence:.0%}). "
                     f"Returns: {biweekly_rate:.1f}%, Season: {season}, Stock: {current_stock}")
        
        return decisions, reasoning

    def _fallback_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """Rule-based fallback when MLP not available."""
        current_stock = observable_data.get('current_stock', 15)
        biweekly_rate = observable_data.get('biweekly_return_rate', 12)
        seasonal_info = observable_data.get('seasonal_info', {})
        editable_dates = observable_data.get('editable_dates', [])
        
        decisions = []
        recommended_base = seasonal_info.get('recommended_base', 5)
        
        # Stockout override
        if current_stock == 0 and biweekly_rate < 10:
            target_qty = 10
        elif biweekly_rate > 20:
            target_qty = 5
        elif biweekly_rate < 10:
            target_qty = 10
        else:
            target_qty = recommended_base
        
        for date_info in editable_dates[:3]:
            if isinstance(date_info, (list, tuple)):
                date, current_qty = date_info[0], date_info[1]
            else:
                continue
                
            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
            
            if date_str in self.modified_dates:
                continue
            
            if target_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': target_qty})
                self.modified_dates.add(date_str)
                break
        
        return decisions, f"Fallback: Returns {biweekly_rate:.1f}%, target {target_qty}"


class BreadSimulator:
    """Bread delivery simulation with MLP decision engine."""
    
    # Bread shelf life in days
    SHELF_LIFE_DAYS = 12

    def __init__(self, simulation_days: int = 365, start_date: datetime = None):
        self.simulation_days = simulation_days
        self.start_date = start_date or datetime(2025, 1, 1)
        
        # State
        self.current_stock = 20  # v2: Start with more stock
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        
        # FIFO Batch Tracking: list of {qty, age} - oldest first
        # Each batch tracks how many loaves and how old they are
        self.bread_batches = [{'qty': 20, 'age': 0}]  # Initial stock as fresh batch
        
        # Tracking
        self.daily_records = []
        self.return_observations = []
        self.stockout_days = 0
        
        # Schedule: deliveries every 3 days (Mon, Thu pattern)
        self.delivery_schedule = {}
        self._generate_initial_schedule()
        
        # AI Operator
        self.operator = MLPBreadOperator()
    
    def _add_batch(self, qty: int):
        """Add a new fresh batch of bread (age 0)."""
        if qty > 0:
            self.bread_batches.append({'qty': qty, 'age': 0})
    
    def _age_batches(self):
        """Age all batches by 1 day."""
        for batch in self.bread_batches:
            batch['age'] += 1
    
    def _sell_fifo(self, demand: int) -> int:
        """
        Sell bread using FIFO - oldest batches first.
        Returns actual quantity sold.
        """
        sold = 0
        remaining_demand = demand
        
        while remaining_demand > 0 and self.bread_batches:
            # Get oldest batch (first in list)
            oldest = self.bread_batches[0]
            
            if oldest['qty'] <= remaining_demand:
                # Sell entire batch
                sold += oldest['qty']
                remaining_demand -= oldest['qty']
                self.bread_batches.pop(0)
            else:
                # Partial sale from batch
                oldest['qty'] -= remaining_demand
                sold += remaining_demand
                remaining_demand = 0
        
        return sold
    
    def _expire_old_batches(self) -> int:
        """
        Remove batches that have exceeded shelf life (12 days).
        Returns total expired loaves.
        """
        expired = 0
        fresh_batches = []
        
        for batch in self.bread_batches:
            if batch['age'] >= self.SHELF_LIFE_DAYS:
                # This batch has expired!
                expired += batch['qty']
            else:
                fresh_batches.append(batch)
        
        self.bread_batches = fresh_batches
        return expired
    
    def _get_total_stock(self) -> int:
        """Calculate total stock from all batches."""
        return sum(batch['qty'] for batch in self.bread_batches)
    
    def _sync_stock(self):
        """Sync current_stock with batch tracking."""
        self.current_stock = self._get_total_stock()

    def _generate_initial_schedule(self):
        """
        Generate initial delivery schedule with SEASONAL awareness.
        v3 FIX: More frequent deliveries in high-demand seasons.
        """
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            month = date.month
            weekday = date.weekday()
            
            # v3 FIX: Seasonal delivery frequency
            if month in [11, 12, 1, 2, 3, 10]:
                # HIGH demand (winter + transition): Mon, Wed, Fri (3x/week)
                delivery_days = [0, 2, 4]
                initial_qty = 10
            elif month in [4, 5, 9]:
                # MEDIUM demand (spring/fall): Mon, Thu (2x/week)
                delivery_days = [0, 3]
                initial_qty = 7
            else:
                # LOW demand (summer): Mon, Thu (2x/week)
                delivery_days = [0, 3]
                initial_qty = 5
            
            if weekday in delivery_days:
                self.delivery_schedule[date] = initial_qty

    def _get_seasonal_multiplier(self, day: int) -> float:
        """Get seasonal demand multiplier (inverted for bread)."""
        day_of_year = (self.start_date + timedelta(days=day)).timetuple().tm_yday
        return 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi / 2)

    def _simulate_sales(self, day: int) -> int:
        """
        Simulate daily sales based on stock and season.
        Uses FIFO - sells oldest bread first.
        """
        self._sync_stock()
        if self.current_stock <= 0:
            return 0
        
        seasonal_mult = self._get_seasonal_multiplier(day)
        
        # Base demand with some randomness
        base_demand = 3.5 + random.uniform(-0.5, 0.5)
        demand = base_demand * seasonal_mult
        
        # Weekend effect
        current_date = self.start_date + timedelta(days=day)
        if current_date.weekday() in [5, 6]:
            demand *= 1.15
        
        # FIFO selling - oldest bread sells first
        demand_int = int(demand + 0.5)
        actual_sales = self._sell_fifo(demand_int)
        self._sync_stock()
        return actual_sales

    def _calculate_returns(self, day: int) -> int:
        """
        Calculate expired bread using TRUE FIFO age tracking.
        Bread expires exactly at SHELF_LIFE_DAYS (12 days).
        Returns = loaves that hit 12 days old without being sold.
        """
        # First, age all batches by 1 day
        self._age_batches()
        
        # Then expire any batches that are 12+ days old
        expired = self._expire_old_batches()
        
        # Sync stock after expiration
        self._sync_stock()
        
        return expired

    def _get_observable_data(self, day: int) -> Dict:
        """Build observable data for AI operator."""
        current_date = self.start_date + timedelta(days=day)
        
        # Get editable future deliveries (4+ days out)
        editable = []
        for future_day in range(day + 4, min(day + 25, self.simulation_days)):
            future_date = self.start_date + timedelta(days=future_day)
            if future_date in self.delivery_schedule:
                editable.append((future_date, self.delivery_schedule[future_date]))
        
        # Calculate biweekly return rate
        recent_returns = self.return_observations[-14:] if self.return_observations else []
        if recent_returns:
            total_ret = sum(r.get('returned', 0) for r in recent_returns)
            total_del = sum(r.get('delivered', 10) for r in recent_returns)
            biweekly_rate = (total_ret / max(1, total_del)) * 100
        else:
            biweekly_rate = 12.0  # Assume optimal to start
        
        # Overall return rate
        if self.total_delivered > 0:
            avg_return_rate = (self.total_returned / self.total_delivered) * 100
        else:
            avg_return_rate = 0
        
        seasonal_info = self.operator._get_seasonal_info(day, self.start_date)
        
        return {
            'current_stock': self.current_stock,
            'current_day': day,
            'current_date': current_date.strftime('%Y-%m-%d'),
            'biweekly_return_rate': biweekly_rate,
            'avg_return_rate': avg_return_rate,
            'trend_direction': 'stable',
            'days_since_return': 1,
            'editable_dates': editable,
            'seasonal_info': seasonal_info,
            'return_observations': self.return_observations[-20:]
        }

    def run(self, verbose: bool = True) -> Dict:
        """Run the full simulation."""
        print("=" * 60)
        print("Bread Simulation v3 - MLP Decision Engine")
        print(f"Duration: {self.simulation_days} days")
        print(f"Start: {self.start_date.strftime('%Y-%m-%d')}")
        print("v3 FIXES: 3x/week winter deliveries, stockout override")
        print("=" * 60)
        
        for day in range(self.simulation_days):
            current_date = self.start_date + timedelta(days=day)
            
            # Process delivery - add as fresh batch (FIFO tracking)
            delivery = 0
            if current_date in self.delivery_schedule:
                delivery = self.delivery_schedule[current_date]
                self._add_batch(delivery)  # Add fresh batch (age 0)
                self.total_delivered += delivery
                self._sync_stock()
            
            # Simulate sales (uses FIFO - oldest bread sells first)
            sales = self._simulate_sales(day)
            self.total_sold += sales
            
            # Calculate returns (ages batches, expires old ones at 12 days)
            returns = self._calculate_returns(day)
            self.total_returned += returns
            
            # Stock is managed by batch tracking
            self._sync_stock()
            
            # Track stockouts
            if self.current_stock == 0:
                self.stockout_days += 1
            
            # Record
            self.daily_records.append({
                'day': day,
                'date': current_date,
                'delivery': delivery,
                'sales': sales,
                'returns': returns,
                'stock': self.current_stock
            })
            
            if delivery > 0:
                self.return_observations.append({
                    'date': current_date.strftime('%Y-%m-%d'),
                    'delivered': delivery,
                    'returned': returns
                })
            
            # AI decisions every 7 days after day 7 (earlier start)
            if day >= 7 and day % 7 == 0:
                observable = self._get_observable_data(day)
                decisions, reasoning = self.operator.get_decisions(observable)
                
                for decision in decisions:
                    date_str = decision['date']
                    new_qty = decision['new_qty']
                    
                    # Apply to schedule
                    for future_date in self.delivery_schedule:
                        if future_date.strftime('%Y-%m-%d') == date_str:
                            self.delivery_schedule[future_date] = new_qty
                            break
                
                if verbose and decisions:
                    print(f"Day {day:3d} | Stock: {self.current_stock:2d} | "
                          f"Returns: {observable['biweekly_return_rate']:.1f}% | "
                          f"Changes: {len(decisions)}")
        
        # Final stats
        final_return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100
        
        results = {
            'total_delivered': self.total_delivered,
            'total_sold': self.total_sold,
            'total_returned': self.total_returned,
            'return_rate': final_return_rate,
            'final_stock': self.current_stock,
            'stockout_days': self.stockout_days,
            'stockout_pct': stockout_pct,
            'days': self.simulation_days
        }
        
        print("\n" + "=" * 60)
        print("SIMULATION COMPLETE")
        print("=" * 60)
        print(f"Total Delivered: {self.total_delivered} loaves")
        print(f"Total Sold: {self.total_sold} loaves")
        print(f"Total Returned: {self.total_returned} loaves")
        print(f"Return Rate: {final_return_rate:.1f}% (Target: 0-5% for 12-day shelf life)")
        print(f"Stockout Days: {self.stockout_days} ({stockout_pct:.1f}%)")
        print("=" * 60)
        
        # Evaluation (updated for 12-day shelf life)
        if final_return_rate <= 5 and stockout_pct < 2:
            print("EXCELLENT - Low waste and good availability!")
        elif final_return_rate <= 5:
            print("GOOD - Minimal waste, check stockout frequency")
        elif final_return_rate <= 10:
            print("ACCEPTABLE - Some waste, consider tighter stock control")
        else:
            print("OVER-ORDERING - Too much waste, reduce orders")
        
        if stockout_pct > 10:
            print(f"WARNING: {stockout_pct:.1f}% stockout days - customers unhappy!")
        
        return results

    def plot_results(self, save_path: str = None):
        """Plot simulation results with 4 panels: Orders, Stock, Sales, Returns."""
        if not self.daily_records:
            print("No data to plot")
            return
        
        fig, axes = plt.subplots(4, 1, figsize=(16, 14), sharex=True)
        fig.suptitle('Bread Inventory Simulation - MLP Decision Engine (3,107 params, 95% accuracy)', 
                     fontsize=14, fontweight='bold')
        
        dates = [r['date'] for r in self.daily_records]
        stocks = [r['stock'] for r in self.daily_records]
        sales = [r['sales'] for r in self.daily_records]
        returns = [r['returns'] for r in self.daily_records]
        deliveries = [r['delivery'] for r in self.daily_records]
        
        # Calculate running totals for summary
        total_delivered = sum(deliveries)
        total_sold = sum(sales)
        total_returned = sum(returns)
        return_rate = (total_returned / max(1, total_delivered)) * 100
        
        # Panel 1: MLP Orders (Deliveries)
        # Color-code by quantity: 0=gray, 5=orange, 10=purple
        colors = ['#808080' if d == 0 else '#FF8C00' if d == 5 else '#9932CC' for d in deliveries]
        axes[0].bar(dates, deliveries, alpha=0.8, color=colors, width=1, edgecolor='none')
        axes[0].set_ylabel('Loaves Ordered', fontsize=11)
        axes[0].set_title('MLP Ordering Decisions (0, 5, or 10 loaves per delivery)', fontsize=11)
        axes[0].set_ylim(0, 12)
        axes[0].axhline(y=5, color='orange', linestyle='--', alpha=0.4, label='Order 5')
        axes[0].axhline(y=10, color='purple', linestyle='--', alpha=0.4, label='Order 10')
        axes[0].legend(loc='upper right', fontsize=9)
        axes[0].set_yticks([0, 5, 10])
        
        # Panel 2: Stock levels
        axes[1].fill_between(dates, stocks, alpha=0.3, color='blue')
        axes[1].plot(dates, stocks, 'b-', linewidth=1)
        axes[1].set_ylabel('Stock Level', fontsize=11)
        axes[1].set_title('Daily Inventory (Target: 10-20 loaves)', fontsize=11)
        axes[1].axhline(y=10, color='g', linestyle='--', alpha=0.5, label='Min Target (10)')
        axes[1].axhline(y=20, color='r', linestyle='--', alpha=0.5, label='Max Target (20)')
        axes[1].legend(loc='upper right', fontsize=9)
        axes[1].set_ylim(0, 30)
        
        # Highlight stockout days
        stockout_dates = [dates[i] for i, s in enumerate(stocks) if s == 0]
        if stockout_dates:
            for sd in stockout_dates:
                axes[1].axvline(x=sd, color='red', alpha=0.3, linewidth=2)
        
        # Panel 3: Daily Sales
        axes[2].bar(dates, sales, alpha=0.7, color='green', width=1)
        axes[2].set_ylabel('Daily Sales', fontsize=11)
        axes[2].set_title(f'Daily Sales (Total: {total_sold} loaves sold)', fontsize=11)
        axes[2].set_ylim(0, max(sales) + 1 if sales else 6)
        
        # Add seasonal labels
        for month_num, month_name in [(1, 'Winter'), (4, 'Spring'), (7, 'Summer'), (10, 'Fall')]:
            month_date = datetime(dates[0].year, month_num, 15)
            if dates[0] <= month_date <= dates[-1]:
                axes[2].axvline(x=month_date, color='gray', alpha=0.3, linestyle=':')
        
        # Panel 4: Daily Returns (waste)
        axes[3].bar(dates, returns, alpha=0.7, color='red', width=1)
        axes[3].set_ylabel('Daily Returns', fontsize=11)
        axes[3].set_title(f'Daily Returns/Waste (Total: {total_returned} loaves, Rate: {return_rate:.1f}%)', fontsize=11)
        axes[3].set_xlabel('Date', fontsize=11)
        axes[3].set_ylim(0, max(returns) + 1 if returns else 4)
        
        # Format x-axis for all panels
        for ax in axes:
            ax.xaxis.set_major_locator(mdates.MonthLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
            ax.grid(axis='y', alpha=0.3)
        
        # Add summary box
        summary_text = (f"Summary: {total_delivered} delivered | {total_sold} sold | "
                        f"{total_returned} returned | {return_rate:.1f}% waste rate")
        fig.text(0.5, 0.01, summary_text, ha='center', fontsize=11, 
                 bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
        
        plt.tight_layout(rect=[0, 0.03, 1, 0.97])
        
        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"Plot saved to: {save_path}")
        
        plt.show()

    def plot_month(self, month: int = 1, year: int = 2025, save_path: str = None):
        """Plot a single month view with daily detail."""
        if not self.daily_records:
            print("No data to plot")
            return
        
        # Filter records for the specified month
        month_records = [r for r in self.daily_records 
                         if r['date'].month == month and r['date'].year == year]
        
        if not month_records:
            print(f"No data for {year}-{month:02d}")
            return
        
        month_name = month_records[0]['date'].strftime('%B %Y')
        
        fig, axes = plt.subplots(4, 1, figsize=(14, 12), sharex=True)
        fig.suptitle(f'MLP Bread Decisions - {month_name} (Daily Detail)', 
                     fontsize=14, fontweight='bold')
        
        dates = [r['date'] for r in month_records]
        days = [r['date'].day for r in month_records]
        stocks = [r['stock'] for r in month_records]
        sales = [r['sales'] for r in month_records]
        returns = [r['returns'] for r in month_records]
        deliveries = [r['delivery'] for r in month_records]
        
        # Calculate month totals
        month_delivered = sum(deliveries)
        month_sold = sum(sales)
        month_returned = sum(returns)
        month_return_rate = (month_returned / max(1, month_delivered)) * 100
        
        # Panel 1: MLP Orders with day labels
        colors = ['#808080' if d == 0 else '#FF8C00' if d == 5 else '#9932CC' for d in deliveries]
        bars = axes[0].bar(days, deliveries, alpha=0.8, color=colors, edgecolor='black', linewidth=0.5)
        axes[0].set_ylabel('Loaves Ordered', fontsize=11)
        axes[0].set_title('MLP Ordering Decisions', fontsize=11)
        axes[0].set_ylim(0, 12)
        axes[0].set_yticks([0, 5, 10])
        axes[0].axhline(y=5, color='orange', linestyle='--', alpha=0.4)
        axes[0].axhline(y=10, color='purple', linestyle='--', alpha=0.4)
        # Add value labels on bars
        for bar, val in zip(bars, deliveries):
            if val > 0:
                axes[0].text(bar.get_x() + bar.get_width()/2, val + 0.3, str(val), 
                            ha='center', va='bottom', fontsize=8, fontweight='bold')
        
        # Panel 2: Stock levels
        axes[1].fill_between(days, stocks, alpha=0.3, color='blue')
        axes[1].plot(days, stocks, 'b-', linewidth=2, marker='o', markersize=4)
        axes[1].set_ylabel('Stock Level', fontsize=11)
        axes[1].set_title('Daily Inventory', fontsize=11)
        axes[1].axhline(y=10, color='g', linestyle='--', alpha=0.5, label='Min (10)')
        axes[1].axhline(y=20, color='r', linestyle='--', alpha=0.5, label='Max (20)')
        axes[1].legend(loc='upper right', fontsize=9)
        axes[1].set_ylim(0, max(stocks) + 5)
        # Add stock value labels
        for d, s in zip(days, stocks):
            axes[1].text(d, s + 1, str(s), ha='center', fontsize=7, alpha=0.7)
        
        # Panel 3: Daily Sales
        axes[2].bar(days, sales, alpha=0.7, color='green', edgecolor='darkgreen', linewidth=0.5)
        axes[2].set_ylabel('Daily Sales', fontsize=11)
        axes[2].set_title(f'Daily Sales (Month Total: {month_sold} loaves)', fontsize=11)
        axes[2].set_ylim(0, max(sales) + 1 if sales else 6)
        
        # Panel 4: Daily Returns
        axes[3].bar(days, returns, alpha=0.7, color='red', edgecolor='darkred', linewidth=0.5)
        axes[3].set_ylabel('Daily Returns', fontsize=11)
        axes[3].set_title(f'Daily Returns (Month Total: {month_returned}, Rate: {month_return_rate:.1f}%)', fontsize=11)
        axes[3].set_xlabel('Day of Month', fontsize=11)
        axes[3].set_ylim(0, max(returns) + 1 if max(returns) > 0 else 2)
        
        # Format x-axis for all panels
        for ax in axes:
            ax.set_xticks(days)
            ax.set_xlim(0.5, max(days) + 0.5)
            ax.grid(axis='y', alpha=0.3)
            ax.grid(axis='x', alpha=0.2)
        
        # Add weekday labels on bottom
        weekdays = [r['date'].strftime('%a')[0] for r in month_records]  # M, T, W, T, F, S, S
        ax2 = axes[3].twiny()
        ax2.set_xlim(axes[3].get_xlim())
        ax2.set_xticks(days)
        ax2.set_xticklabels(weekdays, fontsize=8)
        ax2.xaxis.set_ticks_position('bottom')
        ax2.xaxis.set_label_position('bottom')
        ax2.spines['bottom'].set_position(('outward', 20))
        
        # Summary
        summary = f"Month Summary: {month_delivered} delivered | {month_sold} sold | {month_returned} returned | {month_return_rate:.1f}% waste"
        fig.text(0.5, 0.01, summary, ha='center', fontsize=11,
                 bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
        
        plt.tight_layout(rect=[0, 0.04, 1, 0.96])
        
        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"Plot saved to: {save_path}")
        
        plt.show()
        
        return {
            'month': month_name,
            'delivered': month_delivered,
            'sold': month_sold,
            'returned': month_returned,
            'return_rate': month_return_rate
        }


def main():
    """Run the MLP bread simulation."""
    import time
    import argparse
    
    parser = argparse.ArgumentParser(description="MLP Bread Simulation (3-Year)")
    parser.add_argument("--month", type=int, default=None,
                        help="View specific month (1-12)")
    parser.add_argument("--year", type=int, default=2025,
                        help="Year to view (2025, 2026, or 2027)")
    parser.add_argument("--all-months", action="store_true",
                        help="Generate plots for all 36 months (3 years)")
    args = parser.parse_args()
    
    print("\n" + "=" * 60)
    print("MLP BREAD SIMULATION v3")
    print("Using trained neural network for ordering decisions")
    print("FIXES: Seasonal delivery frequency, stockout override")
    print("=" * 60 + "\n")
    
    start_time = time.time()
    
    # Run 3-year simulation
    sim = BreadSimulator(
        simulation_days=1095,  # 3 years
        start_date=datetime(2025, 1, 1)
    )
    
    results = sim.run(verbose=True)
    
    elapsed = time.time() - start_time
    print(f"\nSimulation completed in {elapsed:.2f} seconds")
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    if args.all_months:
        # Generate all 36 monthly plots (3 years)
        print("\nGenerating monthly plots for all 3 years...")
        for year in [2025, 2026, 2027]:
            for month in range(1, 13):
                month_path = f"bread_month_{year}_{month:02d}_{timestamp}.png"
                sim.plot_month(month=month, year=year, save_path=month_path)
        print(f"Generated 36 monthly plots")
    elif args.month:
        # Show specific month and year
        month_path = f"bread_month_{args.year}_{args.month:02d}_{timestamp}.png"
        sim.plot_month(month=args.month, year=args.year, save_path=month_path)
    else:
        # Show full simulation (default)
        plot_path = f"bread_simulation_mlp_v3_{timestamp}.png"
        sim.plot_results(save_path=plot_path)
    
    return results, sim


if __name__ == "__main__":
    main()
