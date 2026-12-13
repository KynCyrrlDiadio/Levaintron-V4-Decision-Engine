#!/usr/bin/env python3
"""
Bread Delivery Simulation Game v8 - QUANT ALGORITHMS + CHAOS EVENTS
- 1-Year Simulation (365 days)
- Algorithmic trading techniques applied to inventory management
- Unpredictable CHAOS EVENTS (markets, politics, weather, behavior)
- DeepSeek Coder 33B AI with quant signal inputs

QUANT ALGORITHMS:
1. EMA Crossover (7-day fast / 21-day slow) - Trend detection
2. Mean Reversion - Stock targeting toward baseline
3. Bollinger Bands - Stock level boundaries
4. Safety Stock Formula - Minimum inventory floor
5. RSI-style Demand Pressure - Overbought/oversold signals

CHAOS EVENTS (Unpredictable):
- Supply chain disruptions
- Competitor flash sales
- Weather events (storms, heat waves)
- Economic shocks
- Social media viral moments
- Political events
- Random behavioral shifts

"Markets and Politics... essentially behavioral trends that are random 
which is what nature and all of its chaos ought to be, just random.."
"""

import math
import random
import json
from datetime import datetime, timedelta
from collections import defaultdict, deque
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


class QuantSignals:
    """Algorithmic trading signals adapted for bread inventory"""
    
    def __init__(self):
        self.sales_history = deque(maxlen=30)
        self.stock_history = deque(maxlen=30)
        self.return_history = deque(maxlen=30)
        
    def update(self, daily_sales: int, current_stock: int, return_rate: float):
        """Update signal histories with today's data"""
        self.sales_history.append(daily_sales)
        self.stock_history.append(current_stock)
        self.return_history.append(return_rate)
    
    def ema(self, data: List[float], period: int) -> float:
        """Calculate Exponential Moving Average"""
        if len(data) < period:
            return sum(data) / len(data) if data else 0
        
        multiplier = 2 / (period + 1)
        ema_value = sum(data[:period]) / period
        
        for price in data[period:]:
            ema_value = (price * multiplier) + (ema_value * (1 - multiplier))
        
        return ema_value
    
    def get_ema_crossover_signal(self) -> Dict:
        """
        EMA Crossover Strategy:
        - Fast EMA (7-day) crosses above Slow EMA (21-day) = BUY (increase orders)
        - Fast EMA crosses below Slow EMA = SELL (decrease orders)
        """
        if len(self.sales_history) < 7:
            return {'signal': 'neutral', 'fast_ema': 0, 'slow_ema': 0}
        
        sales = list(self.sales_history)
        fast_ema = self.ema(sales, 7)
        slow_ema = self.ema(sales, min(21, len(sales)))
        
        if fast_ema > slow_ema * 1.1:
            signal = 'bullish'  # Demand rising - increase orders
        elif fast_ema < slow_ema * 0.9:
            signal = 'bearish'  # Demand falling - decrease orders
        else:
            signal = 'neutral'
        
        return {
            'signal': signal,
            'fast_ema': round(fast_ema, 2),
            'slow_ema': round(slow_ema, 2),
            'spread': round(fast_ema - slow_ema, 2)
        }
    
    def get_mean_reversion_signal(self, current_stock: int, target_stock: int = 30) -> Dict:
        """
        Mean Reversion Strategy:
        - Stock deviates from target = revert back
        - Larger deviation = stronger signal
        """
        deviation = current_stock - target_stock
        deviation_pct = (deviation / target_stock) * 100
        
        if deviation > 20:
            signal = 'overbought'  # Too much stock - decrease orders
            strength = min(100, deviation_pct)
        elif deviation < -15:
            signal = 'oversold'  # Too little stock - increase orders
            strength = min(100, abs(deviation_pct))
        else:
            signal = 'fair_value'
            strength = 0
        
        return {
            'signal': signal,
            'current': current_stock,
            'target': target_stock,
            'deviation': deviation,
            'strength': round(strength, 1)
        }
    
    def get_bollinger_bands(self) -> Dict:
        """
        Bollinger Bands for stock levels:
        - Upper band = mean + 2*std (overstock warning)
        - Lower band = mean - 2*std (stockout warning)
        """
        if len(self.stock_history) < 10:
            return {'upper': 60, 'middle': 30, 'lower': 10, 'signal': 'neutral'}
        
        stocks = list(self.stock_history)
        mean = sum(stocks) / len(stocks)
        variance = sum((x - mean) ** 2 for x in stocks) / len(stocks)
        std = math.sqrt(variance)
        
        upper = mean + 2 * std
        lower = max(5, mean - 2 * std)
        current = stocks[-1]
        
        if current > upper:
            signal = 'above_upper'  # Overstock
        elif current < lower:
            signal = 'below_lower'  # Stockout risk
        else:
            signal = 'within_bands'
        
        return {
            'upper': round(upper, 1),
            'middle': round(mean, 1),
            'lower': round(lower, 1),
            'current': current,
            'signal': signal
        }
    
    def get_safety_stock(self, service_level: float = 0.95, lead_time_days: int = 2) -> int:
        """
        Safety Stock Formula:
        SS = Z × σ × √(Lead Time)
        
        Z = 1.65 for 95% service level
        σ = standard deviation of daily demand
        """
        if len(self.sales_history) < 7:
            return 10  # Default safety stock
        
        sales = list(self.sales_history)
        mean_demand = sum(sales) / len(sales)
        variance = sum((x - mean_demand) ** 2 for x in sales) / len(sales)
        std_demand = math.sqrt(variance)
        
        z_score = 1.65 if service_level >= 0.95 else 1.28
        safety_stock = z_score * std_demand * math.sqrt(lead_time_days)
        
        return max(5, int(safety_stock))
    
    def get_rsi_demand_pressure(self) -> Dict:
        """
        RSI-style indicator for demand pressure:
        - High RSI (>70) = demand overheated, expect pullback
        - Low RSI (<30) = demand depressed, expect recovery
        """
        if len(self.sales_history) < 14:
            return {'rsi': 50, 'signal': 'neutral'}
        
        sales = list(self.sales_history)
        gains = []
        losses = []
        
        for i in range(1, len(sales)):
            change = sales[i] - sales[i-1]
            if change > 0:
                gains.append(change)
                losses.append(0)
            else:
                gains.append(0)
                losses.append(abs(change))
        
        avg_gain = sum(gains[-14:]) / 14
        avg_loss = sum(losses[-14:]) / 14
        
        if avg_loss == 0:
            rsi = 100
        else:
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))
        
        if rsi > 70:
            signal = 'overbought'
        elif rsi < 30:
            signal = 'oversold'
        else:
            signal = 'neutral'
        
        return {'rsi': round(rsi, 1), 'signal': signal}
    
    def get_all_signals(self, current_stock: int) -> Dict:
        """Aggregate all quant signals"""
        return {
            'ema_crossover': self.get_ema_crossover_signal(),
            'mean_reversion': self.get_mean_reversion_signal(current_stock),
            'bollinger': self.get_bollinger_bands(),
            'safety_stock': self.get_safety_stock(),
            'rsi': self.get_rsi_demand_pressure()
        }


