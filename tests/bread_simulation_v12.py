#!/usr/bin/env python3
"""
Bread Delivery Simulation v12
- 1-Year Simulation (365 days)
- BATCH-BASED AI: Evaluates every 2 weeks (not daily)
- Calculates actual loaves to adjust based on return percentage × delivered quantity
- Spreads adjustments over NEXT 2 weeks (1 change per week)
- True 2-week cooldown before next evaluation
"""

import math
import random
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, List, Optional, Tuple
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

ollama = None
QWEN_AVAILABLE = False
try:
    import ollama as _ollama

    ollama = _ollama
    QWEN_AVAILABLE = True
except ImportError:
    print("Warning: ollama not available, using rule-based AI fallback")


class BatchAIOperator:
    """
    Batch-based AI operator that evaluates every 2 weeks.

    Logic:
    1. Every 14 days, calculate return percentage for past 2 weeks
    2. Convert percentage to actual loaves: (return_rate - target) × delivered_qty
    3. Round to nearest 5 loaves
    4. Spread adjustment over NEXT 2 weeks (1 change per week)
    5. Wait full 2 weeks before next evaluation
    """

    def __init__(self, model='qwen2.5:7b-instruct'):
        self.model = model
        self.available = QWEN_AVAILABLE
        self.decision_history = []
        self.last_evaluation_day = 0
        self.evaluation_interval = 14  # Evaluate every 2 weeks
        self.target_return_rate = 8.0  # Target 8% returns (middle of 6-10%)
        self.min_delivery = 5  # Never go below 5 per delivery
        self.max_delivery = 15  # Cap at 15 per delivery

    def _snap_to_increment(self, qty: int, allow_negative: bool = False) -> int:
        """Round to nearest 5 loaves"""
        snapped = round(qty / 5) * 5
        if allow_negative:
            return snapped
        return max(0, snapped)

    def should_evaluate(self, current_day: int) -> bool:
        """Check if it's time for a 2-week evaluation"""
        if current_day < 14:
            return False
        days_since_last = current_day - self.last_evaluation_day
        return days_since_last >= self.evaluation_interval

    def get_batch_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """
        Make batch decisions every 2 weeks.

        Returns adjustments for the NEXT 2 weeks based on PAST 2 weeks performance.
        """
        current_day = observable_data.get('current_day', 0)

        if not self.should_evaluate(current_day):
            return [], "waiting for next evaluation period"

        self.last_evaluation_day = current_day

        biweekly_return_rate = observable_data.get('biweekly_return_rate', 0)
        biweekly_delivered = observable_data.get('biweekly_delivered', 0)
        editable_dates = observable_data.get('editable_dates', [])

        if biweekly_delivered == 0:
            return [], "no deliveries in past 2 weeks"

        deviation = biweekly_return_rate - self.target_return_rate

        # CRITICAL: 0% returns means severe undersupply - need aggressive increase
        # Standard formula doesn't capture "lost sales" from stockouts
        if biweekly_return_rate < 3:
            # Severely understocked - add 50% more loaves per delivery
            # If delivering 40/2wks (8 deliveries × 5), we need ~60 (8 × 7.5)
            increase_per_delivery = 5  # Add 5 to EACH delivery, not just one
            total_increase = increase_per_delivery * 8  # All 8 deliveries
            loaves_to_adjust = -total_increase  # Negative = increase
        elif biweekly_return_rate > 12:
            # Overstocked - reduce deliveries
            # Severity based on how far above target
            if biweekly_return_rate > 20:
                reduce_deliveries = 8  # Severe - reduce all 8 deliveries
            else:
                reduce_deliveries = 4  # Moderate - reduce 4 deliveries
            total_reduction = 5 * reduce_deliveries
            loaves_to_adjust = total_reduction  # Positive = reduce
        else:
            # Normal calculation for moderate deviation
            raw_adjustment = (deviation / 100) * biweekly_delivered
            loaves_to_adjust = self._snap_to_increment(int(raw_adjustment), allow_negative=True)

        if abs(loaves_to_adjust) < 5:
            return [], f"return rate {biweekly_return_rate:.1f}% is close to target {self.target_return_rate}% - no adjustment needed"

        decisions = []

        if loaves_to_adjust > 0:
            decisions, reason = self._spread_reduction(editable_dates, loaves_to_adjust, biweekly_return_rate)
        else:
            decisions, reason = self._spread_increase(editable_dates, abs(loaves_to_adjust), biweekly_return_rate)

        return decisions, reason

    def _spread_reduction(self, editable: List, total_reduction: int, return_rate: float) -> Tuple[List[Dict], str]:
        """
        Spread reduction over next 2 weeks across ALL delivery dates.
        SYMMETRIC with _spread_increase: reduce ALL deliveries when oversupplied.
        """
        decisions = []

        if not editable:
            return decisions, "no editable dates available"

        remaining = total_reduction

        # Reduce ALL deliveries in the 2-week window (symmetric with increase)
        for date, current_qty in editable:
            if remaining <= 0:
                break

            room = current_qty - self.min_delivery
            reduction = min(5, remaining, room)

            if reduction > 0:
                new_qty = self._snap_to_increment(current_qty - reduction)
                if new_qty < current_qty:
                    decisions.append({'date': date, 'new_qty': new_qty})
                    remaining -= (current_qty - new_qty)

        if decisions:
            reason = f"OVERSUPPLY: return rate {return_rate:.1f}% → reducing -5 from {len(decisions)} deliveries"
        else:
            reason = f"return rate {return_rate:.1f}% high but deliveries already at minimum"

        return decisions, reason

    def _spread_increase(self, editable: List, total_increase: int, return_rate: float) -> Tuple[List[Dict], str]:
        """
        Spread increase over next 2 weeks across ALL delivery dates.
        When severely understocked (return < 3%), increase ALL deliveries by 5.
        """
        decisions = []

        if not editable:
            return decisions, "no editable dates available"

        remaining = total_increase

        # For severe undersupply, increase ALL deliveries in the 2-week window
        for date, current_qty in editable:
            if remaining <= 0:
                break

            room = self.max_delivery - current_qty
            increase = min(5, remaining, room)

            if increase > 0:
                new_qty = self._snap_to_increment(current_qty + increase)
                if new_qty > current_qty:
                    decisions.append({'date': date, 'new_qty': new_qty})
                    remaining -= (new_qty - current_qty)

        if decisions:
            reason = f"UNDERSUPPLY: return rate {return_rate:.1f}% → adding +5 to {len(decisions)} deliveries"
        else:
            reason = f"return rate {return_rate:.1f}% low but deliveries already at maximum"

        return decisions, reason


