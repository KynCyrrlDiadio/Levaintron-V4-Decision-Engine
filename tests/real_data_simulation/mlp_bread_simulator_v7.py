#!/usr/bin/env python3
"""
Bread Delivery Simulation v4 - REAL Seasonal Data Edition
- Uses ACTUAL sales data from daily_forecast / seasonal_pattern tables in PostgreSQL
- MLP does NOT see the seasonal data - it only sees returns rate and current stock
- MLP adjusts orders based on return rate tracking (learning from outcomes)
- Goal: minimize returns while keeping inventory available (minimize zero-stock days)

Key difference from v3:
  - v3 used a fake sine wave for demand
  - v4 uses YOUR real store data (SKU 500101 at store 70012004)
  - Daily demand pulled from daily_forecast table with day-of-week variation
  - Random noise added for realism but centered on real averages

Usage:
    python -m ai_orchestrator.mlp_bread_simulator_v4
    python -m ai_orchestrator.mlp_bread_simulator_v4 --days 730 --start 2025-01-01
    python -m ai_orchestrator.mlp_bread_simulator_v4 --days 365 --start 2025-05-01 --show
"""

import argparse
import math
import os
import random
import sys
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, List, Tuple
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import psycopg2

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo")

try:
    from Application_env.ai_orchestrator.mlp_decision_tools import get_mlp_engine
    _engine = get_mlp_engine()
    MLP_AVAILABLE = _engine.model is not None
    if MLP_AVAILABLE:
        print("MLP Engine loaded successfully!")
    else:
        print("MLP model not found, using rule-based fallback")
except ImportError as e:
    print(f"MLP not available ({e}), using rule-based fallback")
    MLP_AVAILABLE = False
    _engine = None