class ChaosEngine:
    """
    Unpredictable events that no algorithm can predict.
    "Markets and Politics... essentially behavioral trends that are random"
    """
    
    CHAOS_EVENTS = [
        {
            'name': 'supply_chain_disruption',
            'description': 'Bakery truck breakdown - no delivery today',
            'probability': 0.02,
            'effect': 'skip_delivery',
            'duration': 1
        },
        {
            'name': 'competitor_flash_sale',
            'description': 'Competitor 50% off bread sale - demand crashes',
            'probability': 0.01,
            'effect': 'demand_crash',
            'multiplier': 0.3,
            'duration': 3
        },
        {
            'name': 'viral_recipe',
            'description': 'Viral TikTok recipe uses this bread - demand spikes!',
            'probability': 0.008,
            'effect': 'demand_spike',
            'multiplier': 2.5,
            'duration': 5
        },
        {
            'name': 'heat_wave',
            'description': 'Extreme heat - people avoid hot sandwiches',
            'probability': 0.015,
            'effect': 'demand_drop',
            'multiplier': 0.6,
            'duration': 4
        },
        {
            'name': 'cold_snap',
            'description': 'Cold snap - comfort food demand rises',
            'probability': 0.015,
            'effect': 'demand_spike',
            'multiplier': 1.4,
            'duration': 3
        },
        {
            'name': 'economic_news',
            'description': 'Economic uncertainty - consumers stockpile basics',
            'probability': 0.005,
            'effect': 'demand_spike',
            'multiplier': 1.8,
            'duration': 7
        },
        {
            'name': 'health_scare',
            'description': 'Gluten-free trend goes viral - bread demand drops',
            'probability': 0.003,
            'effect': 'demand_crash',
            'multiplier': 0.5,
            'duration': 14
        },
        {
            'name': 'local_event',
            'description': 'Big local event (game, festival) - demand spikes',
            'probability': 0.02,
            'effect': 'demand_spike',
            'multiplier': 1.6,
            'duration': 2
        },
        {
            'name': 'power_outage',
            'description': 'Store power outage - no sales today',
            'probability': 0.005,
            'effect': 'no_sales',
            'duration': 1
        },
        {
            'name': 'random_walk',
            'description': 'Unexplained behavioral shift',
            'probability': 0.03,
            'effect': 'random_shift',
            'multiplier_range': (0.7, 1.5),
            'duration': 2
        }
    ]
    
    def __init__(self):
        self.active_events = []
        self.event_log = []
    
    def check_for_chaos(self, day: int, current_date: datetime) -> List[Dict]:
        """Roll the dice for chaos events"""
        new_events = []
        
        for event_template in self.CHAOS_EVENTS:
            if random.random() < event_template['probability']:
                event = event_template.copy()
                event['start_day'] = day
                event['end_day'] = day + event['duration']
                event['start_date'] = current_date
                
                if event['effect'] == 'random_shift':
                    event['multiplier'] = random.uniform(*event['multiplier_range'])
                
                new_events.append(event)
                self.active_events.append(event)
                self.event_log.append({
                    'day': day,
                    'date': current_date,
                    'event': event['name'],
                    'description': event['description']
                })
        
        self.active_events = [e for e in self.active_events if e['end_day'] > day]
        
        return new_events
    
    def get_demand_multiplier(self, day: int) -> float:
        """Get combined demand multiplier from all active events"""
        multiplier = 1.0
        
        for event in self.active_events:
            if event['start_day'] <= day < event['end_day']:
                if 'multiplier' in event:
                    multiplier *= event['multiplier']
        
        return multiplier
    
    def should_skip_delivery(self, day: int) -> bool:
        """Check if delivery should be skipped due to chaos"""
        for event in self.active_events:
            if event['effect'] == 'skip_delivery' and event['start_day'] <= day < event['end_day']:
                return True
        return False
    
    def should_skip_sales(self, day: int) -> bool:
        """Check if sales should be zero due to chaos"""
        for event in self.active_events:
            if event['effect'] == 'no_sales' and event['start_day'] <= day < event['end_day']:
                return True
        return False