class BreadSimulatorV12:
    """Bread simulation with batch-based AI (evaluates every 2 weeks)"""

    def __init__(self, total_days=365, use_qwen=True):
        self.total_days = total_days
        self.inventory = []
        self.scheduled_deliveries = {}
        self.current_date = datetime(2026, 1, 26)
        self.start_date = self.current_date

        self.stats = {
            'total_delivered': 0,
            'total_sold': 0,
            'total_returned': 0,
            'daily_stats': [],
            'return_observations': [],
            'zero_stock_days': [],
        }

        self.biweekly_stats = {
            'delivered': 0,
            'returned': 0,
            'period_start_day': 0,
        }

        self.sales_trend = self._generate_sales_trend()

        self.ai_operator = BatchAIOperator()
        self.ai_decisions = []

        self._schedule_initial_deliveries(weeks=60)

    def _generate_sales_trend(self):
        """Generate hidden sales trend (sine wave + noise)"""
        trend = []
        for day in range(self.total_days + 30):
            base = 4.5

            seasonal = 2.5 * math.sin(2 * math.pi * day / 365)

            monthly = 1.0 * math.sin(2 * math.pi * day / 28)

            weekly = 0.5 * math.sin(2 * math.pi * day / 7)

            noise = random.gauss(0, 0.8)

            daily_sales = max(1, base + seasonal + monthly + weekly + noise)
            trend.append(daily_sales)

        return trend

    def _is_delivery_day(self, date):
        """Check if date is Mon, Tue, Thu, or Fri"""
        return date.weekday() in [0, 1, 3, 4]  # Mon=0, Tue=1, Thu=3, Fri=4

    def _schedule_initial_deliveries(self, weeks=60):
        """Schedule 10 loaves per delivery day for initial weeks (was 5, caused early stockouts)"""
        current = self.current_date
        for _ in range(weeks * 7):
            if self._is_delivery_day(current):
                self.scheduled_deliveries[current] = 10  # Start at 10, not 5
            current += timedelta(days=1)

    def _get_upcoming_delivery_dates(self, count=15):
        """Get next N scheduled delivery dates"""
        dates = sorted([d for d in self.scheduled_deliveries.keys()
                        if d > self.current_date])
        return dates[:count]

    def _get_editable_dates(self):
        """Get delivery dates that can still be modified (4+ days out)"""
        min_date = self.current_date + timedelta(days=3)
        return [(d, self.scheduled_deliveries[d])
                for d in sorted(self.scheduled_deliveries.keys())
                if d > min_date][:14]

    def get_current_stock(self):
        """Count non-expired bread in inventory"""
        return len([b for b in self.inventory if b['expiry'] > self.current_date])

    def deliver_bread(self):
        """Process today's delivery if scheduled"""
        if self.current_date in self.scheduled_deliveries:
            qty = self.scheduled_deliveries[self.current_date]

            if qty > 0:
                for _ in range(qty):
                    self.inventory.append({
                        'delivered': self.current_date,
                        'expiry': self.current_date + timedelta(days=12)
                    })
                self.stats['total_delivered'] += qty
                self.biweekly_stats['delivered'] += qty
                return qty
        return 0

    def process_daily_sales(self):
        """Sell bread based on hidden trend (FIFO)"""
        day_index = (self.current_date - self.start_date).days
        expected_sales = self.sales_trend[day_index]

        actual_sales = max(0, int(round(expected_sales + random.gauss(0, 0.5))))

        available = [b for b in self.inventory if b['expiry'] > self.current_date]
        available.sort(key=lambda x: x['delivered'])

        sold = 0
        for _ in range(min(actual_sales, len(available))):
            bread = available.pop(0)
            self.inventory.remove(bread)
            sold += 1

        self.stats['total_sold'] += sold

        if self.get_current_stock() == 0:
            self.stats['zero_stock_days'].append(self.current_date)

        return sold

    def check_expiry(self):
        """Remove and count expired bread"""
        expired = [b for b in self.inventory if b['expiry'] <= self.current_date]

        for bread in expired:
            self.inventory.remove(bread)

        if expired:
            self.stats['total_returned'] += len(expired)
            self.biweekly_stats['returned'] += len(expired)

            self.stats['return_observations'].append({
                'date': self.current_date,
                'returned': len(expired),
                'delivered_date': expired[0]['delivered'],
            })

        return len(expired)

    def _get_biweekly_return_rate(self) -> float:
        """Calculate return rate for the past 2 weeks"""
        if self.biweekly_stats['delivered'] == 0:
            return 0.0
        return (self.biweekly_stats['returned'] / self.biweekly_stats['delivered']) * 100

    def _reset_biweekly_stats(self, current_day: int):
        """Reset biweekly stats after evaluation"""
        self.biweekly_stats = {
            'delivered': 0,
            'returned': 0,
            'period_start_day': current_day,
        }

    def get_ai_observable_data(self, current_day: int):
        """Prepare data for AI operator"""
        return {
            'current_day': current_day,
            'current_stock': self.get_current_stock(),
            'biweekly_return_rate': self._get_biweekly_return_rate(),
            'biweekly_delivered': self.biweekly_stats['delivered'],
            'biweekly_returned': self.biweekly_stats['returned'],
            'editable_dates': self._get_editable_dates(),
            'upcoming_deliveries': self._get_upcoming_delivery_dates(10),
        }

    def apply_ai_decisions(self, decisions: List[Dict], reason: str, current_day: int):
        """Apply AI decisions to scheduled deliveries"""
        for decision in decisions:
            date = decision['date']
            new_qty = decision['new_qty']

            if date in self.scheduled_deliveries:
                old_qty = self.scheduled_deliveries[date]
                self.scheduled_deliveries[date] = new_qty

                self.ai_decisions.append({
                    'day': current_day,
                    'date': date.strftime('%b %d'),
                    'old_qty': old_qty,
                    'new_qty': new_qty,
                    'reason': reason[:50] + '...' if len(reason) > 50 else reason
                })

    def record_daily_stats(self):
        """Record daily statistics"""
        self.stats['daily_stats'].append({
            'date': self.current_date,
            'stock': self.get_current_stock(),
            'sold': self.stats['total_sold'],
            'delivered': self.stats['total_delivered'],
            'returned': self.stats['total_returned'],
        })

    def run_simulation(self, verbose=True):
        """Run the full simulation"""
        if verbose:
            print("\nStarting 1-Year Bread Simulation with Batch AI Operator...")
            print("AI evaluates every 2 weeks (not daily)\n")
            print("=" * 70)
            print("   BREAD SIMULATION v12 - BATCH-BASED AI (2-WEEK CYCLES)")
            print("=" * 70)
            print(f"Duration: {self.total_days} days (12 months)")
            print(f"AI Evaluation: Every 14 days")
            print(f"Target Return Rate: 8%")
            print(f"Sales trend: HIDDEN (fluctuating seasonal pattern)")
            print("=" * 70)

        current_month = -1
        monthly_delivered = 0
        monthly_sold = 0
        monthly_returned = 0

        for day in range(self.total_days):
            month = self.current_date.month

            if month != current_month:
                if current_month != -1 and verbose:
                    return_rate = (monthly_returned / monthly_delivered * 100) if monthly_delivered > 0 else 0
                    print(f"\n--- Month {current_month - 1} ({self.current_date.strftime('%b %Y')}) ---")
                    print(f"Stock: {self.get_current_stock()} | Delivered: {monthly_delivered} | "
                          f"Sold: {monthly_sold} | Returned: {monthly_returned} | Return Rate: {return_rate:.1f}%")

                current_month = month
                monthly_delivered = 0
                monthly_sold = 0
                monthly_returned = 0

            delivered = self.deliver_bread()
            monthly_delivered += delivered

            sold = self.process_daily_sales()
            monthly_sold += sold

            returned = self.check_expiry()
            monthly_returned += returned

            if returned > 0 and verbose:
                print(f"\nDay {day + 1} ({self.current_date.strftime('%b %d')}): EXPIRY - {returned} returned")

            observable_data = self.get_ai_observable_data(day)
            decisions, reason = self.ai_operator.get_batch_decisions(observable_data)

            if decisions:
                self.apply_ai_decisions(decisions, reason, day)
                self._reset_biweekly_stats(day)

                if verbose:
                    print(f"  [2-WEEK EVALUATION] {reason}")
                    for d in decisions:
                        print(f"      {d['date'].strftime('%Y-%m-%d')} -> {d['new_qty']} loaves")

            self.record_daily_stats()

            self.current_date += timedelta(days=1)

        if verbose:
            self.final_report()
            self.generate_graphs()

    def final_report(self):
        """Print final simulation report"""
        print("\n" + "=" * 70)
        print("   FINAL SIMULATION REPORT - 1 YEAR (v12 BATCH AI)")
        print("=" * 70)

        print(f"Days Simulated: {self.total_days}")
        print(f"Total Delivered: {self.stats['total_delivered']}")
        print(f"Total Sold: {self.stats['total_sold']}")
        print(f"Total Returned: {self.stats['total_returned']}")

        return_rate = (self.stats['total_returned'] / self.stats['total_delivered'] * 100) if self.stats[
                                                                                                  'total_delivered'] > 0 else 0
        sell_through = (self.stats['total_sold'] / self.stats['total_delivered'] * 100) if self.stats[
                                                                                               'total_delivered'] > 0 else 0

        print(f"\nFinal Return Rate: {return_rate:.1f}%")
        print(f"Sell-Through Rate: {sell_through:.1f}%")

        print("\n" + "-" * 40)
        print("AI PERFORMANCE GRADE:")
        print("-" * 40)

        if return_rate <= 5:
            grade = "A+ (Excellent)"
            comment = "Return rate very low - may have stockout risk"
        elif return_rate <= 10:
            grade = "A+ (Perfect)"
            comment = "PERFECT! Optimal balance between availability and waste."
        elif return_rate <= 15:
            grade = "B (Good)"
            comment = "Good performance, minor room for improvement."
        elif return_rate <= 20:
            grade = "C (Needs Work)"
            comment = "Moderate waste - ordering too aggressively."
        else:
            grade = "D (Poor)"
            comment = "High waste - significant over-ordering."

        print(f"Grade: {grade}")
        print(f"Comment: {comment}")

        increases = sum(1 for d in self.ai_decisions if d['new_qty'] > d['old_qty'])
        decreases = sum(1 for d in self.ai_decisions if d['new_qty'] < d['old_qty'])

        print(f"\nAI Evaluations Made: {len(self.ai_decisions)}")
        print(f"  - Increases: {increases}")
        print(f"  - Decreases: {decreases}")

        print("\n" + "-" * 40)
        print("ZERO-STOCK DAYS (Empty Shelves):")
        print("-" * 40)

        zero_days = len(self.stats['zero_stock_days'])
        print(f"Total Days with Empty Shelves: {zero_days}")
        print(f"Percentage of Days: {zero_days / self.total_days * 100:.1f}%")

        if zero_days > 0:
            print("\nDays with Zero Stock:")
            for i, date in enumerate(self.stats['zero_stock_days'][:20]):
                day_num = (date - self.start_date).days + 1
                print(f"  Day {day_num} ({date.strftime('%b %d, %A')})")
            if zero_days > 20:
                print(f"  ... and {zero_days - 20} more days")

        print("\nLast 10 AI Decisions:")
        for decision in self.ai_decisions[-10:]:
            print(
                f"  Day {decision['day']}: {decision['date']} {decision['old_qty']} -> {decision['new_qty']} ({decision['reason']})")

    def generate_graphs(self):
        """Generate visualization graphs"""
        fig, axes = plt.subplots(4, 1, figsize=(14, 16))
        fig.suptitle('bread_simulation_v12_batch_ai.png', fontsize=12)

        dates = [s['date'] for s in self.stats['daily_stats']]
        stocks = [s['stock'] for s in self.stats['daily_stats']]

        ax1 = axes[0]
        ax1.fill_between(dates, stocks, alpha=0.3, color='blue')
        ax1.plot(dates, stocks, 'b-', linewidth=1, label='Current Stock')
        ax1.axhline(y=30, color='orange', linestyle='--', alpha=0.7, label='Low Stock Warning')
        ax1.axhline(y=60, color='red', linestyle='--', alpha=0.7, label='Overstock Warning')
        ax1.set_ylabel('Stock Level')
        ax1.set_title('Daily Stock Levels')
        ax1.legend(loc='upper right')
        ax1.set_xlim(dates[0], dates[-1])

        ax2 = axes[1]
        sales_data = self.sales_trend[:self.total_days]
        ax2.bar(dates, sales_data, alpha=0.5, color='green', width=1, label='Daily Sales')

        window = 14
        moving_avg = []
        for i in range(len(sales_data)):
            start = max(0, i - window + 1)
            moving_avg.append(sum(sales_data[start:i + 1]) / (i - start + 1))
        ax2.plot(dates, moving_avg, 'darkgreen', linewidth=2, label='14-day Moving Avg')

        ax2.set_ylabel('Units Sold')
        ax2.set_title('Hidden Sales Trend (Revealed Post-Simulation)')
        ax2.legend(loc='upper right')
        ax2.set_xlim(dates[0], dates[-1])

        ax3 = axes[2]
        cumulative_returned = 0
        cumulative_delivered = 0
        return_rates = []

        for s in self.stats['daily_stats']:
            if s['delivered'] > cumulative_delivered:
                cumulative_delivered = s['delivered']
            if s['returned'] > cumulative_returned:
                cumulative_returned = s['returned']

            rate = (cumulative_returned / cumulative_delivered * 100) if cumulative_delivered > 0 else 0
            return_rates.append(rate)

        ax3.plot(dates, return_rates, 'r-', linewidth=1.5, label='Cumulative Return Rate')
        ax3.axhline(y=5, color='green', linestyle='--', alpha=0.7, label='Target Min (5%)')
        ax3.axhline(y=10, color='green', linestyle='--', alpha=0.7, label='Target Max (10%)')
        ax3.fill_between(dates, 5, 10, alpha=0.2, color='green', label='Optimal Zone')
        ax3.set_ylabel('Return Rate (%)')
        ax3.set_title('Return Rate Over Time (Target: 5-10%)')
        ax3.legend(loc='upper right')
        ax3.set_xlim(dates[0], dates[-1])
        ax3.set_ylim(0, 30)

        ax4 = axes[3]
        delivery_dates = []
        delivery_qtys = []
        return_dates = []
        return_qtys = []

        for date, qty in self.scheduled_deliveries.items():
            if date >= self.start_date and date <= self.start_date + timedelta(days=self.total_days):
                delivery_dates.append(date)
                delivery_qtys.append(qty)

        for obs in self.stats['return_observations']:
            return_dates.append(obs['date'])
            return_qtys.append(obs['returned'])

        ax4.bar(delivery_dates, delivery_qtys, alpha=0.7, color='blue', width=1, label='Deliveries')
        ax4.bar(return_dates, [-r for r in return_qtys], alpha=0.7, color='red', width=1, label='Returns')
        ax4.set_ylabel('Units')
        ax4.set_title('Deliveries vs Returns')
        ax4.legend(loc='upper right')
        ax4.set_xlim(dates[0], dates[-1])

        for ax in axes:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
            ax.xaxis.set_major_locator(mdates.MonthLocator())

        plt.tight_layout()

        filename = f"bread_simulation_v12_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        plt.savefig(filename, dpi=150, bbox_inches='tight')
        print(f"\nGraph saved: {filename}")

        plt.show()


if __name__ == "__main__":
    sim = BreadSimulatorV12(total_days=365, use_qwen=True)
    sim.run_simulation(verbose=True)