def load_real_seasonal_data(sku='500101', store_id='70012004'):
    """Load real seasonal data from PostgreSQL daily_forecast table."""
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        SELECT forecast_date, expected_sales, day_of_week, month, confidence
        FROM daily_forecast
        WHERE sku = %s AND store_id = %s
        ORDER BY forecast_date
    """, (sku, store_id))
    rows = cur.fetchall()

    if not rows:
        cur.execute("""
            SELECT month, day_of_week, expected_daily, confidence
            FROM seasonal_pattern
            WHERE sku = %s AND store_id = %s
        """, (sku, store_id))
        pattern_rows = cur.fetchall()
        cur.close()
        conn.close()

        if not pattern_rows:
            print("  ERROR: No seasonal data found in daily_forecast or seasonal_pattern!")
            return None

        print(f"  Loaded {len(pattern_rows)} seasonal_pattern entries (will generate daily from pattern)")
        pattern = {}
        for r in pattern_rows:
            pattern[(r[0], r[1])] = {'expected': float(r[2]), 'confidence': r[3]}
        return {'type': 'pattern', 'data': pattern}

    forecast = {}
    for r in rows:
        forecast[r[0]] = {
            'expected': float(r[1]),
            'dow': r[2],
            'month': r[3],
            'confidence': r[4]
        }

    print(f"  Loaded {len(rows)} daily forecast entries ({rows[0][0]} to {rows[-1][0]})")
    cur.close()
    conn.close()
    return {'type': 'forecast', 'data': forecast}


def get_expected_sales(seasonal_data, current_date):
    """Get expected sales for a specific date from real data."""
    if seasonal_data['type'] == 'forecast':
        d = current_date.date() if isinstance(current_date, datetime) else current_date
        entry = seasonal_data['data'].get(d)
        if entry:
            return entry['expected']
        dow = current_date.strftime('%a')
        month = current_date.month
        key_pattern = (month, dow)
        for k, v in seasonal_data['data'].items():
            if hasattr(k, 'month') and k.month == month and current_date.strftime('%a') == v.get('dow', ''):
                return v['expected']
        return 5.8

    elif seasonal_data['type'] == 'pattern':
        dow = current_date.strftime('%a')
        month = current_date.month
        entry = seasonal_data['data'].get((month, dow))
        if entry:
            return entry['expected']
        return 5.8

    return 5.8


class MLPBreadOperator:
    """
    MLP-driven operator that does NOT see seasonal data.
    It sees: current_stock, day_of_week, hour, estimated_sales_rate, weather, holiday.
    The trained MLP outputs one of [0, 5, 10, 20] loaves.
    Only minimal safety overrides on top of MLP output.
    """

    ORDER_CLASSES = [0, 5, 10, 20]

    def __init__(self):
        self.available = MLP_AVAILABLE
        self.engine = _engine
        self.decision_history = []
        self.modified_dates = set()
        self.consecutive_stockout_days = 0

    def _mlp_predict(self, current_stock, estimated_sales_rate, current_date):
        """Run trained MLP inference with properly normalized features."""
        features = [
            current_stock / 50.0,
            current_date.weekday() / 6.0,
            current_date.hour / 23.0 if hasattr(current_date, 'hour') else 10.0 / 23.0,
            estimated_sales_rate / 6.0,
            0.7,
            0.0,
        ]
        result = self.engine.predict(features)
        return result['decision'], result['confidence']

    def _fallback_decision(self, current_stock, estimated_sales_rate):
        """Rule-based fallback when MLP model is not loaded."""
        days_inv = current_stock / max(0.5, estimated_sales_rate)
        if current_stock < 3 or days_inv < 2:
            return 20, 0.9
        if days_inv > 8 or current_stock > 25:
            return 0, 0.8
        if days_inv < 4 or current_stock < 8:
            return 10, 0.7
        return 5, 0.6

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """MLP decisions based on stock level and estimated demand."""

        current_stock = observable_data.get('current_stock', 15)
        biweekly_rate = observable_data.get('biweekly_return_rate', 12)
        editable_dates = observable_data.get('editable_dates', [])
        current_date_str = observable_data.get('current_date', '2025-01-01')
        current_date = datetime.strptime(current_date_str, '%Y-%m-%d')

        if current_stock == 0:
            self.consecutive_stockout_days += 1
        elif current_stock < 3:
            self.consecutive_stockout_days = max(1, self.consecutive_stockout_days)
        else:
            self.consecutive_stockout_days = 0

        if biweekly_rate > 15:
            estimated_sales_rate = max(1.0, 3.0 - (biweekly_rate / 10.0))
        elif biweekly_rate > 5:
            estimated_sales_rate = 3.5
        else:
            estimated_sales_rate = max(2.0, 4.5 - (biweekly_rate / 5.0))

        if self.available and self.engine and self.engine.model is not None:
            mlp_decision, confidence = self._mlp_predict(current_stock, estimated_sales_rate, current_date)
            reason = f"MLP: ORDER {mlp_decision} ({confidence:.0%})"
        else:
            mlp_decision, confidence = self._fallback_decision(current_stock, estimated_sales_rate)
            reason = f"Fallback: ORDER {mlp_decision}"

        target_qty = mlp_decision

        if current_stock < 3 and target_qty < 20:
            target_qty = 20
            reason += f" [escalated: critical stock={current_stock}]"
        elif current_stock < 7 and target_qty < 10:
            target_qty = 10
            reason += f" [escalated: low stock={current_stock}]"

        if biweekly_rate > 25 and target_qty > 0:
            target_qty = max(0, target_qty - 5)
            reason += f" [reduced: high returns {biweekly_rate:.0f}%]"

        critical_stockout = self.consecutive_stockout_days > 2
        if critical_stockout:
            target_qty = max(target_qty, 20)
            reason = f"STOCKOUT EMERGENCY (day {self.consecutive_stockout_days})"
            self.modified_dates.clear()

        decisions = []
        changes_made = 0
        max_changes = 4 if critical_stockout else 3

        for date_info in editable_dates[:7]:
            if changes_made >= max_changes:
                break
            if isinstance(date_info, (list, tuple)):
                date, current_qty = date_info[0], date_info[1]
            else:
                continue

            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)

            if date_str in self.modified_dates and not critical_stockout:
                continue

            if target_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': target_qty})
                self.modified_dates.add(date_str)
                changes_made += 1

        reasoning = (f"{reason}. Returns: {biweekly_rate:.1f}%, Stock: {current_stock}")
        return decisions, reasoning


class BreadSimulatorV4:
    """
    Bread simulation using REAL seasonal data from PostgreSQL.
    The hidden demand comes from your actual store sales patterns.
    MLP only sees stock levels and return rates - never the seasonal data directly.
    """

    SHELF_LIFE_DAYS = 12

    def __init__(self, simulation_days=365, start_date=None, sku='500101', store_id='70012004'):
        self.simulation_days = simulation_days
        self.start_date = start_date or datetime(2025, 1, 1)
        self.sku = sku
        self.store_id = store_id

        self.current_stock = 15
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        self.total_demand = 0
        self.total_lost_sales = 0

        self.bread_batches = [{'qty': 15, 'age': 2}]

        self.daily_records = []
        self.return_observations = []
        self.stockout_days = 0

        self.delivery_schedule = {}

        self.operator = MLPBreadOperator()

        print("  Loading real seasonal data from PostgreSQL...")
        self.seasonal_data = load_real_seasonal_data(sku, store_id)
        if not self.seasonal_data:
            print("  FATAL: Cannot run simulation without seasonal data!")
            sys.exit(1)

        self._generate_initial_schedule()

    def _add_batch(self, qty):
        if qty > 0:
            self.bread_batches.append({'qty': qty, 'age': 0})

    def _age_batches(self):
        for batch in self.bread_batches:
            batch['age'] += 1

    def _sell_fifo(self, demand):
        sold = 0
        remaining = demand
        while remaining > 0 and self.bread_batches:
            oldest = self.bread_batches[0]
            if oldest['qty'] <= remaining:
                sold += oldest['qty']
                remaining -= oldest['qty']
                self.bread_batches.pop(0)
            else:
                oldest['qty'] -= remaining
                sold += remaining
                remaining = 0
        return sold

    def _expire_old_batches(self):
        expired = 0
        fresh = []
        for batch in self.bread_batches:
            if batch['age'] >= self.SHELF_LIFE_DAYS:
                expired += batch['qty']
            else:
                fresh.append(batch)
        self.bread_batches = fresh
        return expired

    def _get_total_stock(self):
        return sum(b['qty'] for b in self.bread_batches)

    def _sync_stock(self):
        self.current_stock = self._get_total_stock()

    def _generate_initial_schedule(self):
        """
        Generate delivery schedule matching real HUB constraints.
        Deliveries: Mon, Tue, Thu, Fri only (no Wed, no weekends).
        Standing order of 5 per delivery = 20/week baseline.
        MLP must bump to 10 where needed to meet ~40/week demand.
        """
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            weekday = date.weekday()
            if weekday in [0, 1, 3, 4]:  # Mon, Tue, Thu, Fri
                self.delivery_schedule[date] = 5

    def _simulate_sales(self, day):
        """
        Simulate daily sales using REAL seasonal data + random noise.
        This is the 'hidden' demand the MLP cannot see directly.
        Demand exists even during stockouts (lost sales are tracked).
        """
        self._sync_stock()
        current_date = self.start_date + timedelta(days=day)
        expected = get_expected_sales(self.seasonal_data, current_date)

        noise = random.gauss(0, 1.0)
        demand = max(1, round(expected + noise))

        self.total_demand += demand

        if self.current_stock <= 0:
            self.total_lost_sales += demand
            return 0, demand

        actual_sales = self._sell_fifo(demand)
        lost = demand - actual_sales
        self.total_lost_sales += lost
        self._sync_stock()
        return actual_sales, demand

    def _calculate_returns(self, day):
        self._age_batches()
        expired = self._expire_old_batches()
        self._sync_stock()
        return expired

    def _get_observable_data(self, day):
        """Build what the MLP can see - NO seasonal data, only returns and stock."""
        current_date = self.start_date + timedelta(days=day)

        editable = []
        for future_day in range(day + 4, min(day + 25, self.simulation_days + 30)):
            future_date = self.start_date + timedelta(days=future_day)
            if future_date in self.delivery_schedule:
                editable.append((future_date, self.delivery_schedule[future_date]))

        recent = self.return_observations[-14:] if self.return_observations else []
        if recent:
            total_ret = sum(r.get('returned', 0) for r in recent)
            total_del = sum(r.get('delivered', 5) for r in recent)
            biweekly_rate = (total_ret / max(1, total_del)) * 100
        else:
            biweekly_rate = 10.0

        if self.total_delivered > 0:
            avg_return_rate = (self.total_returned / self.total_delivered) * 100
        else:
            avg_return_rate = 0

        return {
            'current_stock': self.current_stock,
            'current_day': day,
            'current_date': current_date.strftime('%Y-%m-%d'),
            'biweekly_return_rate': biweekly_rate,
            'avg_return_rate': avg_return_rate,
            'editable_dates': editable,
            'return_observations': self.return_observations[-20:]
        }

    def run(self, verbose=True):
        """Run the simulation."""
        print("\n" + "=" * 65)
        print("  BREAD SIMULATION v4 - REAL SEASONAL DATA")
        print("=" * 65)
        print(f"  Duration:  {self.simulation_days} days")
        print(f"  Start:     {self.start_date.strftime('%Y-%m-%d')}")
        print(f"  SKU:       {self.sku}")
        print(f"  Store:     {self.store_id}")
        print(f"  MLP sees:  Stock level + Return rate ONLY (no seasonal data)")
        print(f"  Demand:    Real store data from daily_forecast table")
        print("=" * 65)

        for day in range(self.simulation_days):
            current_date = self.start_date + timedelta(days=day)

            delivery = 0
            if current_date in self.delivery_schedule:
                delivery = self.delivery_schedule[current_date]
                self._add_batch(delivery)
                self.total_delivered += delivery
                self._sync_stock()

            sales, demand = self._simulate_sales(day)
            self.total_sold += sales

            returns = self._calculate_returns(day)
            self.total_returned += returns

            self._sync_stock()

            if self.current_stock == 0:
                self.stockout_days += 1

            self.daily_records.append({
                'day': day,
                'date': current_date,
                'delivery': delivery,
                'sales': sales,
                'demand': demand,
                'returns': returns,
                'stock': self.current_stock
            })

            if delivery > 0 or returns > 0:
                self.return_observations.append({
                    'date': current_date.strftime('%Y-%m-%d'),
                    'delivered': delivery,
                    'returned': returns
                })

            if day >= 7 and day % 7 == 0:
                observable = self._get_observable_data(day)
                decisions, reasoning = self.operator.get_decisions(observable)

                for decision in decisions:
                    date_str = decision['date']
                    new_qty = decision['new_qty']
                    for future_date in self.delivery_schedule:
                        if future_date.strftime('%Y-%m-%d') == date_str:
                            self.delivery_schedule[future_date] = new_qty
                            break

                if verbose and decisions:
                    month_str = current_date.strftime('%b')
                    print(f"  Day {day:3d} ({month_str}) | Stock: {self.current_stock:2d} | "
                          f"Returns: {observable['biweekly_return_rate']:5.1f}% | "
                          f"Changes: {len(decisions)} | {reasoning}")

        return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100
        fill_rate = (self.total_sold / max(1, self.total_demand)) * 100

        results = {
            'total_delivered': self.total_delivered,
            'total_sold': self.total_sold,
            'total_returned': self.total_returned,
            'total_demand': self.total_demand,
            'total_lost_sales': self.total_lost_sales,
            'return_rate': return_rate,
            'fill_rate': fill_rate,
            'final_stock': self.current_stock,
            'stockout_days': self.stockout_days,
            'stockout_pct': stockout_pct,
            'days': self.simulation_days
        }

        print("\n" + "=" * 65)
        print("  SIMULATION RESULTS")
        print("=" * 65)
        print(f"  Total Delivered:    {self.total_delivered} loaves")
        print(f"  Total Sold:         {self.total_sold} loaves")
        print(f"  Total Demand:       {self.total_demand} loaves (what customers wanted)")
        print(f"  Total Returned:     {self.total_returned} loaves (expired unsold)")
        print(f"  Lost Sales:         {self.total_lost_sales} loaves (stockout missed sales)")
        print(f"  Return Rate:        {return_rate:.1f}% (Target: <5%)")
        print(f"  Fill Rate:          {fill_rate:.1f}% (Target: >95%)")
        print(f"  Stockout Days:      {self.stockout_days} of {self.simulation_days} ({stockout_pct:.1f}%)")
        print(f"  Final Stock:        {self.current_stock} loaves")
        print("=" * 65)

        if return_rate <= 3 and stockout_pct < 3:
            grade = "A+ EXCELLENT"
        elif return_rate <= 5 and stockout_pct < 5:
            grade = "A  GREAT"
        elif return_rate <= 8 and stockout_pct < 8:
            grade = "B  GOOD"
        elif return_rate <= 12:
            grade = "C  ACCEPTABLE"
        else:
            grade = "D  NEEDS IMPROVEMENT"

        print(f"  Grade: {grade}")

        if stockout_pct > 10:
            print(f"  WARNING: {stockout_pct:.1f}% stockout days!")
        if return_rate > 10:
            print(f"  WARNING: {return_rate:.1f}% return rate - over-ordering!")
        print("=" * 65)

        return results

    def plot_results(self, save_path=None, show=False):
        """Plot simulation results - 5 panels with real data context."""
        if not self.daily_records:
            print("No data to plot")
            return

        fig, axes = plt.subplots(5, 1, figsize=(18, 20), sharex=True)
        fig.suptitle(
            f'Bread Inventory Simulation v4 - REAL Seasonal Data\n'
            f'SKU {self.sku} | Store {self.store_id} | '
            f'{self.start_date.strftime("%b %Y")} - '
            f'{(self.start_date + timedelta(days=self.simulation_days)).strftime("%b %Y")} | '
            f'{self.simulation_days} days',
            fontsize=14, fontweight='bold'
        )

        dates = [r['date'] for r in self.daily_records]
        stocks = [r['stock'] for r in self.daily_records]
        sales = [r['sales'] for r in self.daily_records]
        demands = [r['demand'] for r in self.daily_records]
        returns = [r['returns'] for r in self.daily_records]
        deliveries = [r['delivery'] for r in self.daily_records]

        return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100

        ax = axes[0]
        expected_sales = []
        for r in self.daily_records:
            exp = get_expected_sales(self.seasonal_data, r['date'])
            expected_sales.append(exp)
        ax.plot(dates, expected_sales, 'r-', linewidth=2, label='Expected (from seasonal data)', alpha=0.8)
        ax.bar(dates, demands, alpha=0.4, color='blue', width=1, label='Actual Demand (with noise)')
        ax.set_ylabel('Pieces/Day')
        ax.set_title('Real Seasonal Demand Pattern (from your store data)')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[1]
        def delivery_color(d):
            if d == 0: return '#808080'
            if d == 5: return '#FF8C00'
            if d == 10: return '#9932CC'
            if d == 20: return '#DC143C'
            return '#4A90D9'
        colors = [delivery_color(d) for d in deliveries]
        ax.bar(dates, deliveries, alpha=0.8, color=colors, width=1, edgecolor='none')
        ax.set_ylabel('Loaves')
        ax.set_title('MLP Ordering Decisions (0=gray, 5=orange, 10=purple, 20=red)')
        ax.set_yticks([0, 5, 10, 20])
        ax.grid(axis='y', alpha=0.3)

        ax = axes[2]
        ax.fill_between(dates, stocks, alpha=0.3, color='blue')
        ax.plot(dates, stocks, 'b-', linewidth=1)
        ax.axhline(y=7, color='red', linestyle='--', alpha=0.5, label='Min Target (7)')
        ax.axhline(y=15, color='orange', linestyle='--', alpha=0.5, label='Max Target (15)')
        stockout_dates = [r['date'] for r in self.daily_records if r['stock'] == 0]
        if stockout_dates:
            ax.scatter(stockout_dates, [0]*len(stockout_dates), color='red', s=20, zorder=5, label=f'Stockouts ({len(stockout_dates)}d)')
        ax.set_ylabel('Loaves')
        ax.set_title(f'Inventory Level (Target: 7-15) | Stockout: {stockout_pct:.1f}%')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[3]
        ax.bar(dates, sales, alpha=0.7, color='green', width=1, label=f'Sold ({self.total_sold})')
        ax.set_ylabel('Loaves')
        ax.set_title(f'Daily Sales | Fill Rate: {(self.total_sold/max(1,self.total_demand)*100):.1f}%')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[4]
        return_dates = [r['date'] for r in self.daily_records if r['returns'] > 0]
        return_vals = [r['returns'] for r in self.daily_records if r['returns'] > 0]
        if return_dates:
            ax.bar(return_dates, return_vals, color='red', alpha=0.7, width=1)
        window = 14
        running_rate = []
        for i in range(len(self.daily_records)):
            start = max(0, i - window + 1)
            chunk = self.daily_records[start:i+1]
            ret = sum(r['returns'] for r in chunk)
            deliv = sum(r['delivery'] for r in chunk)
            rate = (ret / max(1, deliv)) * 100
            running_rate.append(rate)
        ax2 = ax.twinx()
        ax2.plot(dates, running_rate, 'orange', linewidth=2, label='14-day Return Rate %')
        ax2.set_ylabel('Return Rate %', color='orange')
        ax2.axhline(y=5, color='green', linestyle=':', alpha=0.5, label='5% Target')
        ax.set_ylabel('Loaves Returned')
        ax.set_title(f'Returns | Total: {self.total_returned} loaves ({return_rate:.1f}%)')
        ax2.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        for a in axes:
            a.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
            a.xaxis.set_major_locator(mdates.MonthLocator())

        plt.tight_layout(rect=[0, 0, 1, 0.96])

        if save_path:
            path = Path(save_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(str(path), dpi=150, bbox_inches='tight', facecolor='white')
            print(f"\n  Chart saved to: {path}")

        if show:
            plt.show()
        else:
            plt.close()

    def plot_monthly_summary(self, save_path=None, show=False):
        """Monthly breakdown comparing demand vs delivered vs returns."""
        monthly = defaultdict(lambda: {'demand': 0, 'sold': 0, 'delivered': 0, 'returned': 0, 'stockout': 0, 'days': 0})

        for r in self.daily_records:
            key = r['date'].strftime('%Y-%m')
            monthly[key]['demand'] += r['demand']
            monthly[key]['sold'] += r['sales']
            monthly[key]['delivered'] += r['delivery']
            monthly[key]['returned'] += r['returns']
            monthly[key]['days'] += 1
            if r['stock'] == 0:
                monthly[key]['stockout'] += 1

        months = sorted(monthly.keys())
        labels = [datetime.strptime(m, '%Y-%m').strftime('%b\n%Y') for m in months]

        fig, axes = plt.subplots(2, 1, figsize=(16, 10))
        fig.suptitle(f'Monthly Performance Summary - SKU {self.sku}', fontsize=14, fontweight='bold')

        x = np.arange(len(months))
        width = 0.25

        ax = axes[0]
        demands = [monthly[m]['demand'] for m in months]
        delivered = [monthly[m]['delivered'] for m in months]
        returned = [monthly[m]['returned'] for m in months]

        ax.bar(x - width, demands, width, label='Demand', color='#4A90D9', alpha=0.8)
        ax.bar(x, delivered, width, label='Delivered', color='#7BC8A4', alpha=0.8)
        ax.bar(x + width, returned, width, label='Returned', color='#E8453C', alpha=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel('Loaves')
        ax.set_title('Demand vs Delivered vs Returned')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        ax = axes[1]
        return_rates = [(monthly[m]['returned'] / max(1, monthly[m]['delivered'])) * 100 for m in months]
        stockout_rates = [(monthly[m]['stockout'] / monthly[m]['days']) * 100 for m in months]

        ax.bar(x - 0.15, return_rates, 0.3, label='Return Rate %', color='#E8453C', alpha=0.8)
        ax.bar(x + 0.15, stockout_rates, 0.3, label='Stockout Rate %', color='#FF8C00', alpha=0.8)
        ax.axhline(y=5, color='green', linestyle='--', alpha=0.5, label='5% Target')
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel('Percentage')
        ax.set_title('Return Rate & Stockout Rate by Month')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        for bar, rate in zip(ax.patches[:len(months)], return_rates):
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.3,
                    f'{rate:.1f}%', ha='center', va='bottom', fontsize=8, fontweight='bold')

        plt.tight_layout(rect=[0, 0, 1, 0.96])

        if save_path:
            path = Path(save_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(str(path), dpi=150, bbox_inches='tight', facecolor='white')
            print(f"  Monthly chart saved to: {path}")

        if show:
            plt.show()
        else:
            plt.close()


def main():
    parser = argparse.ArgumentParser(description='Bread Simulation v4 - Real Seasonal Data')
    parser.add_argument('--days', type=int, default=365, help='Simulation duration (default: 365)')
    parser.add_argument('--start', type=str, default='2025-05-01', help='Start date YYYY-MM-DD (default: 2025-05-01)')
    parser.add_argument('--sku', default='500101', help='Product SKU (default: 500101)')
    parser.add_argument('--store', default='70012004', help='Store ID (default: 4031)')
    parser.add_argument('--output', default='./charts', help='Output directory (default: ./charts)')
    parser.add_argument('--show', action='store_true', help='Show charts in window')
    parser.add_argument('--quiet', action='store_true', help='Less verbose output')
    parser.add_argument('--seed', type=int, default=None, help='Random seed for reproducibility')
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    if not args.show:
        matplotlib.use('Agg')

    start_date = datetime.strptime(args.start, '%Y-%m-%d')

    sim = BreadSimulatorV4(
        simulation_days=args.days,
        start_date=start_date,
        sku=args.sku,
        store_id=args.store
    )

    results = sim.run(verbose=not args.quiet)

    output_dir = args.output
    sim.plot_results(
        save_path=f"{output_dir}/sim_v4_timeline_{args.sku}.png",
        show=args.show
    )
    sim.plot_monthly_summary(
        save_path=f"{output_dir}/sim_v4_monthly_{args.sku}.png",
        show=args.show
    )

    print(f"\n  Charts saved to {output_dir}/")
    print("  Done.")


if __name__ == "__main__":
    main()
