#!/usr/bin/env python3
"""
Mock up Bread Rye 900G 500111 Delivery Simulation v8.5 - RETURNS-AWARE MLP + TUE/FRI RETURNS + 7-DAY LEAD

Product: Mock up Bread Rye 900G (500111)
Tray factor: 5 | Lead time: 7 days | Shelf life: 12 days
Order classes: [0, 5, 10, 15, 20] (skip, 1 tray, 2 trays, 3 trays, 4 trays)
Avg sales: 6.05/day (range ~5.0-7.5, mild seasonal — 1.5x swing)

Features sent to MLP (8 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0
  [3] actual_sales_rate / 10.0
  [4] monthly_multiplier (~0.83-1.23)
  [5] is_holiday (0 or 1)
  [6] pipeline_incoming / 60.0
  [7] returns_rate / 20.0

Usage:
    python tests/real_data_simulation/simulator_500111.py --days 365 --start 2025-01-01
    python tests/real_data_simulation/simulator_500111.py --days 365 --start 2025-01-01 --seed 42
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

DB_URL = os.environ.get("DEMO_DATABASE_URL", "postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo")
sys.path.insert(0, str(PROJECT_ROOT))

MODEL_PATH = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models" / "500111.pt"

try:
    import torch
    import torch.nn as nn
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    print("WARNING: PyTorch not available")

MLP_AVAILABLE = False
_rye900_model = None
_model_input_size = 8

if TORCH_AVAILABLE and MODEL_PATH.exists():
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "Application_env" / "ai_orchestrator"))
        from mlp_engine.mlp_model import BreadMLP

        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        checkpoint = torch.load(str(MODEL_PATH), map_location=device, weights_only=False)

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

        # Detect num_classes from output layer
        _model_num_classes = 5  # [0, 5, 10, 15, 20]
        if 'output.weight' in state_dict:
            _model_num_classes = state_dict['output.weight'].shape[0]

        _rye900_model = BreadMLP(input_size=_model_input_size, num_classes=_model_num_classes)
        _rye900_model.load_state_dict(state_dict)
        _rye900_model.to(device)
        _rye900_model.eval()
        params = sum(p.numel() for p in _rye900_model.parameters())
        print(f"Mock up Rye 900G MLP: Loaded model with {params:,} parameters on {device} ({_model_input_size} inputs)")
        MLP_AVAILABLE = True
    except Exception as e:
        print(f"Mock up Rye 900G MLP: Failed to load ({e}), using rule-based fallback")
        _rye900_model = None
elif TORCH_AVAILABLE:
    print(f"Mock up Rye 900G MLP: Model not found at {MODEL_PATH}")
    print("  Train with: python scripts/train_mlp_500111.py --samples 100000 --epochs 1000 --gpu 1")
    print("  Using rule-based fallback...")


# ── Product-specific constants ────────────────────────────────────
LEAD_TIME_DAYS = 7
SHELF_LIFE_DAYS = 12
TRAY_FACTOR = 5
ORDER_CLASSES = [0, 5, 10, 15, 20]
SKU = '500111'
PRODUCT_NAME = 'Mock up Bread Rye 900G'
BASE_SALES = 6.05

# Normalization (must match PRODUCT_CONFIGS and training)
NORM_INVENTORY = 50.0
NORM_SALES = 10.0
NORM_PIPELINE = 60.0
NORM_RETURNS = 20.0

# Real seasonal multipliers from daily_sales_log
MONTHLY_MULTIPLIERS = {
    1: 0.92, 2: 0.92, 3: 0.93, 4: 0.92,
    5: 0.90, 6: 1.11, 7: 1.07, 8: 1.10,
    9: 0.83, 10: 0.84, 11: 1.23, 12: 1.01
}

DOW_MULTIPLIERS = {
    0: 0.99,  # Mon
    1: 1.11,  # Tue
    2: 0.88,  # Wed
    3: 0.97,  # Thu
    4: 1.06,  # Fri
    5: 0.96,  # Sat
    6: 1.02,  # Sun
}


def load_real_seasonal_data(sku=SKU, store_id='70012004'):
    """Load daily_forecast from PostgreSQL."""
    try:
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
    except Exception as e:
        print(f"  WARNING: Could not load daily_forecast ({e})")
        return None

    if not rows:
        print(f"  WARNING: No daily_forecast data for SKU {sku} — using hardcoded multipliers")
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
    """Get expected sales from forecast data, falling back to multipliers."""
    if forecast_data:
        d = current_date.date() if isinstance(current_date, datetime) else current_date
        entry = forecast_data.get(d)
        if entry:
            return entry['expected'], entry.get('monthly_mult', 1.0)

        month = current_date.month
        for k, v in forecast_data.items():
            if hasattr(k, 'month') and k.month == month:
                return v['expected'], v.get('monthly_mult', 1.0)

    return get_expected_sales_from_multipliers(current_date)


def get_expected_sales_from_multipliers(current_date):
    """Fallback: compute from hardcoded multipliers if no DB data."""
    month = current_date.month
    dow = current_date.weekday()
    monthly_mult = MONTHLY_MULTIPLIERS.get(month, 1.0)
    dow_mult = DOW_MULTIPLIERS.get(dow, 1.0)
    return round(BASE_SALES * monthly_mult * dow_mult, 1), monthly_mult


def simulate_actual_demand(expected_sales, monthly_mult):
    """Generate realistic demand with noise. Mild seasonal product."""
    if monthly_mult > 1.15:
        noise_std = 1.0  # Nov/Jun/Aug peaks — slightly more variable
    elif monthly_mult < 0.85:
        noise_std = 0.6  # Sep/Oct troughs — steady and low
    else:
        noise_std = 0.8  # Most of the year
    noise = random.gauss(0, noise_std)
    return max(0, round(expected_sales + noise))


class Rye900MLPOperator:
    """
    MLP operator for Mock up Rye 900G 500111 with per-date decisions.

    Order classes: [0, 5, 10, 15, 20]
    Normalization: inv/50, sales/10, pipeline/60, returns/20
    Lead time: 7 days
    """

    ORDER_CLASSES = ORDER_CLASSES
    MAX_CONSECUTIVE_CANCELS = 2

    def __init__(self):
        self.model = _rye900_model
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
            projected_stock / NORM_INVENTORY,
            delivery_date.weekday() / 6.0,
            expected_sales / NORM_SALES,
            actual_sales_rate / NORM_SALES,
            monthly_mult,
            1.0 if is_holiday else 0.0,
        ]

        if self.model_input_size >= 7:
            features.append(pipeline_for_date / NORM_PIPELINE)

        if self.model_input_size >= 8:
            features.append(returns_rate / NORM_RETURNS)

        while len(features) < self.model_input_size:
            features.append(0.0)
        features = features[:self.model_input_size]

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
        """Rule-based fallback matching data_generator_500111.py logic (7-day lead)."""
        effective_stock = projected_stock + pipeline_for_date
        effective_demand = max(0.5, expected_sales)
        days_eff = effective_stock / effective_demand
        peak_season = monthly_mult > 1.10
        slow_season = monthly_mult < 0.85
        moderate_season = not peak_season and not slow_season
        high_demand = effective_demand >= 6.5
        very_high_demand = effective_demand >= 7.5
        high_returns = returns_rate > 8.0
        very_high_returns = returns_rate > 12.0

        # ORDER 0: Well-stocked (tightened for 7-day lead, low season harder to cancel)
        if slow_season:
            cancel_stock = 65
            cancel_days = 11
        elif peak_season:
            cancel_stock = 60
            cancel_days = 9
        else:
            cancel_stock = 55
            cancel_days = 9
        if effective_stock > cancel_stock or days_eff > cancel_days:
            return 0, 0.85

        if very_high_returns and days_eff > 6:
            return 0, 0.80

        if projected_stock > 35 and pipeline_for_date > 25:
            return 0, 0.75

        # ORDER 20: Emergency / peak surge (aggressive for 7-day lead)
        if projected_stock == 0 and pipeline_for_date == 0:
            return 20, 0.90

        if projected_stock == 0 and pipeline_for_date < 10:
            return 20, 0.85

        if projected_stock < 5 and pipeline_for_date < 10:
            return 20, 0.80

        if peak_season and very_high_demand and days_eff < 4.0:
            return 20, 0.85

        if projected_stock < 5 and pipeline_for_date == 0:
            return 20, 0.80

        if days_eff < 3.0:
            return 20, 0.80

        # ORDER 15: Peak season standard / high-demand buffer
        if peak_season and very_high_demand and days_eff < 6.0:
            return 15, 0.80

        if peak_season and high_demand and days_eff < 5.5:
            return 15, 0.80

        if peak_season and days_eff < 5.0:
            return 15, 0.75

        if high_demand and days_eff < 4.5:
            return 15, 0.75

        # ORDER 10: Standard replenishment
        if projected_stock < 5 and pipeline_for_date >= 10:
            return 10, 0.80

        if projected_stock < 10 and pipeline_for_date < 15:
            return 10, 0.80

        if peak_season and days_eff < 5.5:
            return 10, 0.75

        if high_demand and days_eff < 5.0:
            return 10, 0.75

        if very_high_demand and days_eff < 5.5:
            return 10, 0.75

        if moderate_season and days_eff < 5.0:
            return 10, 0.75

        if slow_season and days_eff < 4.5:
            return 10, 0.75

        # ORDER 5: Light replenishment / fine-tuning
        if very_high_returns and days_eff > 4:
            return 5, 0.70

        if high_returns and days_eff > 5:
            return 5, 0.70

        if slow_season and days_eff > 4.5:
            return 5, 0.70

        trim_threshold = 7.5 if peak_season else 7.0
        if days_eff > trim_threshold:
            return 5, 0.70

        # Default: ORDER 10 for peak + moderate, ORDER 5 only for slow
        if peak_season or moderate_season:
            return 10, 0.65

        return 5, 0.65

    def _get_projected_stock(self, current_stock, days_ahead, daily_forecast,
                              scheduled_deliveries_before):
        consumed = daily_forecast * days_ahead
        projected = current_stock + scheduled_deliveries_before - consumed
        return max(0, int(projected))

    def _get_pipeline_after_date(self, delivery_schedule, target_date, window_days=7):
        """Pipeline window matches 7-day lead time."""
        total = 0
        for d in range(1, window_days + 1):
            check_date = target_date + timedelta(days=d)
            if check_date in delivery_schedule:
                total += delivery_schedule[check_date]
        return total

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        current_stock = observable_data.get('current_stock', 10)
        editable_dates = observable_data.get('editable_dates', [])
        current_date_str = observable_data.get('current_date', '2025-01-01')
        current_date = datetime.strptime(current_date_str, '%Y-%m-%d')
        actual_sales_rate = observable_data.get('actual_sales_rate', BASE_SALES)
        is_holiday = observable_data.get('is_holiday', False)
        pipeline_incoming = observable_data.get('pipeline_incoming', 0)
        delivery_schedule = observable_data.get('delivery_schedule', {})
        returns_rate = observable_data.get('returns_rate', 0.0)

        if current_stock == 0:
            self.consecutive_stockout_days += 1
        elif current_stock < 3:
            self.consecutive_stockout_days = max(1, self.consecutive_stockout_days)
        else:
            self.consecutive_stockout_days = 0

        critical_stockout = self.consecutive_stockout_days > 2 and pipeline_incoming < 10

        decisions = []
        changes_made = 0
        max_changes = 5 if critical_stockout else 4
        consecutive_cancels = 0
        reason_parts = []

        for date_info in editable_dates[:7]:
            if changes_made >= max_changes:
                break
            if not isinstance(date_info, (list, tuple)):
                continue

            delivery_date, current_qty = date_info[0], date_info[1]
            date_str = delivery_date.strftime('%Y-%m-%d') if hasattr(delivery_date, 'strftime') else str(delivery_date)

            # Allow re-visiting previously modified dates if current stock is low
            # or if expected demand is high (the MLP may need to bump orders back up)
            if date_str in self.modified_dates and not critical_stockout:
                if current_stock >= 15:
                    continue

            del_expected, del_mult = get_forecast_for_date(observable_data.get('forecast_data'), delivery_date)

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
                delivery_schedule, delivery_date, window_days=7
            )

            if critical_stockout:
                target_qty = 20
                reason_parts.append(f"EMERGENCY d{self.consecutive_stockout_days}")
            elif self.available and self.model is not None:
                mlp_decision, confidence = self._mlp_predict(
                    projected_stock, del_expected, actual_sales_rate,
                    del_mult, is_holiday, delivery_date, pipeline_after_date,
                    returns_rate
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 10
                    reason_parts.append(f"{date_str}: MLP->0 overridden->10 (sustain)")
                elif target_qty == 0 and projected_stock < 12 and del_expected > 5.0:
                    target_qty = 10
                    reason_parts.append(f"{date_str}: MLP->0 overridden->10 (low proj={projected_stock})")
                else:
                    reason_parts.append(f"{date_str}: ORDER {target_qty} (proj={projected_stock}, exp={del_expected:.1f}, ret={returns_rate:.1f}%)")
            else:
                mlp_decision, confidence = self._fallback_decision(
                    projected_stock, del_expected, del_mult, pipeline_after_date,
                    returns_rate
                )
                target_qty = mlp_decision

                if target_qty == 0 and consecutive_cancels >= self.MAX_CONSECUTIVE_CANCELS:
                    target_qty = 10
                elif target_qty == 0 and projected_stock < 12 and del_expected > 5.0:
                    target_qty = 10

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


class Rye900SimulatorV8:
    SHELF_LIFE_DAYS = SHELF_LIFE_DAYS

    def __init__(self, simulation_days=365, start_date=None, sku=SKU, store_id='70012004'):
        self.simulation_days = simulation_days
        self.start_date = start_date or datetime(2025, 1, 1)
        self.sku = sku
        self.store_id = store_id

        self.current_stock = 20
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

        self.pending_expired = 0

        self.operator = Rye900MLPOperator()

        print("  Loading real seasonal data from PostgreSQL...")
        self.forecast_data = load_real_seasonal_data(sku, store_id)
        if not self.forecast_data:
            print("  WARNING: Using hardcoded multipliers as fallback")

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
        """Initial standing orders: first 7 delivery slots at ORDER 20 (ramp-up),
        then ORDER 15 as default. 6.05/day × 7 days ÷ 4 deliveries = 10.6 min per
        delivery — ORDER 15 gives buffer for 7-day lead time variability."""
        seeded_count = 0
        for day in range(self.simulation_days + 30):
            date = self.start_date + timedelta(days=day)
            weekday = date.weekday()
            if weekday in [0, 1, 3, 4]:
                if seeded_count < LEAD_TIME_DAYS:
                    self.delivery_schedule[date] = 10
                    seeded_count += 1
                else:
                    self.delivery_schedule[date] = 10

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
        expected, monthly_mult = get_forecast_for_date(self.forecast_data, current_date)

        demand = simulate_actual_demand(expected, monthly_mult)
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
        elif month == 5 and current_date.weekday() == 0 and current_date.day >= 18 and current_date.day <= 24:
            is_holiday = True
        elif month == 9 and current_date.weekday() == 0 and current_date.day <= 7:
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

    def _print_quarterly_breakdown(self):
        if not self.daily_records:
            return

        month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                       'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

        print("\n" + "-" * 95)
        print("  MONTHLY BREAKDOWN")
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
            m_overstock = sum(1 for r in m_records if r['stock'] > 30)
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

    def run(self, verbose=True, day_by_day=False, day_by_day_month=None):
        method = "Mock up Rye 900G MLP" if MLP_AVAILABLE else "Rule-based fallback"
        input_str = f"{_model_input_size} features" if MLP_AVAILABLE else "8 features (fallback)"
        print("\n" + "=" * 65)
        print(f"  Mock up RYE 900G 500111 SIMULATION v8.5 - SEASONAL")
        print("=" * 65)
        print(f"  Product:   {PRODUCT_NAME}")
        print(f"  SKU:       {self.sku}")
        print(f"  Duration:  {self.simulation_days} days")
        print(f"  Start:     {self.start_date.strftime('%Y-%m-%d')}")
        print(f"  Store:     {self.store_id}")
        print(f"  Method:    {method} ({input_str})")
        print(f"  Classes:   {ORDER_CLASSES} (tray factor {TRAY_FACTOR})")
        print(f"  Lead Time: {LEAD_TIME_DAYS} days")
        print(f"  Shelf Life:{SHELF_LIFE_DAYS} days")
        print(f"  Returns:   Processed on Tuesday and Friday only")
        print(f"  Decisions: DAILY, PER-DATE (each delivery date gets its own forecast)")
        demand_src = "Real store data from daily_forecast table" if self.forecast_data else "Hardcoded multipliers (fallback)"
        print(f"  Demand:    {demand_src}")
        print(f"  Swing:     1.5x (Sep 5.0/day -> Nov 7.5/day)")
        if day_by_day:
            if day_by_day_month:
                month_names = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
                print(f"  Verbose:   DAY-BY-DAY logging for {month_names[day_by_day_month-1]}")
            else:
                print(f"  Verbose:   DAY-BY-DAY logging (all months)")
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
            if self.current_stock > 30:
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
                overstock_flag = " [OVER]" if self.current_stock > 30 else ""
                dlvr_str = f"+{delivery}" if delivery > 0 else "  -"
                ret_str = f"-{returns_processed}" if returns_processed > 0 else "  -"
                exp_str = f"-{daily_expired}" if daily_expired > 0 else "  -"
                lost_str = f"{lost_sales}" if lost_sales > 0 else " -"
                mlp_col = mlp_summary if mlp_summary else "-"

                print(f"  {day:>5} {date_str:>12} {dow:>4} | {dlvr_str:>4} {demand:>4} {sales:>4} "
                      f"{lost_str:>4} | {self.current_stock:>5}{stockout_flag}{overstock_flag} {pipeline:>4} {exp_str:>3} {ret_str:>3} "
                      f"| {expected:>6.1f} {mult:>5.2f} {returns_rate:>4.1f}% | {mlp_col}")

                if current_date.day == 1 and day > 0 and day_by_day_month is None:
                    print("  " + "." * 120)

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
        print(f"  SIMULATION RESULTS - Mock up RYE 900G 500111 v8.5")
        print("=" * 65)
        print(f"  Product:            {PRODUCT_NAME}")
        print(f"  Total Delivered:    {self.total_delivered} pcs")
        print(f"  Total Sold:         {self.total_sold} pcs")
        print(f"  Total Demand:       {self.total_demand} pcs")
        print(f"  Total Returned:     {self.total_returned} pcs (expired, processed Tue/Fri)")
        print(f"  Lost Sales:         {self.total_lost_sales} pcs (stockout missed sales)")
        print(f"  Return Rate:        {return_rate:.1f}% (Target: 1-3%)")
        print(f"  Fill Rate:          {fill_rate:.1f}% (Target: >95%)")
        print(f"  Stockout Days:      {self.stockout_days} of {self.simulation_days} ({stockout_pct:.1f}%)")
        print(f"  Overstock Days:     {self.overstock_days} of {self.simulation_days} ({overstock_pct:.1f}%) [>30 pcs]")
        print(f"  Order Cancellations: {self.operator.order_cancellations} (MLP chose ORDER 0)")
        print(f"  Order Reductions:   {self.operator.order_reductions} (MLP reduced qty)")
        print(f"  Final Stock:        {self.current_stock} pcs")
        print(f"  Lead Time:          {LEAD_TIME_DAYS} days")
        print(f"  Shelf Life:         {SHELF_LIFE_DAYS} days")
        print("=" * 65)

        self._print_quarterly_breakdown()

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
            print(f"  WARNING: {overstock_pct:.1f}% overstock days!")
        print("=" * 65)

        return results

    def plot_results(self, save_path=None, show=False):
        if not self.daily_records:
            return

        fig, axes = plt.subplots(7, 1, figsize=(18, 28), sharex=True)
        fig.suptitle(
            f'Mock up Rye 900G 500111 Inventory Simulation v8.5 - SEASONAL\n'
            f'{PRODUCT_NAME} | Store {self.store_id} | '
            f'{self.start_date.strftime("%b %Y")} - '
            f'{(self.start_date + timedelta(days=self.simulation_days)).strftime("%b %Y")} | '
            f'{self.simulation_days} days | Classes: {ORDER_CLASSES}',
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
        overstock_pct = (self.overstock_days / self.simulation_days) * 100

        # Panel 1: Demand pattern
        ax = axes[0]
        ax.plot(dates, expected_sales, 'r-', linewidth=2, label='Expected (seasonal)', alpha=0.8)
        ax.bar(dates, demands, alpha=0.4, color='blue', width=1, label='Actual Demand')
        ax.set_ylabel('Pcs/Day')
        ax.set_title('Seasonal Demand Pattern — 1.5x swing (Sep trough → Nov peak)')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        # Panel 2: MLP ordering decisions
        ax = axes[1]
        def delivery_color(d):
            if d == 0: return '#808080'
            if d == 5: return '#4A90D9'
            if d == 10: return '#4CAF50'
            if d == 15: return '#2196F3'
            if d == 20: return '#FF8C00'
            return '#DC143C'
        colors = [delivery_color(d) for d in deliveries]
        ax.bar(dates, deliveries, alpha=0.8, color=colors, width=1, edgecolor='none')
        cancel_dates = [dates[i] for i in range(len(deliveries))
                        if i > 0 and deliveries[i] == 0 and dates[i].weekday() in [0,1,3,4]]
        if cancel_dates:
            ax.scatter(cancel_dates, [0.3]*len(cancel_dates), marker='x', color='red',
                      s=30, zorder=5, label=f'Cancelled ({len(cancel_dates)})')
        ax.set_ylabel('Pcs')
        ax.set_title(f'MLP Ordering (0=cancel, 5=ltblue, 10=green, 15=blue, 20=orange) | '
                     f'Cancellations: {self.operator.order_cancellations}')
        ax.set_yticks([0, 5, 10, 15, 20])
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        # Panel 3: Inventory level
        ax = axes[2]
        ax.fill_between(dates, stocks, alpha=0.3, color='blue')
        ax.plot(dates, stocks, 'b-', linewidth=1, label='Current Stock')
        effective = [s + p for s, p in zip(stocks, pipelines)]
        ax.plot(dates, effective, 'g--', linewidth=1, alpha=0.6, label='Stock + Pipeline')
        ax.axhline(y=5, color='red', linestyle='--', alpha=0.5, label='Min Target (5)')
        ax.axhline(y=25, color='orange', linestyle='--', alpha=0.5, label='Max Target (25)')
        ax.axhline(y=30, color='purple', linestyle=':', alpha=0.3, label='Overstock (30)')
        stockout_dates = [r['date'] for r in self.daily_records if r['stock'] == 0]
        overstock_dates = [r['date'] for r in self.daily_records if r['stock'] > 30]
        if stockout_dates:
            ax.scatter(stockout_dates, [0]*len(stockout_dates), color='red', s=20,
                      zorder=5, label=f'Stockouts ({len(stockout_dates)}d)')
        if overstock_dates:
            overstock_vals = [r['stock'] for r in self.daily_records if r['stock'] > 30]
            ax.scatter(overstock_dates, overstock_vals, color='purple', s=10,
                      zorder=5, alpha=0.5, label=f'Overstock ({len(overstock_dates)}d)')
        ax.set_ylabel('Pcs')
        ax.set_title(f'Inventory Level | Stockout: {stockout_pct:.1f}% | Overstock: {overstock_pct:.1f}%')
        ax.legend(loc='upper right', fontsize=8)
        ax.grid(axis='y', alpha=0.3)

        # Panel 4: Sales
        ax = axes[3]
        ax.bar(dates, sales, alpha=0.7, color='green', width=1, label=f'Sold ({self.total_sold})')
        ax.set_ylabel('Pcs')
        fill = self.total_sold / max(1, self.total_demand) * 100
        ax.set_title(f'Daily Sales | Fill Rate: {fill:.1f}%')
        ax.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        # Panel 5: Returns
        ax = axes[4]
        return_dates_plot = [r['date'] for r in self.daily_records if r['returns_processed'] > 0]
        return_vals = [r['returns_processed'] for r in self.daily_records if r['returns_processed'] > 0]
        if return_dates_plot:
            ax.bar(return_dates_plot, return_vals, color='red', alpha=0.7, width=1,
                  label=f'Returns processed ({self.total_returned} total)')
        tue_fri_dates = [r['date'] for r in self.daily_records if r['is_returns_day']]
        ax.scatter(tue_fri_dates, [0.1]*len(tue_fri_dates), marker='|', color='gray',
                  s=20, alpha=0.3, label='Tue/Fri processing days')
        window = 30
        running_rate = []
        for i in range(len(self.daily_records)):
            start = max(0, i - window + 1)
            chunk = self.daily_records[start:i+1]
            ret = sum(r['returns_processed'] for r in chunk)
            deliv = sum(r['delivery'] for r in chunk)
            rate = (ret / max(1, deliv)) * 100
            running_rate.append(rate)
        ax2 = ax.twinx()
        ax2.plot(dates, running_rate, 'orange', linewidth=2, label='30-day Return Rate %')
        ax2.set_ylabel('Return Rate %', color='orange')
        ax2.axhline(y=3, color='green', linestyle=':', alpha=0.5, label='3% Target')
        ax2.axhline(y=1, color='blue', linestyle=':', alpha=0.5, label='1% Target')
        ax.set_ylabel('Pcs Returned')
        ax.set_title(f'Returns (Tue/Fri only) | Total: {self.total_returned} pcs ({return_rate:.1f}%)')
        if return_dates_plot:
            ax.legend(loc='upper left')
        ax2.legend(loc='upper right')
        ax.grid(axis='y', alpha=0.3)

        # Panel 6: Rolling return rate
        ax = axes[5]
        ax.plot(dates, running_rate, 'darkorange', linewidth=2, label='30-day Rolling Return Rate %')
        ax.axhline(y=1, color='green', linestyle='--', alpha=0.7, label='1% (lower target)')
        ax.axhline(y=3, color='green', linestyle='--', alpha=0.7, label='3% (upper target)')
        ax.axhline(y=5, color='red', linestyle='--', alpha=0.5, label='5% (high returns)')
        ax.axhline(y=8, color='darkred', linestyle='--', alpha=0.5, label='8% (very high)')
        ax.fill_between(dates, 1, 3, alpha=0.15, color='green', label='Healthy zone (1-3%)')
        ax.set_ylabel('Return Rate %')
        ax.set_title(f'Rolling Return Rate (MLP feature [7]) | Final: {return_rate:.1f}%')
        ax.legend(loc='upper right', fontsize=8)
        ax.grid(axis='y', alpha=0.3)

        # Panel 7: Seasonal multiplier
        ax = axes[6]
        monthly_mults = [r['monthly_mult'] for r in self.daily_records]
        ax.plot(dates, monthly_mults, 'purple', linewidth=2, label='Monthly Multiplier')
        ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.5, label='Baseline (1.0)')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m > 1.0 for m in monthly_mults], color='red', label='Above average')
        ax.fill_between(dates, monthly_mults, 1.0, alpha=0.2,
                        where=[m < 1.0 for m in monthly_mults], color='blue', label='Below average')
        ax.set_ylabel('Multiplier')
        ax.set_title('Seasonal Demand Multiplier — Mild Mock up Rye 900G Product (1.5x swing)')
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
            monthly[key]['returned'] += r['returns_processed']
            monthly[key]['days'] += 1
            if r['stock'] == 0:
                monthly[key]['stockout'] += 1
            if r['stock'] > 30:
                monthly[key]['overstock'] += 1

        months = sorted(monthly.keys())
        labels = [datetime.strptime(m, '%Y-%m').strftime('%b\n%Y') for m in months]

        fig, axes = plt.subplots(2, 1, figsize=(16, 10))
        fig.suptitle(f'Monthly Performance - Mock up Rye 900G 500111 - {PRODUCT_NAME}',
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
        ax.set_ylabel('Pcs')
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
        ax.axhline(y=3, color='green', linestyle='--', alpha=0.5, label='3% Target')
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel('Percentage')
        ax.set_title('Return Rate / Stockout Rate / Overstock Rate by Month')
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
    parser = argparse.ArgumentParser(description='Mock up Rye 900G 500111 Simulation v8.5')
    parser.add_argument('--days', type=int, default=365)
    parser.add_argument('--start', type=str, default='2025-01-01')
    parser.add_argument('--sku', default=SKU)
    parser.add_argument('--store', default='70012004')
    parser.add_argument('--output', default='./charts')
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--verbose', action='store_true', help='Day-by-day detailed logging')
    parser.add_argument('--verbose-month', type=int, default=None, help='Only verbose-log a specific month (1-12)')
    parser.add_argument('--seed', type=int, default=None)
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)
        np.random.seed(args.seed)

    if not args.show:
        matplotlib.use('Agg')

    start_date = datetime.strptime(args.start, '%Y-%m-%d')

    sim = Rye900SimulatorV8(
        simulation_days=args.days,
        start_date=start_date,
        sku=args.sku,
        store_id=args.store
    )

    results = sim.run(
        verbose=not args.quiet,
        day_by_day=args.verbose,
        day_by_day_month=args.verbose_month
    )

    output_dir = args.output
    sim.plot_results(
        save_path=f"{output_dir}/sim_v85_timeline_{args.sku}.png",
        show=args.show
    )
    sim.plot_monthly_summary(
        save_path=f"{output_dir}/sim_v85_monthly_{args.sku}.png",
        show=args.show
    )

    print(f"\n  Charts saved to {output_dir}/")
    print("  Done.")


if __name__ == "__main__":
    main()
