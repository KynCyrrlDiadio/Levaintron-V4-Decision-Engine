#!/usr/bin/env python3
"""
Bread Delivery Simulation v8.1 - SEASONAL-AWARE MLP with PIPELINE AWARENESS

Changes from v8.0:
  - DAILY decision frequency (was every 7 days - way too slow)
  - 7th feature: pipeline_incoming (scheduled deliveries in next 4 days)
  - MLP won't panic-order when deliveries are already on the way
  - Rebalanced training data favors ORDER 5/10 in comfortable middle

Features sent to MLP (7 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0  (from daily_forecast table)
  [3] actual_sales_rate / 10.0    (observed from recent sales)
  [4] monthly_multiplier          (from daily_forecast, ~0.78-1.28)
  [5] is_holiday                  (0 or 1)
  [6] pipeline_incoming / 60.0   (loaves already scheduled in next 4 days)

REQUIRES: seasonal-aware trained model with 7 inputs
          Train: python scripts/train_mlp_seasonal.py --samples 50000 --epochs 1000 --gpu 1
          Model: models/bread_mlp_seasonal.pt

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python tests/real_data_simulation/mlp_bread_simulator_v8_seasonal.py --days 365 --start 2025-01-01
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

SEASONAL_MODEL_PATH = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models" / "bread_mlp_seasonal.pt"

try:
    import torch
    import torch.nn as nn

    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    print("WARNING: PyTorch not available")

MLP_AVAILABLE = False
_seasonal_model = None
_model_input_size = 7

if TORCH_AVAILABLE and SEASONAL_MODEL_PATH.exists():
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "Application_env" / "ai_orchestrator"))
        from mlp_engine.mlp_model import BreadMLP

        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        checkpoint = torch.load(str(SEASONAL_MODEL_PATH), map_location=device, weights_only=False)

        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            state_dict = checkpoint['model_state_dict']
        elif isinstance(checkpoint, dict) and 'state_dict' in checkpoint:
            state_dict = checkpoint['state_dict']
        else:
            state_dict = checkpoint

        first_layer_key = None
        for k in state_dict:
            if 'weight' in k:
                first_layer_key = k
                break
        if first_layer_key:
            _model_input_size = state_dict[first_layer_key].shape[1]

        _seasonal_model = BreadMLP(input_size=_model_input_size)
        _seasonal_model.load_state_dict(state_dict)
        _seasonal_model.to(device)
        _seasonal_model.eval()
        params = sum(p.numel() for p in _seasonal_model.parameters())
        print(f"Seasonal MLP: Loaded model with {params:,} parameters on {device} ({_model_input_size} inputs)")
        MLP_AVAILABLE = True
    except Exception as e:
        print(f"Seasonal MLP: Failed to load ({e}), using rule-based fallback")
        _seasonal_model = None
elif TORCH_AVAILABLE:
    print(f"Seasonal MLP: Model not found at {SEASONAL_MODEL_PATH}")
    print("  Train with: python scripts/train_mlp_seasonal.py --samples 50000 --epochs 1000")
    print("  Using rule-based fallback...")


def load_real_seasonal_data(sku='500101', store_id='70012004'):
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    cur.execute("""
                SELECT forecast_date,
                       expected_sales,
                       day_of_week, month, monthly_multiplier, dow_multiplier, confidence
                FROM daily_forecast
                WHERE sku = %s
                  AND store_id = %s
                ORDER BY forecast_date
                """, (sku, store_id))
    rows = cur.fetchall()
    cur.close()
    conn.close()

    if not rows:
        print("  ERROR: No seasonal data found in daily_forecast!")
        return None

    forecast = {}
    for r in rows:
        forecast[r[0]] = {
            'expected': float(r[1]),
            'dow': r[2],
            'month': r[3],
            'monthly_mult': float(r[4]) if r[4] else 1.0,
            'dow_mult': float(r[5]) if r[5] else 1.0,
            'confidence': r[6]
        }
    print(f"  Loaded {len(rows)} daily forecast entries ({rows[0][0]} to {rows[-1][0]})")
    return forecast


def get_forecast_for_date(forecast_data, current_date):
    d = current_date.date() if isinstance(current_date, datetime) else current_date
    entry = forecast_data.get(d)
    if entry:
        return entry['expected'], entry.get('monthly_mult', 1.0)

    month = current_date.month
    for k, v in forecast_data.items():
        if hasattr(k, 'month') and k.month == month:
            return v['expected'], v.get('monthly_mult', 1.0)

    return 5.5, 1.0


class SeasonalMLPOperator:
    """
    MLP operator v8.2 with PER-DATE SEASONAL DECISIONS + PIPELINE AWARENESS.

    Key fix from v8.1: Instead of making ONE decision and applying it to ALL
    editable dates, we now look up the forecast for EACH delivery date and
    make a separate decision for each one. This means the MLP considers what
    demand will look like on the day each delivery actually arrives.

    Also fixes:
    - Emergency capped at 2 dates (was 4 → caused 80-loaf floods)
    - Minimum sustaining order: never cancel more than 2 consecutive dates
    - When pipeline is high, ORDER 5 (trickle) instead of ORDER 0 (cliff)

    Features sent to MLP (7 inputs):
      [0] projected_inventory / 50.0   (estimated stock on delivery date)
      [1] delivery_day_of_week / 6.0   (the delivery date's DOW, not today's)
      [2] expected_daily_sales / 10.0  (forecast for delivery date's period)
      [3] actual_sales_rate / 10.0     (recent observed rate)
      [4] monthly_multiplier           (for the delivery date's month)
      [5] is_holiday (0/1)
      [6] pipeline_incoming / 60.0     (other deliveries near that date)
    """

    ORDER_CLASSES = [0, 5, 10, 20]
    MAX_CONSECUTIVE_CANCELS = 2

    def __init__(self):
        self.model = _seasonal_model
        self.available = MLP_AVAILABLE
        self.model_input_size = _model_input_size
        self.device = 'cuda' if TORCH_AVAILABLE and torch.cuda.is_available() else 'cpu'
        self.decision_history = []
        self.modified_dates = set()
        self.consecutive_stockout_days = 0
        self.order_cancellations = 0
        self.order_reductions = 0
        self.recent_cancel_streak = 0

    def _mlp_predict(self, projected_stock, expected_sales, actual_sales_rate,
                     monthly_mult, is_holiday, delivery_date, pipeline_for_date):
        features = [
            projected_stock / 50.0,
            delivery_date.weekday() / 6.0,
            expected_sales / 10.0,
            actual_sales_rate / 10.0,
            monthly_mult,
            1.0 if is_holiday else 0.0,0
        ]

        if self.model_input_size >= 7:
            features.append(pipeline_for_date / 60.0)

        with torch.no_grad():
            x = torch.tensor([features], dtype=torch.float32).to(self.device)
            logits = self.model(x)
            probs = torch.softmax(logits, dim=1)
            predicted_class = torch.argmax(probs, dim=1).item()
            confidence = probs[0][predicted_class].item()
            decision = self.ORDER_CLASSES[predicted_class]

        return decision, confidence

    def _fallback_decision(self, projected_stock, expected_sales, monthly_mult, pipeline_for_date):
        effective_stock = projected_stock + pipeline_for_date
        effective_demand = max(0.5, expected_sales)
        days_eff = effective_stock / effective_demand
        days_cur = projected_stock / effective_demand
        high_demand = effective_demand >= 5.0

        if effective_stock > 50 or days_eff > 12:
            return 0, 0.85

        if effective_stock > 40 and monthly_mult < 0.9:
            return 0, 0.80

        if projected_stock > 30 and pipeline_for_date > 15:
            return 0, 0.75

        if projected_stock < 3 and pipeline_for_date == 0:
            return 20, 0.90

        if days_cur < 1.0 and pipeline_for_date < 5:
            return 20, 0.85

        if projected_stock < 3 and pipeline_for_date < 10:
            return (20 if high_demand else 10), 0.80

        if projected_stock < 5 and pipeline_for_date >= 15:
            return (10 if high_demand else 5), 0.75

        if projected_stock < 5 and pipeline_for_date >= 5:
            return 10, 0.70

        if days_eff > 8:
            return 5, 0.70

        if days_eff > 6:
            return (10 if high_demand else 5), 0.70

        if days_eff < 4:
            return (20 if high_demand and monthly_mult > 1.0 else 10), 0.75

        return (10 if high_demand else 5), 0.65

    def _get_projected_stock(self, current_stock, days_ahead, daily_forecast,
                             scheduled_deliveries_before):
        consumed = daily_forecast * days_ahead
        projected = current_stock + scheduled_deliveries_before - consumed
        return max(0, int(projected))

    def _get_pipeline_after_date(self, delivery_schedule, target_date, window_days=4):
        total = 0
        for d in range(1, window_days + 1):
            check_date = target_date + timedelta(days=d)
            if check_date in delivery_schedule:
                total += delivery_schedule[check_date]
        return total

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        current_stock = observable_data.get('current_stock', 15)
        editable_dates = observable_data.get('editable_dates', [])
        current_date_str = observable_data.get('current_date', '2025-01-01')
        current_date = datetime.strptime(current_date_str, '%Y-%m-%d')
        actual_sales_rate = observable_data.get('actual_sales_rate', 5.0)
        is_holiday = observable_data.get('is_holiday', False)
        pipeline_incoming = observable_data.get('pipeline_incoming', 0)
        forecast_data = observable_data.get('forecast_data', {})
        delivery_schedule = observable_data.get('delivery_schedule', {})

        if current_stock == 0:
            self.consecutive_stockout_days += 1
        elif current_stock < 3:
            self.consecutive_stockout_days = max(1, self.consecutive_stockout_days)
        else:
            self.consecutive_stockout_days = 0

        critical_stockout = self.consecutive_stockout_days > 2 and pipeline_incoming < 5

        decisions = []
        changes_made = 0
        max_changes = 2 if critical_stockout else 3
        consecutive_cancels = 0
        reason_parts = []

        for date_info in editable_dates[:7]:
            if changes_made >= max_changes:
                break
            if not isinstance(date_info, (list, tuple)):
                continue

            delivery_date, current_qty = date_info[0], date_info[1]
            date_str = delivery_date.strftime('%Y-%m-%d') if hasattr(delivery_date, 'strftime') else str(delivery_date)

            if date_str in self.modified_dates and not critical_stockout:
                continue

            del_expected, del_mult = get_forecast_for_date(forecast_data, delivery_date)

            days_ahead = (delivery_date - current_date).days
            scheduled_before = 0
            for d in range(1, days_ahead):
                check = current_date + timedelta(days=d)
                if check in delivery_schedule:
                    scheduled_before += delivery_schedule[check]

            projected_stock = self._get_projected_stock(
                current_stock, days_ahead, del_expected, scheduled_before
            )

            pipeline_after_date = self._get_pipeline_after_date(
                delivery_schedule, delivery_date, window_days=4
            )

            if critical_stockout:
                target_qty = 20
                reason_parts.append(f"EMERGENCY d{self.consecutive_stockout_days}")
            elif self.available and self.model is not None:
                mlp_decision, confidence = self._mlp_predict(
                    projected_stock, del_expected, actual_sales_rate,
                    del_mult, is_holiday, delivery_date, pipeline_after_date
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 5
                    reason_parts.append(f"{date_str}: MLP→0 overridden→5 (sustain)")
                elif target_qty == 0 and projected_stock < 10 and del_expected > 5.0:
                    target_qty = 5
                    reason_parts.append(f"{date_str}: MLP→0 overridden→5 (low proj={projected_stock})")
                else:
                    reason_parts.append(
                        f"{date_str}: ORDER {target_qty} (proj={projected_stock}, exp={del_expected:.1f})")
            else:
                mlp_decision, confidence = self._fallback_decision(
                    projected_stock, del_expected, del_mult, pipeline_after_date
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 5
                elif target_qty == 0 and projected_stock < 10 and del_expected > 5.0:
                    target_qty = 5

                reason_parts.append(f"{date_str}: FB ORDER {target_qty}")

            if target_qty == 0:
                consecutive_cancels += 1
                self.order_cancellations += 1
            else:
                consecutive_cancels = 0

            if target_qty != current_qty:
                decisions.append({'date': date_str, 'new_qty': target_qty})
                self.modified_dates.add(date_str)
                changes_made += 1

                if target_qty < current_qty:
                    self.order_reductions += 1

        reasoning = f"Stock: {current_stock}, Pipeline: {pipeline_incoming} | " + "; ".join(reason_parts[:3])
        return decisions, reasoning


class BreadSimulatorV8:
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
        self.overstock_days = 0

        self.operator = SeasonalMLPOperator()

        print("  Loading real seasonal data from PostgreSQL...")
        self.forecast_data = load_real_seasonal_data(sku, store_id)
        if not self.forecast_data:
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
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            weekday = date.weekday()
            if weekday in [0, 1, 3, 4]:
                self.delivery_schedule[date] = 5

    def _get_pipeline_incoming(self, day):
        """Calculate total loaves scheduled to arrive in next 4 days (lead time window)."""
        total = 0
        for future_day in range(day + 1, day + 5):
            future_date = self.start_date + timedelta(days=future_day)
            if future_date in self.delivery_schedule:
                total += self.delivery_schedule[future_date]
        return total

    def _simulate_sales(self, day):
        self._sync_stock()
        current_date = self.start_date + timedelta(days=day)
        expected, _ = get_forecast_for_date(self.forecast_data, current_date)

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
        current_date = self.start_date + timedelta(days=day)
        expected_sales, monthly_mult = get_forecast_for_date(self.forecast_data, current_date)

        editable = []
        for future_day in range(day + 4, min(day + 25, self.simulation_days + 30)):
            future_date = self.start_date + timedelta(days=future_day)
            if future_date in self.delivery_schedule:
                editable.append((future_date, self.delivery_schedule[future_date]))

        recent_sales = [r['sales'] for r in self.daily_records[-14:]] if self.daily_records else []
        if recent_sales:
            actual_sales_rate = sum(recent_sales) / len(recent_sales)
        else:
            actual_sales_rate = expected_sales

        pipeline_incoming = self._get_pipeline_incoming(day)

        month = current_date.month
        is_holiday = False
        if month == 12 and current_date.day in [24, 25, 26, 31]:
            is_holiday = True
        elif month == 1 and current_date.day == 1:
            is_holiday = True
        elif month == 7 and current_date.day == 1:
            is_holiday = True

        return {
            'current_stock': self.current_stock,
            'current_day': day,
            'current_date': current_date.strftime('%Y-%m-%d'),
            'expected_daily_sales': expected_sales,
            'monthly_multiplier': monthly_mult,
            'actual_sales_rate': actual_sales_rate,
            'is_holiday': is_holiday,
            'pipeline_incoming': pipeline_incoming,
            'editable_dates': editable,
            'forecast_data': self.forecast_data,
            'delivery_schedule': self.delivery_schedule,
        }

    def run(self, verbose=True):
        method = "Seasonal MLP" if MLP_AVAILABLE else "Rule-based fallback"
        input_str = f"{_model_input_size} features" if MLP_AVAILABLE else "7 features (fallback)"
        print("\n" + "=" * 65)
        print("  BREAD SIMULATION v8.2 - PER-DATE SEASONAL + PIPELINE MLP")
        print("=" * 65)
        print(f"  Duration:  {self.simulation_days} days")
        print(f"  Start:     {self.start_date.strftime('%Y-%m-%d')}")
        print(f"  SKU:       {self.sku}")
        print(f"  Store:     {self.store_id}")
        print(f"  Method:    {method} ({input_str})")
        print(f"  MLP sees:  Projected stock + Delivery date forecast + Pipeline")
        print(f"  Decisions: DAILY, PER-DATE (each delivery date gets its own forecast)")
        print(f"  Demand:    Real store data from daily_forecast table")
        print(f"  Safeguards: Max 2 emergency dates, max 2 consecutive cancels")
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
            if self.current_stock > 20:
                self.overstock_days += 1

            expected, mult = get_forecast_for_date(self.forecast_data, current_date)
            pipeline = self._get_pipeline_incoming(day)

            self.daily_records.append({
                'day': day,
                'date': current_date,
                'delivery': delivery,
                'sales': sales,
                'demand': demand,
                'returns': returns,
                'stock': self.current_stock,
                'expected_sales': expected,
                'monthly_mult': mult,
                'pipeline': pipeline,
            })

            if delivery > 0 or returns > 0:
                self.return_observations.append({
                    'date': current_date.strftime('%Y-%m-%d'),
                    'delivered': delivery,
                    'returned': returns
                })

            if day >= 4:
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
                          f"Pipeline: {pipeline:2d} | "
                          f"Changes: {len(decisions)} | {reasoning}")

        return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100
        fill_rate = (self.total_sold / max(1, self.total_demand)) * 100
        overstock_pct = (self.overstock_days / self.simulation_days) * 100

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
            'overstock_days': self.overstock_days,
            'overstock_pct': overstock_pct,
            'order_cancellations': self.operator.order_cancellations,
            'order_reductions': self.operator.order_reductions,
            'days': self.simulation_days
        }

        print("\n" + "=" * 65)
        print("  SIMULATION RESULTS - v8.2 PER-DATE SEASONAL + PIPELINE")
        print("=" * 65)
        print(f"  Total Delivered:    {self.total_delivered} loaves")
        print(f"  Total Sold:         {self.total_sold} loaves")
        print(f"  Total Demand:       {self.total_demand} loaves (what customers wanted)")
        print(f"  Total Returned:     {self.total_returned} loaves (expired unsold)")
        print(f"  Lost Sales:         {self.total_lost_sales} loaves (stockout missed sales)")
        print(f"  Return Rate:        {return_rate:.1f}% (Target: <5%)")
        print(f"  Fill Rate:          {fill_rate:.1f}% (Target: >95%)")
        print(f"  Stockout Days:      {self.stockout_days} of {self.simulation_days} ({stockout_pct:.1f}%)")
        print(
            f"  Overstock Days:     {self.overstock_days} of {self.simulation_days} ({overstock_pct:.1f}%) [>20 loaves]")
        print(f"  Order Cancellations: {self.operator.order_cancellations} (MLP chose ORDER 0)")
        print(f"  Order Reductions:   {self.operator.order_reductions} (MLP reduced qty)")
        print(f"  Final Stock:        {self.current_stock} loaves")
        print("=" * 65)

        if return_rate <= 3 and stockout_pct < 3 and overstock_pct < 10:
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
        if overstock_pct > 25:
            print(f"  WARNING: {overstock_pct:.1f}% overstock days - inventory swings too large!")
        print("=" * 65)

        return results

    def plot_results(self, save_path=None, show=False):
        if not self.daily_records:
            return

        fig, axes = plt.subplots(6, 1, figsize=(18, 24), sharex=True)
        fig.suptitle(
            f'Bread Inventory Simulation v8.2 - PER-DATE SEASONAL + PIPELINE MLP\n'
            f'SKU {self.sku} | Store {self.store_id} | '
            f'{self.start_date.strftime("%b %Y")} - '
            f'{(self.start_date + timedelta(days=self.simulation_days)).strftime("%b %Y")} | '
            f'{self.simulation_days} days | Daily decisions',
            fontsize=14, fontweight='bold'
        )

        dates = [r['date'] for r in self.daily_records]
        stocks = [r['stock'] for r in self.daily_records]
        sales = [r['sales'] for r in self.daily_records]
        demands = [r['demand'] for r in self.daily_records]
        returns_list = [r['returns'] for r in self.daily_records]
        deliveries = [r['delivery'] for r in self.daily_records]
        expected_sales = [r['expected_sales'] for r in self.daily_records]
        pipelines = [r['pipeline'] for r in self.daily_records]

        return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100
        overstock_pct = (self.overstock_days / self.simulation_days) * 100

        ax = axes[0]
        ax.plot(dates, expected_sales, 'r-', linewidth=2, label='Expected (forecast)', alpha=0.8)
        ax.bar(dates, demands, alpha=0.4, color='blue', width=1, label='Actual Demand')
        ax.set_ylabel('Pieces/Day')
        ax.set_title('Seasonal Demand Pattern (MLP CAN see expected sales)')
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
        cancel_dates = [dates[i] for i in range(len(deliveries))
                        if i > 0 and deliveries[i] == 0 and dates[i].weekday() in [0, 1, 3, 4]]
        if cancel_dates:
            ax.scatter(cancel_dates, [0.3] * len(cancel_dates), marker='x', color='red',
                       s=30, zorder=5, label=f'Cancelled ({len(cancel_dates)})')
        ax.set_ylabel('Loaves')
        ax.set_title(f'MLP Ordering (0=cancel, 5=orange, 10=purple, 20=red) | '
                     f'Cancellations: {self.operator.order_cancellations}')
        ax.set_yticks([0, 5, 10, 20])
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[2]
        ax.fill_between(dates, stocks, alpha=0.3, color='blue')
        ax.plot(dates, stocks, 'b-', linewidth=1, label='Current Stock')
        effective = [s + p for s, p in zip(stocks, pipelines)]
        ax.plot(dates, effective, 'g--', linewidth=1, alpha=0.6, label='Stock + Pipeline')
        ax.axhline(y=7, color='red', linestyle='--', alpha=0.5, label='Min Target (7)')
        ax.axhline(y=15, color='orange', linestyle='--', alpha=0.5, label='Max Target (15)')
        ax.axhline(y=20, color='purple', linestyle=':', alpha=0.3, label='Overstock (20)')
        stockout_dates = [r['date'] for r in self.daily_records if r['stock'] == 0]
        overstock_dates = [r['date'] for r in self.daily_records if r['stock'] > 20]
        if stockout_dates:
            ax.scatter(stockout_dates, [0] * len(stockout_dates), color='red', s=20,
                       zorder=5, label=f'Stockouts ({len(stockout_dates)}d)')
        if overstock_dates:
            overstock_vals = [r['stock'] for r in self.daily_records if r['stock'] > 20]
            ax.scatter(overstock_dates, overstock_vals, color='purple', s=10,
                       zorder=5, alpha=0.5, label=f'Overstock ({len(overstock_dates)}d)')
        ax.set_ylabel('Loaves')
        ax.set_title(f'Inventory Level | Stockout: {stockout_pct:.1f}% | Overstock: {overstock_pct:.1f}%')
        ax.legend(loc='upper right', fontsize=8)
        ax.grid(axis='y', alpha=0.3)

        ax = axes[3]
        ax.bar(dates, sales, alpha=0.7, color='green', width=1, label=f'Sold ({self.total_sold})')
        ax.set_ylabel('Loaves')
        fill = self.total_sold / max(1, self.total_demand) * 100
        ax.set_title(f'Daily Sales | Fill Rate: {fill:.1f}%')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[4]
        return_dates_plot = [r['date'] for r in self.daily_records if r['returns'] > 0]
        return_vals = [r['returns'] for r in self.daily_records if r['returns'] > 0]
        if return_dates_plot:
            ax.bar(return_dates_plot, return_vals, color='red', alpha=0.7, width=1,
                   label=f'Expired ({self.total_returned} total)')
        window = 14
        running_rate = []
        for i in range(len(self.daily_records)):
            start = max(0, i - window + 1)
            chunk = self.daily_records[start:i + 1]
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
        if return_dates_plot:
            ax.legend(loc='upper left')
        ax2.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[5]
        monthly_mults = [r['monthly_mult'] for r in self.daily_records]
        ax.plot(dates, monthly_mults, 'purple', linewidth=2, label='Monthly Multiplier')
        ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5, label='Baseline (1.0)')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m > 1.0 for m in monthly_mults], color='red', label='High season')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m < 1.0 for m in monthly_mults], color='blue', label='Low season')
        ax.set_ylabel('Multiplier')
        ax.set_title('Seasonal Demand Multiplier (what MLP sees)')
        ax.legend(loc='upper right')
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
        monthly = defaultdict(lambda: {'demand': 0, 'sold': 0, 'delivered': 0,
                                       'returned': 0, 'stockout': 0, 'overstock': 0, 'days': 0})

        for r in self.daily_records:
            key = r['date'].strftime('%Y-%m')
            monthly[key]['demand'] += r['demand']
            monthly[key]['sold'] += r['sales']
            monthly[key]['delivered'] += r['delivery']
            monthly[key]['returned'] += r['returns']
            monthly[key]['days'] += 1
            if r['stock'] == 0:
                monthly[key]['stockout'] += 1
            if r['stock'] > 20:
                monthly[key]['overstock'] += 1

        months = sorted(monthly.keys())
        labels = [datetime.strptime(m, '%Y-%m').strftime('%b\n%Y') for m in months]

        fig, axes = plt.subplots(2, 1, figsize=(16, 10))
        fig.suptitle(f'Monthly Performance - v8.1 Seasonal+Pipeline MLP - SKU {self.sku}',
                     fontsize=14, fontweight='bold')

        x = np.arange(len(months))
        width = 0.25

        ax = axes[0]
        demands_m = [monthly[m]['demand'] for m in months]
        delivered_m = [monthly[m]['delivered'] for m in months]
        returned_m = [monthly[m]['returned'] for m in months]

        ax.bar(x - width, demands_m, width, label='Demand', color='#4A90D9', alpha=0.8)
        ax.bar(x, delivered_m, width, label='Delivered', color='#7BC8A4', alpha=0.8)
        ax.bar(x + width, returned_m, width, label='Returned', color='#E8453C', alpha=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel('Loaves')
        ax.set_title('Demand vs Delivered vs Returned')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        ax = axes[1]
        return_rates = [(monthly[m]['returned'] / max(1, monthly[m]['delivered'])) * 100 for m in months]
        stockout_rates = [(monthly[m]['stockout'] / monthly[m]['days']) * 100 for m in months]
        overstock_rates = [(monthly[m]['overstock'] / monthly[m]['days']) * 100 for m in months]

        bar_w = 0.25
        ax.bar(x - bar_w, return_rates, bar_w, label='Return Rate %', color='#E8453C', alpha=0.8)
        ax.bar(x, stockout_rates, bar_w, label='Stockout Rate %', color='#FF8C00', alpha=0.8)
        ax.bar(x + bar_w, overstock_rates, bar_w, label='Overstock Rate %', color='#9932CC', alpha=0.8)
        ax.axhline(y=5, color='green', linestyle='--', alpha=0.5, label='5% Target')
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel('Percentage')
        ax.set_title('Return Rate / Stockout Rate / Overstock Rate by Month')
        ax.legend()
        ax.grid(axis='y', alpha=0.3)

        for bar, rate in zip(ax.patches[:len(months)], return_rates):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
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
    parser = argparse.ArgumentParser(description='Bread Simulation v8.1 - Seasonal + Pipeline Aware MLP')
    parser.add_argument('--days', type=int, default=365)
    parser.add_argument('--start', type=str, default='2025-01-01')
    parser.add_argument('--sku', default='500101')
    parser.add_argument('--store', default='70012004')
    parser.add_argument('--output', default='./charts')
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--seed', type=int, default=None)
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    if not args.show:
        matplotlib.use('Agg')

    start_date = datetime.strptime(args.start, '%Y-%m-%d')

    sim = BreadSimulatorV8(
        simulation_days=args.days,
        start_date=start_date,
        sku=args.sku,
        store_id=args.store
    )

    results = sim.run(verbose=not args.quiet)

    output_dir = args.output
    sim.plot_results(
        save_path=f"{output_dir}/sim_v8_timeline_{args.sku}.png",
        show=args.show
    )
    sim.plot_monthly_summary(
        save_path=f"{output_dir}/sim_v8_monthly_{args.sku}.png",
        show=args.show
    )

    print(f"\n  Charts saved to {output_dir}/")
    print("  Done.")


if __name__ == "__main__":
    main()