class QuantBreadOperator:
    """AI operator enhanced with quant signals"""
    
    def __init__(self, model='deepseek-coder:33b-instruct'):
        self.model = model
        self.available = QWEN_AVAILABLE
        self.decision_history = []
        self.modified_dates = set()
        self.quant = QuantSignals()
    
    def _get_seasonal_info(self, current_day: int, start_date: datetime) -> Dict:
        """Calculate seasonal demand (INVERTED for bread - winter peak)"""
        current_date = start_date + timedelta(days=current_day)
        day_of_year = current_date.timetuple().tm_yday
        
        seasonal_multiplier = 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi/2)
        
        month = current_date.month
        if month in [11, 12, 1, 2]:
            season, demand_level, recommended_base = 'winter', 'peak', 10
        elif month in [3, 4, 5]:
            season, demand_level = 'spring', 'falling'
            recommended_base = 10 if month == 3 else (7 if month == 4 else 5)
        elif month in [6, 7, 8]:
            season, demand_level, recommended_base = 'summer', 'low', 5
        else:
            season, demand_level = 'fall', 'rising'
            recommended_base = 5 if month == 9 else 10
        
        return {
            'season': season,
            'demand_level': demand_level,
            'seasonal_multiplier': seasonal_multiplier,
            'recommended_base': recommended_base,
            'month': current_date.strftime('%B')
        }
    
    def _build_quant_prompt(self, observable_data: Dict, quant_signals: Dict) -> str:
        """Build prompt with quant signals for AI"""
        seasonal = observable_data.get('seasonal_info', {})
        ema = quant_signals['ema_crossover']
        mr = quant_signals['mean_reversion']
        bb = quant_signals['bollinger']
        rsi = quant_signals['rsi']
        safety = quant_signals['safety_stock']
        
        return f"""BREAD ORDERING DECISION - QUANT ENHANCED

CURRENT STATE:
- Day: {observable_data['current_day']}
- Stock: {observable_data['current_stock']} loaves
- Return Rate (14-day): {observable_data.get('biweekly_return_rate', 0):.1f}%
- Season: {seasonal.get('season', 'unknown').upper()} ({seasonal.get('demand_level', 'unknown')})

QUANT SIGNALS:
1. EMA CROSSOVER: {ema['signal'].upper()}
   - Fast EMA (7d): {ema['fast_ema']} | Slow EMA (21d): {ema['slow_ema']}
   - Interpretation: {'Demand rising - consider increasing' if ema['signal'] == 'bullish' else 'Demand falling - consider decreasing' if ema['signal'] == 'bearish' else 'Trend neutral'}

2. MEAN REVERSION: {mr['signal'].upper()}
   - Current: {mr['current']} | Target: {mr['target']} | Deviation: {mr['deviation']:+d}
   - Interpretation: {'Stock too high - reduce orders' if mr['signal'] == 'overbought' else 'Stock too low - increase orders' if mr['signal'] == 'oversold' else 'Stock at fair value'}

3. BOLLINGER BANDS: {bb['signal'].upper()}
   - Upper: {bb['upper']} | Middle: {bb['middle']} | Lower: {bb['lower']}
   - Interpretation: {'OVERSTOCK WARNING' if bb['signal'] == 'above_upper' else 'STOCKOUT RISK' if bb['signal'] == 'below_lower' else 'Within normal range'}

4. RSI DEMAND PRESSURE: {rsi['rsi']} ({rsi['signal'].upper()})
   - Interpretation: {'Demand overheated - expect pullback' if rsi['signal'] == 'overbought' else 'Demand depressed - expect recovery' if rsi['signal'] == 'oversold' else 'Demand balanced'}

5. SAFETY STOCK: {safety} loaves minimum

UPCOMING DELIVERIES (4th onward editable):
{json.dumps(observable_data['upcoming_schedule'][:8], indent=2)}

TARGET: 10-15% return rate
CONSTRAINTS: Only 5 or 10 loaves per delivery

Based on the quant signals, recommend order adjustments.
Respond in JSON: {{"decisions": [{{"date": "YYYY-MM-DD", "new_qty": 5 or 10}}], "reasoning": "..."}}
If no changes needed: {{"decisions": [], "reasoning": "maintaining current schedule"}}"""
    
    def get_decisions(self, observable_data: Dict, quant_signals: Dict) -> Tuple[List[Dict], str]:
        """Get AI decisions enhanced with quant signals"""
        if not self.available:
            return self._fallback_quant_decisions(observable_data, quant_signals)
        
        try:
            prompt = self._build_quant_prompt(observable_data, quant_signals)
            response = ollama.chat(
                model=self.model,
                messages=[{'role': 'user', 'content': prompt}]
            )
            
            response_text = response['message']['content']
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            
            if json_start >= 0 and json_end > json_start:
                result = json.loads(response_text[json_start:json_end])
                decisions = result.get('decisions', [])
                reasoning = result.get('reasoning', 'AI decision')
                
                valid_decisions = []
                for d in decisions:
                    if 'date' in d and 'new_qty' in d:
                        valid_decisions.append(d)
                
                return valid_decisions, f"AI: {reasoning}"
            
        except Exception as e:
            print(f"AI error: {e}, using quant fallback")
        
        return self._fallback_quant_decisions(observable_data, quant_signals)
    
    def _fallback_quant_decisions(self, observable_data: Dict, quant_signals: Dict) -> Tuple[List[Dict], str]:
        """Rule-based fallback using quant signals"""
        decisions = []
        editable = observable_data.get('editable_dates', [])
        
        if not editable:
            return [], "No editable dates"
        
        ema = quant_signals['ema_crossover']
        mr = quant_signals['mean_reversion']
        bb = quant_signals['bollinger']
        rsi = quant_signals['rsi']
        
        bullish_signals = 0
        bearish_signals = 0
        
        if ema['signal'] == 'bullish':
            bullish_signals += 1
        elif ema['signal'] == 'bearish':
            bearish_signals += 1
        
        if mr['signal'] == 'oversold':
            bullish_signals += 1
        elif mr['signal'] == 'overbought':
            bearish_signals += 1
        
        if bb['signal'] == 'below_lower':
            bullish_signals += 1
        elif bb['signal'] == 'above_upper':
            bearish_signals += 1
        
        if rsi['signal'] == 'oversold':
            bullish_signals += 1
        elif rsi['signal'] == 'overbought':
            bearish_signals += 1
        
        if bullish_signals >= 2:
            for date_str, current_qty in editable[:2]:
                if current_qty < 10:
                    decisions.append({'date': date_str, 'new_qty': 10})
            reason = f"BULLISH ({bullish_signals} signals) - increasing orders"
        elif bearish_signals >= 2:
            for date_str, current_qty in editable[:2]:
                if current_qty > 5:
                    decisions.append({'date': date_str, 'new_qty': 5})
            reason = f"BEARISH ({bearish_signals} signals) - decreasing orders"
        else:
            reason = "Mixed signals - maintaining schedule"
        
        return decisions, reason


