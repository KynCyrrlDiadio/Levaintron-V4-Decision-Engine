#!/usr/bin/env python3
"""
Rye Bread Delivery Simulation v10.0 - 5-CLASS MLP with TUE/FRI RETURNS + 7-DAY LEAD TIME

Adapted for SKU 500107 — Mock up Canada Rye 500G
Tray Factor: 9 → ORDER classes: [0, 9, 18, 27, 36] (5 classes, v10.0)
Base demand: ~12.8/day (vs ~5.5/day for white bread)
Shelf life: 12 days (simulation) / 16 days (production)

Features sent to MLP (8 inputs):
  [0] current_inventory / 80.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 25.0
  [3] actual_sales_rate / 25.0
  [4] monthly_multiplier
  [5] is_holiday
  [6] pipeline_incoming / 150.0
  [7] returns_rate / 20.0

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python tests/real_data_simulation/mlp_rye_simulator_v8_seasonal.py --days 365 --start 2025-01-01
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

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")

MODEL_PATH = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models" / "500107.pt"

try:
    import torch
    import torch.nn as nn
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    print("WARNING: PyTorch not available")

MLP_AVAILABLE = False
_rye_model = None
_model_input_size = 8


def load_mlp_model(model_path=None):
    global MLP_AVAILABLE, _rye_model, _model_input_size
    if model_path is None:
        model_path = MODEL_PATH
    if not TORCH_AVAILABLE:
        return
    if not Path(model_path).exists():
        print(f"Rye MLP: Model not found at {model_path}")
        print("  Train with: python scripts/train_mlp_rye.py --samples 50000 --epochs 1000")
        print("  Using rule-based fallback...")
        return
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "Application_env" / "ai_orchestrator"))
        from mlp_engine.mlp_model import BreadMLP

        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        checkpoint = torch.load(str(model_path), map_location=device, weights_only=False)

        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            state_dict = checkpoint['model_state_dict']
        elif isinstance(checkpoint, dict) and 'state_dict' in checkpoint:
            state_dict = checkpoint['state_dict']
        else:
            state_dict = checkpoint

        first_layer_key = None
        last_layer_key = None
        for k in state_dict:
            if 'weight' in k:
                if first_layer_key is None:
                    first_layer_key = k
                last_layer_key = k
        if first_layer_key:
            _model_input_size = state_dict[first_layer_key].shape[1]

        _num_classes = 4
        if last_layer_key:
            _num_classes = state_dict[last_layer_key].shape[0]

        _rye_model = BreadMLP(input_size=_model_input_size, num_classes=_num_classes)
        _rye_model.load_state_dict(state_dict)
        _rye_model.to(device)
        _rye_model.eval()
        params = sum(p.numel() for p in _rye_model.parameters())
        print(f"Rye MLP: Loaded model with {params:,} parameters on {device} ({_model_input_size} inputs, {_num_classes} classes)")
        MLP_AVAILABLE = True
    except Exception as e:
        print(f"Rye MLP: Failed to load ({e}), using rule-based fallback")
        _rye_model = None


LEAD_TIME_DAYS = 7


def load_real_seasonal_data(sku='500107', store_id='70012004'):
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    cur.execute("""
        SELECT forecast_date, expected_sales, day_of_week, month,
               monthly_multiplier, dow_multiplier, confidence
        FROM daily_forecast
        WHERE sku = %s AND store_id = %s
        ORDER BY forecast_date
    """, (sku, store_id))
    rows = cur.fetchall()
    cur.close()
    conn.close()

    if not rows:
        print("  WARNING: No seasonal data in daily_forecast for rye, trying daily_sales_log...")
        return load_seasonal_from_sales_log(sku, store_id)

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


def load_seasonal_from_sales_log(sku='500107', store_id='70012004'):
    """Fallback: derive forecast from daily_sales_log if daily_forecast not populated."""
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute("""
        SELECT day_of_week, month, AVG(pieces_sold) as avg_sales, COUNT(*) as sample_count
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        GROUP BY day_of_week, month
        ORDER BY month, day_of_week
    """, (sku, store_id))
    rows = cur.fetchall()

    cur.execute("""
        SELECT AVG(pieces_sold) FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
    """, (sku, store_id))
    overall_avg_row = cur.fetchone()
    overall_avg = float(overall_avg_row[0]) if overall_avg_row and overall_avg_row[0] else 12.8

    cur.execute("""
        SELECT month, AVG(pieces_sold) as monthly_avg
        FROM daily_sales_log
        WHERE sku = %s AND store_id = %s
        GROUP BY month
    """, (sku, store_id))
    monthly_rows = cur.fetchall()
    monthly_avgs = {int(r[0]): float(r[1]) for r in monthly_rows}

    cur.close()
    conn.close()

    if not rows:
        print("  ERROR: No sales data found for rye bread!")
        return None

    dow_map = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}
    dow_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

    forecast = {}
    base_date = datetime(2025, 1, 1)

    for day_offset in range(730):
        d = (base_date + timedelta(days=day_offset)).date()
        month = d.month
        dow = d.weekday()
        dow_name = dow_names[dow]

        monthly_mult = monthly_avgs.get(month, overall_avg) / overall_avg if overall_avg > 0 else 1.0

        matching = [r for r in rows if r[0] == dow_name and int(r[1]) == month]
        if matching:
            expected = float(matching[0][2])
        else:
            expected = overall_avg * monthly_mult

        forecast[d] = {
            'expected': round(expected, 1),
            'dow': dow_name,
            'month': month,
            'monthly_mult': round(monthly_mult, 3),
            'dow_mult': 1.0,
            'confidence': 'derived_from_sales_log'
        }

    print(f"  Derived {len(forecast)} forecast entries from daily_sales_log (overall avg: {overall_avg:.1f}/day)")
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

    return 12.8, 1.0


class RyeMLPOperator:
    """
    MLP operator for NB 500 Rye Bread (TF 9).
    ORDER classes: [0, 9, 18, 27, 36] (5 classes, v10.0)
    """

    ORDER_CLASSES = [0, 9, 18, 27, 36]
    MAX_CONSECUTIVE_CANCELS = 2

    def __init__(self):
        self.model = _rye_model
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
                     monthly_mult, is_holiday, delivery_date, pipeline_for_date,
                     returns_rate=0.0):
        features = [
            projected_stock / 80.0,
            delivery_date.weekday() / 6.0,
            expected_sales / 25.0,
            actual_sales_rate / 25.0,
            monthly_mult,
            1.0 if is_holiday else 0.0,
        ]

        if self.model_input_size >= 7:
            features.append(pipeline_for_date / 150.0)

        if self.model_input_size >= 8:
            features.append(returns_rate / 20.0)

        with torch.no_grad():
            x = torch.tensor([features], dtype=torch.float32).to(self.device)
            logits = self.model(x)
            probs = torch.softmax(logits, dim=1)
            predicted_class = torch.argmax(probs, dim=1).item()
            confidence = probs[0][predicted_class].item()
            decision = self.ORDER_CLASSES[predicted_class]

        return decision, confidence

    def _fallback_decision(self, projected_stock, expected_sales, monthly_mult,
                           pipeline_for_date, returns_rate=0.0):
        effective_stock = projected_stock + pipeline_for_date
        effective_demand = max(1.0, expected_sales)
        days_eff = effective_stock / effective_demand
        days_cur = projected_stock / effective_demand
        peak_season = monthly_mult > 1.1
        low_season = monthly_mult < 0.85
        high_demand = effective_demand >= 12.0
        very_high_demand = effective_demand >= 15.0
        high_returns = returns_rate > 8.0
        very_high_returns = returns_rate > 12.0

        if low_season:
            cancel_threshold = 95
            cancel_days = 8
        elif peak_season:
            cancel_threshold = 90
            cancel_days = 7
        else:
            cancel_threshold = 80
            cancel_days = 7
        if effective_stock > cancel_threshold or days_eff > cancel_days:
            return 0, 0.85

        if effective_stock > 70 and monthly_mult < 0.9 and days_eff > 7:
            return 0, 0.80

        if very_high_returns and days_eff > 5.5:
            return 0, 0.80

        if projected_stock > 45 and pipeline_for_date > 35:
            return 0, 0.75

        if projected_stock == 0 and pipeline_for_date == 0:
            return 36, 0.90

        if projected_stock == 0 and pipeline_for_date < 18:
            return 36, 0.85

        if projected_stock < 5 and pipeline_for_date < 9:
            return 36, 0.85

        if peak_season and very_high_demand and days_eff < 3:
            return 36, 0.85

        if projected_stock < 10 and pipeline_for_date < 18:
            return 27, 0.80

        if peak_season and effective_demand >= 14.0 and days_eff < 5:
            return 27, 0.85

        if projected_stock < 15 and pipeline_for_date < 27 and high_demand:
            return 27, 0.75

        if days_cur < 2 and pipeline_for_date < 27:
            return 27, 0.75

        if very_high_returns and 5.0 <= days_eff <= 6.0 and pipeline_for_date >= 18:
            return 9, 0.70

        if high_returns and 5.5 <= days_eff <= 6.5 and pipeline_for_date >= 18:
            return 9, 0.70

        if low_season and 5.5 <= days_eff <= 6.5 and pipeline_for_date >= 27:
            return 9, 0.70

        if not peak_season and 5.5 <= days_eff <= 6.5 and projected_stock >= 30 and pipeline_for_date >= 27:
            return 9, 0.70

        if low_season and days_eff > 4:
            return 18, 0.70

        trim_threshold = 6.0 if peak_season else 5.0
        if days_eff > trim_threshold:
            return 18, 0.70

        if projected_stock >= 20 and pipeline_for_date >= 30 and not peak_season:
            return 18, 0.70

        if peak_season and effective_demand >= 14.0:
            return 27, 0.75

        return 18, 0.65

    def _get_projected_stock(self, current_stock, days_ahead, daily_forecast,
                              scheduled_deliveries_before):
        consumed = daily_forecast * days_ahead
        projected = current_stock + scheduled_deliveries_before - consumed
        return max(0, int(projected))

    def _get_pipeline_after_date(self, delivery_schedule, target_date, window_days=7):
        total = 0
        for d in range(1, window_days + 1):
            check_date = target_date + timedelta(days=d)
            if check_date in delivery_schedule:
                total += delivery_schedule[check_date]
        return total

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        current_stock = observable_data.get('current_stock', 25)
        editable_dates = observable_data.get('editable_dates', [])
        current_date_str = observable_data.get('current_date', '2025-01-01')
        current_date = datetime.strptime(current_date_str, '%Y-%m-%d')
        actual_sales_rate = observable_data.get('actual_sales_rate', 12.8)
        is_holiday = observable_data.get('is_holiday', False)
        pipeline_incoming = observable_data.get('pipeline_incoming', 0)
        forecast_data = observable_data.get('forecast_data', {})
        delivery_schedule = observable_data.get('delivery_schedule', {})
        returns_rate = observable_data.get('returns_rate', 0.0)

        if current_stock == 0:
            self.consecutive_stockout_days += 1
        elif current_stock < 5:
            self.consecutive_stockout_days = max(1, self.consecutive_stockout_days)
        else:
            self.consecutive_stockout_days = 0

        critical_stockout = self.consecutive_stockout_days > 2 and pipeline_incoming < 18

        decisions = []
        changes_made = 0
        max_changes = 4 if critical_stockout else 3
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
                delivery_schedule, delivery_date, window_days=3
            )

            if critical_stockout:
                target_qty = 36
                reason_parts.append(f"EMERGENCY d{self.consecutive_stockout_days}")
            elif self.available and self.model is not None:
                mlp_decision, confidence = self._mlp_predict(
                    projected_stock, del_expected, actual_sales_rate,
                    del_mult, is_holiday, delivery_date, pipeline_after_date,
                    returns_rate
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 18
                    reason_parts.append(f"{date_str}: MLP→0 overridden→18 (sustain)")
                elif target_qty == 0 and projected_stock < 15 and del_expected > 10.0:
                    target_qty = 18
                    reason_parts.append(f"{date_str}: MLP→0 overridden→18 (low proj={projected_stock})")
                else:
                    reason_parts.append(f"{date_str}: ORDER {target_qty} (proj={projected_stock}, exp={del_expected:.1f}, ret={returns_rate:.1f}%)")
            else:
                mlp_decision, confidence = self._fallback_decision(
                    projected_stock, del_expected, del_mult, pipeline_after_date,
                    returns_rate
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 18
                elif target_qty == 0 and projected_stock < 15 and del_expected > 10.0:
                    target_qty = 18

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

        reasoning = f"Stock: {current_stock}, Pipeline: {pipeline_incoming}, Returns: {returns_rate:.1f}% | " + "; ".join(reason_parts[:3])
        return decisions, reasoning


class RyeSimulatorV8:
    SHELF_LIFE_DAYS = 12
    ORDER_CLASSES = [0, 9, 18, 27, 36]

    def __init__(self, simulation_days=365, start_date=None, sku='500107', store_id='70012004'):
        self.simulation_days = simulation_days
        self.start_date = start_date or datetime(2025, 1, 1)
        self.sku = sku
        self.store_id = store_id

        self.current_stock = 60
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        self.total_demand = 0
        self.total_lost_sales = 0

        self.bread_batches = [{'qty': 60, 'age': 2}]
        self.daily_records = []
        self.return_observations = []
        self.stockout_days = 0
        self.delivery_schedule = {}
        self.overstock_days = 0

        self.pending_expired = 0

        self.operator = RyeMLPOperator()

        print("  Loading rye seasonal data from PostgreSQL...")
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

    def _check_expired(self):
        expired = 0
        fresh = []
        for batch in self.bread_batches:
            if batch['age'] >= self.SHELF_LIFE_DAYS:
                expired += batch['qty']
            else:
                fresh.append(batch)
        self.bread_batches = fresh
        self.pending_expired += expired
        return expired

    def _process_returns(self):
        processed = self.pending_expired
        self.pending_expired = 0
        return processed

    def _get_total_stock(self):
        return sum(b['qty'] for b in self.bread_batches)

    def _sync_stock(self):
        self.current_stock = self._get_total_stock()

    def _generate_initial_schedule(self):
        seeded_count = 0
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            weekday = date.weekday()
            if weekday in [0, 1, 3, 4]:
                if seeded_count < LEAD_TIME_DAYS:
                    self.delivery_schedule[date] = 27
                    seeded_count += 1
                else:
                    self.delivery_schedule[date] = 18

    def _get_pipeline_incoming(self, day):
        total = 0
        for future_day in range(day + 1, day + LEAD_TIME_DAYS + 1):
            future_date = self.start_date + timedelta(days=future_day)
            if future_date in self.delivery_schedule:
                total += self.delivery_schedule[future_date]
        return total

    def _get_rolling_return_rate(self, window_days=14):
        if not self.daily_records:
            return 0.0

        recent = self.daily_records[-window_days:]
        total_returned = sum(r['returns_processed'] for r in recent)
        total_delivered = sum(r['delivery'] for r in recent)

        if total_delivered == 0:
            return 0.0

        return (total_returned / total_delivered) * 100.0

    def _simulate_sales(self, day):
        self._sync_stock()
        current_date = self.start_date + timedelta(days=day)
        expected, _ = get_forecast_for_date(self.forecast_data, current_date)

        noise = random.gauss(0, 2.0)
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

    def _get_observable_data(self, day, returns_rate):
        current_date = self.start_date + timedelta(days=day)
        expected_sales, monthly_mult = get_forecast_for_date(self.forecast_data, current_date)

        editable = []
        for future_day in range(day + LEAD_TIME_DAYS, min(day + 25, self.simulation_days + 30)):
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
            'returns_rate': returns_rate,
            'editable_dates': editable,
            'forecast_data': self.forecast_data,
            'delivery_schedule': self.delivery_schedule,
        }

    def _print_monthly_breakdown(self):
        if not self.daily_records:
            return

        month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                       'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

        print("\n" + "-" * 95)
        print("  MONTHLY BREAKDOWN (RYE)")
        print("-" * 95)
        print(f"  {'Month':<8} {'Dlvrd':>6} {'Demand':>7} {'Sold':>6} {'Ret':>4} "
              f"{'Ret%':>5} {'Fill%':>6} {'S/O':>5} {'O/S':>5} {'AvgStk':>7} "
              f"{'Range':>8} {'DmdAvg':>7} {'Peak':>5} {'Excess':>7}")
        print("-" * 95)

        for month_num in range(1, 13):
            m_records = [r for r in self.daily_records if r['date'].month == month_num]
            if not m_records:
                continue

            m_days = len(m_records)
            m_delivered = sum(r['delivery'] for r in m_records)
            m_demand = sum(r['demand'] for r in m_records)
            m_sold = sum(r['sales'] for r in m_records)
            m_returned = sum(r['returns_processed'] for r in m_records)
            m_stockout = sum(1 for r in m_records if r['stock'] == 0)
            m_overstock = sum(1 for r in m_records if r['stock'] > 35)
            m_avg_stock = sum(r['stock'] for r in m_records) / m_days

            m_ret_pct = (m_returned / max(1, m_delivered)) * 100
            m_fill_pct = (m_sold / max(1, m_demand)) * 100

            stocks = [r['stock'] for r in m_records]
            min_stk = min(stocks)
            max_stk = max(stocks)
            peak_demand = max(r['demand'] for r in m_records)
            avg_demand = sum(r['demand'] for r in m_records) / m_days
            excess = m_delivered - m_demand

            mname = month_names[month_num - 1]

            print(f"  {mname:<8} {m_delivered:>6} {m_demand:>7} {m_sold:>6} {m_returned:>4} "
                  f"{m_ret_pct:>4.1f}% {m_fill_pct:>5.1f}% "
                  f"{m_stockout:>3}/{m_days:<2} {m_overstock:>3}/{m_days:<2} "
                  f"{m_avg_stock:>6.1f} "
                  f"{min_stk:>3}-{max_stk:<3} "
                  f"{avg_demand:>6.1f} {peak_demand:>5} "
                  f"{excess:>+6}")

        print("-" * 95)

    def _print_weekly_breakdown(self):
        if not self.daily_records:
            return

        from datetime import timedelta as td

        weeks = []
        week_records = []
        current_week_start = self.daily_records[0]['date']
        current_week_start -= td(days=current_week_start.weekday())

        for r in self.daily_records:
            week_start = r['date'] - td(days=r['date'].weekday())
            if week_start != current_week_start:
                if week_records:
                    weeks.append((current_week_start, week_records))
                week_records = []
                current_week_start = week_start
            week_records.append(r)
        if week_records:
            weeks.append((current_week_start, week_records))

        print("\n" + "-" * 115)
        print("  WEEKLY BREAKDOWN (RYE)")
        print("-" * 115)
        print(f"  {'Wk':>3} {'Week Of':>12} {'Mon':>4} | {'Dlvrd':>5} {'Dmnd':>5} {'Sold':>5} "
              f"{'Lost':>5} | {'Ret':>4} {'Ret%':>5} | {'Fill%':>6} {'S/O':>3} {'O/S':>3} | "
              f"{'AvgStk':>6} {'MinStk':>6} {'MaxStk':>6} | {'DmdAvg':>6} {'Status':>10}")
        print("-" * 115)

        for i, (week_start, recs) in enumerate(weeks):
            w_days = len(recs)
            w_delivered = sum(r['delivery'] for r in recs)
            w_demand = sum(r['demand'] for r in recs)
            w_sold = sum(r['sales'] for r in recs)
            w_lost = w_demand - w_sold
            w_returned = sum(r['returns_processed'] for r in recs)
            w_stockout = sum(1 for r in recs if r['stock'] == 0)
            w_overstock = sum(1 for r in recs if r['stock'] > 35)
            w_stocks = [r['stock'] for r in recs]
            w_avg_stock = sum(w_stocks) / w_days
            w_min_stock = min(w_stocks)
            w_max_stock = max(w_stocks)
            w_ret_pct = (w_returned / max(1, w_delivered)) * 100
            w_fill_pct = (w_sold / max(1, w_demand)) * 100
            w_avg_demand = w_demand / w_days
            month_name = recs[0]['date'].strftime('%b')

            if w_stockout >= 3:
                status = "STOCKOUT"
            elif w_overstock >= 3:
                status = "OVER"
            elif w_fill_pct >= 99:
                status = "PERFECT"
            elif w_fill_pct >= 95:
                status = "GOOD"
            elif w_fill_pct >= 90:
                status = "OK"
            else:
                status = "LOW"

            date_str = week_start.strftime('%Y-%m-%d')
            print(f"  {i+1:>3} {date_str:>12} {month_name:>4} | {w_delivered:>5} {w_demand:>5} {w_sold:>5} "
                  f"{w_lost:>5} | {w_returned:>4} {w_ret_pct:>4.1f}% | {w_fill_pct:>5.1f}% {w_stockout:>3} {w_overstock:>3} | "
                  f"{w_avg_stock:>6.1f} {w_min_stock:>6} {w_max_stock:>6} | {w_avg_demand:>6.1f} {status:>10}")

        print("-" * 115)

        total_weeks = len(weeks)
        perfect_weeks = sum(1 for _, recs in weeks if sum(r['sales'] for r in recs) >= sum(r['demand'] for r in recs) * 0.99)
        stockout_weeks = sum(1 for _, recs in weeks if any(r['stock'] == 0 for r in recs))
        overstock_weeks = sum(1 for _, recs in weeks if any(r['stock'] > 35 for r in recs))

        print(f"  Total Weeks: {total_weeks} | Perfect (>99% fill): {perfect_weeks} | "
              f"With Stockout: {stockout_weeks} | With Overstock: {overstock_weeks}")
        print("-" * 115)

    def run(self, verbose=True, day_by_day=False, day_by_day_month=None):
        method = "Rye MLP" if MLP_AVAILABLE else "Rule-based fallback"
        input_str = f"{_model_input_size} features" if MLP_AVAILABLE else "8 features (fallback)"
        num_classes = len(self.ORDER_CLASSES)
        print("\n" + "=" * 65)
        print(f"  RYE BREAD SIMULATION v10.0 — SKU 500107 (TF 9, {num_classes} classes)")
        print("=" * 65)
        print(f"  Duration:  {self.simulation_days} days")
        print(f"  Start:     {self.start_date.strftime('%Y-%m-%d')}")
        print(f"  SKU:       {self.sku}")
        print(f"  Store:     {self.store_id}")
        print(f"  Method:    {method} ({input_str})")
        print(f"  Orders:    {self.ORDER_CLASSES} (TF 9)")
        print(f"  Lead Time: {LEAD_TIME_DAYS} days")
        print(f"  Returns:   Processed on Tuesday and Friday only")
        print(f"  Shelf Life: {self.SHELF_LIFE_DAYS} days")
        print(f"  Demand:    ~12.8/day avg from sales log")
        print(f"  Init Stock: 60 loaves (realistic store carry)")
        print(f"  Seed:      First {LEAD_TIME_DAYS} delivery slots pre-filled with ORDER 27")
        print(f"  Default:   Non-seeded slots start at ORDER 18")
        print("=" * 65)

        day_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

        if day_by_day:
            print("\n  " + "-" * 120)
            print(f"  {'Day':>5} {'Date':>12} {'DOW':>4} | {'Dlvr':>4} {'Dmnd':>4} {'Sold':>4} "
                  f"{'Lost':>4} | {'Stock':>5} {'Pipe':>4} {'Exp':>3} {'Ret':>3} "
                  f"| {'ExpSls':>6} {'Mult':>5} {'Ret%':>5} | {'MLP Decision':>40}")
            print("  " + "-" * 120)

        for day in range(self.simulation_days):
            current_date = self.start_date + timedelta(days=day)
            weekday = current_date.weekday()

            delivery = 0
            if current_date in self.delivery_schedule:
                delivery = self.delivery_schedule[current_date]
                self._add_batch(delivery)
                self.total_delivered += delivery
                self._sync_stock()

            stock_after_delivery = self.current_stock

            sales, demand = self._simulate_sales(day)
            self.total_sold += sales
            lost_sales = demand - sales

            self._age_batches()
            daily_expired = self._check_expired()
            self._sync_stock()

            returns_processed = 0
            is_returns_day = weekday in [1, 4]
            if is_returns_day:
                returns_processed = self._process_returns()
                self.total_returned += returns_processed

            if self.current_stock == 0:
                self.stockout_days += 1
            if self.current_stock > 35:
                self.overstock_days += 1

            expected, mult = get_forecast_for_date(self.forecast_data, current_date)
            pipeline = self._get_pipeline_incoming(day)

            self.daily_records.append({
                'day': day,
                'date': current_date,
                'delivery': delivery,
                'sales': sales,
                'demand': demand,
                'returns_processed': returns_processed,
                'daily_expired': daily_expired,
                'stock': self.current_stock,
                'expected_sales': expected,
                'monthly_mult': mult,
                'pipeline': pipeline,
                'is_returns_day': is_returns_day,
            })

            if delivery > 0 or returns_processed > 0:
                self.return_observations.append({
                    'date': current_date.strftime('%Y-%m-%d'),
                    'delivered': delivery,
                    'returned': returns_processed
                })

            returns_rate = self._get_rolling_return_rate(window_days=14)

            mlp_summary = ""
            if day >= LEAD_TIME_DAYS:
                observable = self._get_observable_data(day, returns_rate)
                decisions, reasoning = self.operator.get_decisions(observable)

                for decision in decisions:
                    date_str = decision['date']
                    new_qty = decision['new_qty']
                    for future_date in self.delivery_schedule:
                        if future_date.strftime('%Y-%m-%d') == date_str:
                            self.delivery_schedule[future_date] = new_qty
                            break

                if decisions:
                    changes = [f"{d['date'][-5:]}→{d['new_qty']}" for d in decisions[:4]]
                    mlp_summary = ", ".join(changes)

                if verbose and decisions:
                    month_str = current_date.strftime('%b')
                    ret_str = f"Ret:{returns_rate:.1f}%" if returns_rate > 0 else "Ret:0%"
                    print(f"  Day {day:3d} ({month_str}) | Stock: {self.current_stock:2d} | "
                          f"Pipeline: {pipeline:2d} | {ret_str} | "
                          f"Changes: {len(decisions)} | {reasoning}")

            show_this_day = day_by_day and (day_by_day_month is None or current_date.month == day_by_day_month)
            if show_this_day:
                date_str = current_date.strftime('%Y-%m-%d')
                dow = day_names[weekday]
                stockout_flag = " <<STOCKOUT" if self.current_stock == 0 else ""
                overstock_flag = " [OVER]" if self.current_stock > 35 else ""
                dlvr_str = f"+{delivery}" if delivery > 0 else "  -"
                ret_str = f"-{returns_processed}" if returns_processed > 0 else "  -"
                exp_str = f"-{daily_expired}" if daily_expired > 0 else "  -"
                lost_str = f"{lost_sales}" if lost_sales > 0 else " -"
                mlp_col = mlp_summary if mlp_summary else "-"

                print(f"  {day:>5} {date_str:>12} {dow:>4} | {dlvr_str:>4} {demand:>4} {sales:>4} "
                      f"{lost_str:>4} | {self.current_stock:>5}{stockout_flag}{overstock_flag} {pipeline:>4} {exp_str:>3} {ret_str:>3} "
                      f"| {expected:>6.1f} {mult:>5.2f} {returns_rate:>4.1f}% | {mlp_col}")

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
        print("  RYE SIMULATION RESULTS — v9.0 (TF 9)")
        print("=" * 65)
        print(f"  Total Delivered:    {self.total_delivered} loaves")
        print(f"  Total Sold:         {self.total_sold} loaves")
        print(f"  Total Demand:       {self.total_demand} loaves")
        print(f"  Total Returned:     {self.total_returned} loaves (expired, Tue/Fri)")
        print(f"  Lost Sales:         {self.total_lost_sales} loaves")
        print(f"  Return Rate:        {return_rate:.1f}% (Target: 1-3%)")
        print(f"  Fill Rate:          {fill_rate:.1f}% (Target: >95%)")
        print(f"  Stockout Days:      {self.stockout_days} of {self.simulation_days} ({stockout_pct:.1f}%)")
        print(f"  Overstock Days:     {self.overstock_days} of {self.simulation_days} ({overstock_pct:.1f}%) [>35 loaves]")
        print(f"  Order Cancellations: {self.operator.order_cancellations}")
        print(f"  Order Reductions:   {self.operator.order_reductions}")
        print(f"  Final Stock:        {self.current_stock} loaves")
        print(f"  Shelf Life:         {self.SHELF_LIFE_DAYS} days")
        print(f"  Order Classes:      {self.ORDER_CLASSES}")
        print("=" * 65)

        self._print_monthly_breakdown()
        self._print_weekly_breakdown()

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
            print(f"  WARNING: {return_rate:.1f}% return rate!")
        print("=" * 65)

        return results

    def plot_results(self, save_path=None, show=False):
        if not self.daily_records:
            return

        fig, axes = plt.subplots(7, 1, figsize=(18, 28), sharex=True)
        fig.suptitle(
            f'Rye Bread Simulation v9.0 — SKU {self.sku} (TF 9)\n'
            f'Store {self.store_id} | '
            f'{self.start_date.strftime("%b %Y")} - '
            f'{(self.start_date + timedelta(days=self.simulation_days)).strftime("%b %Y")} | '
            f'{self.simulation_days} days',
            fontsize=14, fontweight='bold'
        )

        dates = [r['date'] for r in self.daily_records]
        stocks = [r['stock'] for r in self.daily_records]
        sales = [r['sales'] for r in self.daily_records]
        demands = [r['demand'] for r in self.daily_records]
        returns_processed = [r['returns_processed'] for r in self.daily_records]
        deliveries = [r['delivery'] for r in self.daily_records]
        expected_sales = [r['expected_sales'] for r in self.daily_records]
        pipelines = [r['pipeline'] for r in self.daily_records]

        return_rate = (self.total_returned / max(1, self.total_delivered)) * 100
        stockout_pct = (self.stockout_days / self.simulation_days) * 100

        ax = axes[0]
        ax.plot(dates, expected_sales, 'r-', linewidth=2, label='Expected (forecast)', alpha=0.8)
        ax.bar(dates, demands, alpha=0.4, color='blue', width=1, label='Actual Demand')
        ax.set_ylabel('Pieces/Day')
        ax.set_title('Rye Demand Pattern (~12.8/day avg)')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[1]
        def delivery_color(d):
            if d == 0: return '#808080'
            if d == 9: return '#2196F3'
            if d == 18: return '#9932CC'
            if d == 27: return '#DC143C'
            if d == 36: return '#FF4500'
            return '#4A90D9'
        colors = [delivery_color(d) for d in deliveries]
        ax.bar(dates, deliveries, alpha=0.8, color=colors, width=1, edgecolor='none')
        ax.set_ylabel('Loaves')
        ax.set_title(f'MLP Ordering (0=cancel, 9=blue, 18=purple, 27=red, 36=orange) | '
                     f'Cancellations: {self.operator.order_cancellations}')
        ax.set_yticks([0, 9, 18, 27, 36])
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[2]
        ax.fill_between(dates, stocks, alpha=0.3, color='blue')
        ax.plot(dates, stocks, 'b-', linewidth=1, label='Current Stock')
        effective = [s + p for s, p in zip(stocks, pipelines)]
        ax.plot(dates, effective, 'g--', linewidth=1, alpha=0.6, label='Stock + Pipeline')
        ax.axhline(y=15, color='red', linestyle='--', alpha=0.5, label='Min Target (15)')
        ax.axhline(y=30, color='orange', linestyle='--', alpha=0.5, label='Max Target (30)')
        ax.axhline(y=35, color='purple', linestyle=':', alpha=0.3, label='Overstock (35)')
        stockout_dates = [r['date'] for r in self.daily_records if r['stock'] == 0]
        if stockout_dates:
            ax.scatter(stockout_dates, [0]*len(stockout_dates), color='red', s=20,
                      zorder=5, label=f'Stockouts ({len(stockout_dates)}d)')
        ax.set_ylabel('Loaves')
        ax.set_title(f'Inventory Level | Stockout: {stockout_pct:.1f}%')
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
        return_dates_plot = [r['date'] for r in self.daily_records if r['returns_processed'] > 0]
        return_vals = [r['returns_processed'] for r in self.daily_records if r['returns_processed'] > 0]
        if return_dates_plot:
            ax.bar(return_dates_plot, return_vals, color='red', alpha=0.7, width=1,
                  label=f'Returns ({self.total_returned} total)')
        ax.set_ylabel('Loaves Returned')
        ax.set_title(f'Returns (Tue/Fri) | Total: {self.total_returned} ({return_rate:.1f}%)')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        ax = axes[5]
        window = 30
        running_rate = []
        for i in range(len(self.daily_records)):
            start = max(0, i - window + 1)
            chunk = self.daily_records[start:i+1]
            ret = sum(r['returns_processed'] for r in chunk)
            deliv = sum(r['delivery'] for r in chunk)
            rate = (ret / max(1, deliv)) * 100
            running_rate.append(rate)
        ax.plot(dates, running_rate, 'darkorange', linewidth=2, label='30-day Rolling Return Rate %')
        ax.axhline(y=1, color='green', linestyle='--', alpha=0.7, label='1% target')
        ax.axhline(y=3, color='green', linestyle='--', alpha=0.7, label='3% target')
        ax.fill_between(dates, 1, 3, alpha=0.15, color='green', label='Healthy zone')
        ax.set_ylabel('Return Rate %')
        ax.set_title(f'Rolling Return Rate | Final: {return_rate:.1f}%')
        ax.legend(loc='upper right', fontsize=8)
        ax.grid(axis='y', alpha=0.3)

        ax = axes[6]
        monthly_mults = [r['monthly_mult'] for r in self.daily_records]
        ax.plot(dates, monthly_mults, 'purple', linewidth=2, label='Monthly Multiplier')
        ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5, label='Baseline')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m > 1.0 for m in monthly_mults], color='red', label='High season')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m < 1.0 for m in monthly_mults], color='blue', label='Low season')
        ax.set_ylabel('Multiplier')
        ax.set_title('Seasonal Demand Multiplier')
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


if __name__ == "__main__":
    matplotlib.use('Agg')

    parser = argparse.ArgumentParser(description='Rye Bread Simulator v9.0 (TF 9)')
    parser.add_argument('--days', type=int, default=365)
    parser.add_argument('--start', type=str, default='2025-01-01')
    parser.add_argument('--sku', default='500107')
    parser.add_argument('--store', default='70012004')
    parser.add_argument('--output', default='./charts')
    parser.add_argument('--verbose', action='store_true', default=True)
    parser.add_argument('--day-by-day', action='store_true', default=False)
    parser.add_argument('--day-by-day-month', type=int, default=None)
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--model', type=str, default=None, help='Path to .pt model file (overrides default)')

    args = parser.parse_args()

    load_mlp_model(args.model)

    if args.seed is not None:
        random.seed(args.seed)
        np.random.seed(args.seed)

    start_date = datetime.strptime(args.start, '%Y-%m-%d')
    sim = RyeSimulatorV8(
        simulation_days=args.days,
        start_date=start_date,
        sku=args.sku,
        store_id=args.store
    )
    results = sim.run(
        verbose=not args.quiet,
        day_by_day=args.day_by_day,
        day_by_day_month=args.day_by_day_month
    )

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    chart_path = output_dir / f"rye_sim_v90_{args.sku}_{args.days}d.png"
    sim.plot_results(save_path=str(chart_path))
    print(f"\n  Done. Charts saved to {output_dir}/")
