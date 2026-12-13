#!/usr/bin/env python3
"""
Bread Delivery Simulation - MLP Version
- Uses trained MLP (~3K params) instead of DeepSeek/Qwen LLM
- Lightning fast: microseconds vs seconds per decision
- Same logic as deepseek_bread_simulator.py but 1000x faster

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
            recommended_base = 5 if month == 9 else 10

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
        
        # Convert return rate to approximate sales rate
        # Higher returns = lower sales = lower demand
        # Return rate 20% means 80% sold, so sales_rate ~ 4-5/day
        # Return rate 10% means 90% sold, so sales_rate ~ 5-6/day
        estimated_sales_rate = max(1.0, 6.0 - (biweekly_rate / 5.0))
        
        # Weather score from seasonal info
        weather_score = seasonal_info.get('seasonal_multiplier', 0.7)
        
        # Check if holiday season
        season = seasonal_info.get('season', 'unknown')
        is_holiday = season == 'winter'
        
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
        
        # Apply to editable deliveries
        for date_info in editable_dates[:5]:  # Look at next 5 deliveries
            if isinstance(date_info, (list, tuple)):
                date, current_qty = date_info[0], date_info[1]
            else:
                continue
                
            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
            
            # Skip already modified dates
            if date_str in self.modified_dates:
                continue
            
            # Decide if we should change this delivery
            should_change = False
            new_qty = current_qty
            
            # Return rate too high -> reduce orders
            if biweekly_rate > 20 and current_qty > 5:
                new_qty = 5
                should_change = True
            elif biweekly_rate > 15 and current_qty > 5:
                new_qty = 5
                should_change = True
            # Return rate too low -> increase orders  
            elif biweekly_rate < 10 and current_qty < 10:
                new_qty = 10
                should_change = True
            # Use MLP decision when returns are optimal
            elif 10 <= biweekly_rate <= 15:
                if mlp_decision != current_qty and confidence > 0.7:
                    new_qty = mlp_decision
                    should_change = True
            
            if should_change and new_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': new_qty})
                self.modified_dates.add(date_str)
                break  # One change at a time
        
        reasoning = (f"MLP decision: {mlp_decision} ({confidence:.0%} confidence). "
                     f"Return rate: {biweekly_rate:.1f}%, Season: {season}, "
                     f"Est. sales rate: {estimated_sales_rate:.1f}/day")
        
        return decisions, reasoning

    def _fallback_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """Rule-based fallback when MLP not available."""
        biweekly_rate = observable_data.get('biweekly_return_rate', 12)
        seasonal_info = observable_data.get('seasonal_info', {})
        editable_dates = observable_data.get('editable_dates', [])
        
        decisions = []
        recommended_base = seasonal_info.get('recommended_base', 5)
        
        for date_info in editable_dates[:3]:
            if isinstance(date_info, (list, tuple)):
                date, current_qty = date_info[0], date_info[1]
            else:
                continue
                
            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
            
            if date_str in self.modified_dates:
                continue
            
            new_qty = current_qty
            if biweekly_rate > 20:
                new_qty = max(0, current_qty - 5)
            elif biweekly_rate < 10:
                new_qty = min(10, current_qty + 5)
            elif 10 <= biweekly_rate <= 15:
                new_qty = recommended_base
            
            new_qty = self._snap_to_increment(new_qty)
            
            if new_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': new_qty})
                self.modified_dates.add(date_str)
                break
        
        return decisions, f"Fallback: Return rate {biweekly_rate:.1f}%, seasonal base {recommended_base}"


class BreadSimulator:
    """Simplified bread delivery simulation for MLP testing."""

    def __init__(self, simulation_days: int = 365, start_date: datetime = None):
        self.simulation_days = simulation_days
        self.start_date = start_date or datetime(2025, 1, 1)
        
        # State
        self.current_stock = 15
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        
        # Tracking
        self.daily_records = []
        self.return_observations = []
        
        # Schedule: deliveries every 3 days (Mon, Thu pattern)
        self.delivery_schedule = {}
        self._generate_initial_schedule()
        
        # AI Operator
        self.operator = MLPBreadOperator()

    def _generate_initial_schedule(self):
        """Generate initial delivery schedule."""
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            # Deliver Mon (0), Thu (3)
            if date.weekday() in [0, 3]:
                self.delivery_schedule[date] = 5  # Start with 5 loaves

    def _get_seasonal_multiplier(self, day: int) -> float:
        """Get seasonal demand multiplier (inverted for bread)."""
        day_of_year = (self.start_date + timedelta(days=day)).timetuple().tm_yday
        return 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi / 2)

    def _simulate_sales(self, day: int) -> int:
        """Simulate daily sales based on stock and season."""
        if self.current_stock <= 0:
            return 0
        
        seasonal_mult = self._get_seasonal_multiplier(day)
        base_demand = 4 + random.uniform(-1, 1)
        demand = base_demand * seasonal_mult
        
        # Weekend effect
        current_date = self.start_date + timedelta(days=day)
        if current_date.weekday() in [5, 6]:
            demand *= 1.2
        
        # Can't sell more than we have
        actual_sales = min(int(demand + 0.5), self.current_stock)
        return actual_sales

    def _calculate_returns(self, day: int) -> int:
        """Calculate expired bread (shelf life ~3 days simulated)."""
        # Simplified: return ~10-20% of old stock randomly
        if self.current_stock > 0 and random.random() < 0.3:
            return max(0, min(2, self.current_stock // 5))
        return 0

    def _get_observable_data(self, day: int) -> Dict:
        """Build observable data for AI operator."""
        current_date = self.start_date + timedelta(days=day)
        
        # Get editable future deliveries
        editable = []
        for future_day in range(day + 4, min(day + 20, self.simulation_days)):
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
            biweekly_rate = 12.0
        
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
        print("Bread Simulation - MLP Decision Engine")
        print(f"Duration: {self.simulation_days} days")
        print(f"Start: {self.start_date.strftime('%Y-%m-%d')}")
        print("=" * 60)
        
        for day in range(self.simulation_days):
            current_date = self.start_date + timedelta(days=day)
            
            # Process delivery if scheduled
            delivery = 0
            if current_date in self.delivery_schedule:
                delivery = self.delivery_schedule[current_date]
                self.current_stock += delivery
                self.total_delivered += delivery
            
            # Simulate sales
            sales = self._simulate_sales(day)
            self.current_stock -= sales
            self.total_sold += sales
            
            # Calculate returns
            returns = self._calculate_returns(day)
            self.current_stock -= returns
            self.total_returned += returns
            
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
            
            # AI decisions every 7 days after day 14
            if day >= 14 and day % 7 == 0:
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
                          f"Decision: {decisions}")
        
        # Final stats
        final_return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        
        results = {
            'total_delivered': self.total_delivered,
            'total_sold': self.total_sold,
            'total_returned': self.total_returned,
            'return_rate': final_return_rate,
            'final_stock': self.current_stock,
            'days': self.simulation_days
        }
        
        print("\n" + "=" * 60)
        print("SIMULATION COMPLETE")
        print("=" * 60)
        print(f"Total Delivered: {self.total_delivered} loaves")
        print(f"Total Sold: {self.total_sold} loaves")
        print(f"Total Returned: {self.total_returned} loaves")
        print(f"Return Rate: {final_return_rate:.1f}%")
        print(f"Target: 10-15%")
        print("=" * 60)
        
        return results

    def plot_results(self, save_path: str = None):
        """Plot simulation results."""
        if not self.daily_records:
            print("No data to plot")
            return
        
        fig, axes = plt.subplots(3, 1, figsize=(14, 10), sharex=True)
        
        dates = [r['date'] for r in self.daily_records]
        stocks = [r['stock'] for r in self.daily_records]
        sales = [r['sales'] for r in self.daily_records]
        returns = [r['returns'] for r in self.daily_records]
        
        # Stock levels
        axes[0].fill_between(dates, stocks, alpha=0.3, color='blue')
        axes[0].plot(dates, stocks, 'b-', linewidth=1)
        axes[0].set_ylabel('Stock Level')
        axes[0].set_title('Bread Inventory Simulation - MLP Decision Engine')
        axes[0].axhline(y=10, color='g', linestyle='--', alpha=0.5, label='Min Target')
        axes[0].axhline(y=20, color='r', linestyle='--', alpha=0.5, label='Max Target')
        axes[0].legend()
        
        # Sales
        axes[1].bar(dates, sales, alpha=0.7, color='green', width=1)
        axes[1].set_ylabel('Daily Sales')
        
        # Returns
        axes[2].bar(dates, returns, alpha=0.7, color='red', width=1)
        axes[2].set_ylabel('Daily Returns')
        axes[2].set_xlabel('Date')
        
        # Format x-axis
        for ax in axes:
            ax.xaxis.set_major_locator(mdates.MonthLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"Plot saved to: {save_path}")
        
        plt.show()


def main():
    """Run the MLP bread simulation."""
    import time
    
    print("\n" + "=" * 60)
    print("MLP BREAD SIMULATION")
    print("Using trained neural network for ordering decisions")
    print("=" * 60 + "\n")
    
    start_time = time.time()
    
    # Run 1-year simulation
    sim = BreadSimulator(
        simulation_days=365,
        start_date=datetime(2025, 1, 1)
    )
    
    results = sim.run(verbose=True)
    
    elapsed = time.time() - start_time
    print(f"\nSimulation completed in {elapsed:.2f} seconds")
    
    # Plot results
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    plot_path = f"bread_simulation_mlp_{timestamp}.png"
    sim.plot_results(save_path=plot_path)
    
    return results


if __name__ == "__main__":
    main()