class BreadSimulationV8:
    """v8: Quant Algorithms + Chaos Events"""
    
    def __init__(self, total_days=365, use_ai=True, chaos_enabled=True):
        self.total_days = total_days
        self.use_ai = use_ai
        self.chaos_enabled = chaos_enabled
        
        self.start_date = datetime(2026, 1, 26)
        self.current_date = self.start_date
        self.day = 0
        
        self.shelf_life = 12
        self.default_quantity = 10
        self.initial_quantity = 10
        self.initial_learning_days = 14
        
        self.inventory = []
        self.scheduled_deliveries = {}
        self.base_schedule = {}
        self.observed_returns = []
        
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        
        self.hidden_sales_trend = self._generate_hidden_sales()
        self._schedule_initial_deliveries()
        
        self.ai_operator = QuantBreadOperator() if use_ai else None
        self.quant = QuantSignals()
        self.chaos = ChaosEngine() if chaos_enabled else None
        
        self.ai_decisions = []
        self.daily_stats = []
        self.chaos_events_log = []
    
    def _generate_hidden_sales(self) -> List[int]:
        """Generate hidden sales with INVERTED seasonal (winter peak)"""
        sales = []
        base_sales = 4
        amplitude = 3
        
        for day in range(self.total_days):
            day_of_year = (self.start_date + timedelta(days=day)).timetuple().tm_yday
            seasonal = 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi/2)
            
            week = day // 7
            short_trend = 1.0 + 0.3 * math.sin(2 * math.pi * week / 8)
            
            daily_sales = base_sales + amplitude * short_trend * seasonal
            noise = random.uniform(-2, 2)
            daily_sales = max(0, int(daily_sales + noise))
            
            if random.random() < 0.03:
                daily_sales = 0
            elif random.random() < 0.02:
                daily_sales = int(daily_sales * 2)
            
            sales.append(daily_sales)
        
        return sales
    
    def _is_delivery_day(self, date):
        return date.weekday() in [0, 1, 3, 4]
    
    def _schedule_initial_deliveries(self, weeks=60):
        check_date = self.current_date
        for day_offset in range(weeks * 7):
            if self._is_delivery_day(check_date):
                qty = self.initial_quantity if day_offset < self.initial_learning_days else self.default_quantity
                self.scheduled_deliveries[check_date] = qty
                self.base_schedule[check_date] = qty
            check_date += timedelta(days=1)
    
    def _get_upcoming_delivery_dates(self, count=15):
        dates = []
        check_date = self.current_date
        while len(dates) < count:
            if self._is_delivery_day(check_date):
                dates.append(check_date)
            check_date += timedelta(days=1)
        return dates
    
    def _get_editable_dates(self):
        upcoming = self._get_upcoming_delivery_dates(15)
        return upcoming[3:] if len(upcoming) > 3 else []
    
    def get_current_stock(self):
        return sum(b['remaining'] for b in self.inventory if b['status'] == 'in_stock')
    
    def deliver_bread(self):
        if self.chaos and self.chaos.should_skip_delivery(self.day):
            return 0
        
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
        if self.chaos and self.chaos.should_skip_sales(self.day):
            return 0
        
        base_sales = self.hidden_sales_trend[self.day]
        
        if self.chaos:
            chaos_multiplier = self.chaos.get_demand_multiplier(self.day)
            base_sales = int(base_sales * chaos_multiplier)
        
        remaining_to_sell = base_sales
        actual_sold = 0
        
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
        
        self.quant.update(actual_sold, self.get_current_stock(), 
                          self._get_current_return_rate())
        
        return actual_sold
    
    def _get_current_return_rate(self) -> float:
        if self.total_delivered == 0:
            return 0.0
        return (self.total_returned / self.total_delivered) * 100
    
    def check_expiry(self):
        returns_today = 0
        
        for batch in self.inventory:
            if batch['status'] == 'in_stock' and batch['expiry'] <= self.current_date:
                batch['status'] = 'expired'
                returned = batch['remaining']
                returns_today += returned
                self.total_returned += returned
                
                return_pct = (returned / batch['original_qty']) * 100 if batch['original_qty'] > 0 else 0
                
                self.observed_returns.append({
                    'date': self.current_date,
                    'batch_delivered': batch['delivered'],
                    'original_qty': batch['original_qty'],
                    'sold': batch['sold'],
                    'returned': returned,
                    'return_pct': return_pct
                })
        
        return returns_today
    
    def _get_biweekly_return_rate(self) -> float:
        if not self.observed_returns:
            return 0.0
        
        two_weeks_ago = self.current_date - timedelta(days=14)
        biweekly_returns = [r for r in self.observed_returns if r['date'] >= two_weeks_ago]
        
        if not biweekly_returns:
            biweekly_returns = self.observed_returns[-6:] if len(self.observed_returns) >= 6 else self.observed_returns
        
        total_delivered = sum(r['original_qty'] for r in biweekly_returns)
        total_returned = sum(r['returned'] for r in biweekly_returns)
        
        if total_delivered == 0:
            return 0.0
        
        return (total_returned / total_delivered) * 100
    
    def _get_seasonal_info(self):
        return self.ai_operator._get_seasonal_info(self.day, self.start_date) if self.ai_operator else {}
    
    def get_observable_data(self):
        biweekly_return_rate = self._get_biweekly_return_rate()
        
        editable_dates = self._get_editable_dates()
        editable_info = [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) 
                         for d in editable_dates[:8]]
        
        upcoming = self._get_upcoming_delivery_dates(8)
        upcoming_schedule = [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) 
                             for d in upcoming]
        
        return {
            'current_day': self.day,
            'current_stock': self.get_current_stock(),
            'biweekly_return_rate': biweekly_return_rate,
            'editable_dates': editable_info,
            'upcoming_schedule': upcoming_schedule,
            'seasonal_info': self._get_seasonal_info(),
            'num_observations': len(self.observed_returns)
        }
    
    def apply_ai_decisions(self, decisions: List[Dict], reason: str):
        for decision in decisions:
            try:
                target_date = datetime.strptime(decision['date'], '%Y-%m-%d')
            except ValueError:
                continue
            
            if target_date not in self.scheduled_deliveries:
                continue
            
            old_qty = self.scheduled_deliveries.get(target_date, 10)
            new_qty = decision.get('new_qty', old_qty)
            
            if new_qty not in [5, 10]:
                new_qty = 5 if new_qty < 7.5 else 10
            
            self.scheduled_deliveries[target_date] = new_qty
            
            self.ai_decisions.append({
                'day': self.day,
                'date': self.current_date,
                'target_date': target_date,
                'old_qty': old_qty,
                'new_qty': new_qty,
                'reason': reason
            })
    
    def record_daily_stats(self):
        self.daily_stats.append({
            'day': self.day,
            'date': self.current_date,
            'stock': self.get_current_stock(),
            'delivered': self.total_delivered,
            'sold': self.total_sold,
            'returned': self.total_returned,
            'return_rate': self._get_current_return_rate()
        })
    
    def run_simulation(self, verbose=True):
        print("\n" + "="*70)
        print("   BREAD SIMULATION v8 - QUANT ALGORITHMS + CHAOS")
        print("="*70)
        print(f"Duration: {self.total_days} days")
        print(f"AI Operator: {'Quant-Enhanced DeepSeek 33B' if self.use_ai and QWEN_AVAILABLE else 'Quant Rule-Based'}")
        print(f"Chaos Events: {'ENABLED' if self.chaos_enabled else 'DISABLED'}")
        print(f"Target Return Rate: 10-15%")
        print("="*70)
        
        for self.day in range(self.total_days):
            if self.chaos:
                new_chaos = self.chaos.check_for_chaos(self.day, self.current_date)
                for event in new_chaos:
                    if verbose:
                        print(f"\n  ⚡ CHAOS: {event['description']}")
                    self.chaos_events_log.append(event)
            
            if self._is_delivery_day(self.current_date):
                delivered = self.deliver_bread()
            
            sold = self.process_daily_sales()
            returns = self.check_expiry()
            
            if returns > 0 and verbose:
                print(f"Day {self.day} ({self.current_date.strftime('%b %d')}): EXPIRY - {returns} returned")
            
            if self.day >= 14 and self.day % 3 == 0 and self.use_ai:
                observable = self.get_observable_data()
                quant_signals = self.quant.get_all_signals(self.get_current_stock())
                
                if self.ai_operator:
                    decisions, reason = self.ai_operator.get_decisions(observable, quant_signals)
                    
                    if decisions:
                        self.apply_ai_decisions(decisions, reason)
                        if verbose:
                            print(f"  {reason}")
                            for d in decisions:
                                print(f"      {d['date']} -> {d['new_qty']} loaves")
            
            self.record_daily_stats()
            
            if self.day % 30 == 29 and verbose:
                month = self.day // 30
                stock = self.get_current_stock()
                rate = self._get_current_return_rate()
                print(f"\n--- Month {month} ({self.current_date.strftime('%b %Y')}) ---")
                print(f"Stock: {stock} | Delivered: {self.total_delivered} | Sold: {self.total_sold} | Returned: {self.total_returned} | Return Rate: {rate:.1f}%")
            
            self.current_date += timedelta(days=1)
        
        self._print_final_report()
        self._generate_graphs()
    
    def _print_final_report(self):
        final_rate = self._get_current_return_rate()
        
        if 10 <= final_rate <= 15:
            grade, comment = 'A+', 'PERFECT! Optimal balance.'
        elif 8 <= final_rate < 10 or 15 < final_rate <= 18:
            grade, comment = 'A', 'Excellent performance.'
        elif 5 <= final_rate < 8 or 18 < final_rate <= 20:
            grade, comment = 'B', 'Good, minor adjustments needed.'
        else:
            grade, comment = 'C', 'Needs improvement.'
        
        zero_stock_days = [s for s in self.daily_stats if s['stock'] == 0]
        
        print("\n" + "="*70)
        print("   FINAL SIMULATION REPORT - QUANT + CHAOS")
        print("="*70)
        print(f"Days Simulated: {self.total_days}")
        print(f"Total Delivered: {self.total_delivered}")
        print(f"Total Sold: {self.total_sold}")
        print(f"Total Returned: {self.total_returned}")
        print(f"\nFinal Return Rate: {final_rate:.1f}%")
        print(f"Sell-Through Rate: {(self.total_sold/self.total_delivered*100) if self.total_delivered else 0:.1f}%")
        print(f"\n{'='*40}")
        print(f"GRADE: {grade}")
        print(f"Comment: {comment}")
        print(f"\nAI Decisions Made: {len(self.ai_decisions)}")
        print(f"Chaos Events: {len(self.chaos_events_log)}")
        print(f"Zero-Stock Days: {len(zero_stock_days)} ({len(zero_stock_days)/self.total_days*100:.1f}%)")
        
        if self.chaos_events_log:
            print(f"\n{'='*40}")
            print("CHAOS EVENTS LOG:")
            for event in self.chaos_events_log[:10]:
                print(f"  Day {event['start_day']}: {event['name']} - {event['description']}")
            if len(self.chaos_events_log) > 10:
                print(f"  ... and {len(self.chaos_events_log) - 10} more events")
    
    def _generate_graphs(self):
        fig, axes = plt.subplots(5, 1, figsize=(14, 16))
        fig.suptitle('Bread Simulation v8 - Quant + Chaos', fontsize=14, fontweight='bold')
        
        dates = [s['date'] for s in self.daily_stats]
        stocks = [s['stock'] for s in self.daily_stats]
        returns = [s['return_rate'] for s in self.daily_stats]
        
        ax1 = axes[0]
        ax1.fill_between(dates, stocks, alpha=0.3)
        ax1.plot(dates, stocks, linewidth=1)
        ax1.axhline(y=60, color='r', linestyle='--', alpha=0.5, label='Overstock')
        ax1.axhline(y=30, color='orange', linestyle='--', alpha=0.5, label='Target')
        ax1.set_ylabel('Stock Level')
        ax1.set_title('Daily Stock Levels')
        ax1.legend()
        
        ax2 = axes[1]
        ax2.bar(dates, self.hidden_sales_trend[:len(dates)], alpha=0.5, color='green')
        ax2.set_ylabel('Units Sold')
        ax2.set_title('Hidden Sales Trend (Revealed Post-Simulation)')
        
        ax3 = axes[2]
        ax3.plot(dates, returns, color='red', linewidth=1)
        ax3.axhline(y=10, color='green', linestyle='--', alpha=0.5)
        ax3.axhline(y=15, color='green', linestyle='--', alpha=0.5)
        ax3.fill_between(dates, 10, 15, alpha=0.2, color='green', label='Target Zone')
        ax3.set_ylabel('Return Rate %')
        ax3.set_title('Return Rate Over Time (Target: 10-15%)')
        ax3.legend()
        
        ax4 = axes[3]
        if self.chaos_events_log:
            chaos_days = [e['start_day'] for e in self.chaos_events_log]
            chaos_names = [e['name'][:15] for e in self.chaos_events_log]
            ax4.scatter(chaos_days, [1]*len(chaos_days), s=100, c='red', marker='X')
            for i, (d, n) in enumerate(zip(chaos_days[:15], chaos_names[:15])):
                ax4.annotate(n, (d, 1), rotation=45, fontsize=8, ha='left')
        ax4.set_xlim(0, self.total_days)
        ax4.set_ylim(0, 2)
        ax4.set_ylabel('Events')
        ax4.set_title('Chaos Events Timeline')
        ax4.set_yticks([])
        
        ax5 = axes[4]
        if len(self.quant.sales_history) > 7:
            sales = list(self.quant.sales_history)
            fast_ema = [self.quant.ema(sales[:i+1], 7) for i in range(len(sales))]
            slow_ema = [self.quant.ema(sales[:i+1], min(21, i+1)) for i in range(len(sales))]
            ax5.plot(fast_ema, label='Fast EMA (7d)', color='blue')
            ax5.plot(slow_ema, label='Slow EMA (21d)', color='orange')
            ax5.legend()
        ax5.set_ylabel('EMA Value')
        ax5.set_title('EMA Crossover Signals')
        
        plt.tight_layout()
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'bread_simulation_v8_quant_{timestamp}.png'
        plt.savefig(filename, dpi=150, bbox_inches='tight')
        print(f"\nGraph saved: {filename}")
        plt.show()


if __name__ == '__main__':
    sim = BreadSimulationV8(
        total_days=365,
        use_ai=True,
        chaos_enabled=True
    )
    sim.run_simulation(verbose=True)
