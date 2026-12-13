#!/usr/bin/env python3
"""
Bread Delivery Simulation Game - LLAMA v1
- 6-Month Simulation (182 days)
- Based on v7 with INVERTED seasonal patterns (winter peak, summer low)
- Meta Llama 3.1 8B AI operator for intelligent decision-making
- STRICT QUANTITY VALIDATION: All AI suggestions clamped to [0, 5, 10]
- Designed for: White bread, Whole wheat, English muffins

IMPROVEMENTS OVER v7:
1. Llama 3.1 8B model (fast, 4.9GB footprint)
2. Strict quantity validation - no more 3, 4, 7, 8, 9 hallucinations
3. Enhanced logging for AI decision validation
"""

import math
import random
import json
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


class LlamaBreadOperator:
    """Llama 3.1 8B AI operator for bread ordering decisions with STRICT validation"""
    
    def __init__(self, model='llama3.1:8b'):
        self.model = model
        self.available = QWEN_AVAILABLE
        self.decision_history = []
        self.modified_dates = set()  # Track dates that have been modified (cooldown)
        self.weekly_patterns = {}  # Store detected weekly patterns after day 30
    
    def _get_seasonal_info(self, current_day: int, start_date: datetime) -> Dict:
        """
        Calculate seasonal demand information based on day of year.
        v7: INVERTED for bread - peak in WINTER (holidays), trough in SUMMER.
        
        Returns dict with:
        - season: 'winter', 'spring', 'summer', 'fall'
        - demand_level: 'peak', 'falling', 'low', 'rising' (for bread)
        - seasonal_multiplier: 1.2 (winter) to 0.4 (summer)
        - recommended_base: suggested base order quantity
        """
        current_date = start_date + timedelta(days=current_day)
        day_of_year = current_date.timetuple().tm_yday
        
        # v7: INVERTED sine wave - winter peak, summer trough (for bread)
        seasonal_multiplier = 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi/2)
        
        month = current_date.month
        if month in [11, 12, 1, 2]:  # Nov-Feb = PEAK for bread (holidays!)
            season = 'winter'
            demand_level = 'peak'
            recommended_base = 10
        elif month in [3, 4, 5]:  # Spring = falling from holiday peak
            season = 'spring'
            demand_level = 'falling'
            # v7 FIX: Gradual transition - March=10, April=7, May=5
            if month == 3:
                recommended_base = 10
            elif month == 4:
                recommended_base = 7  # Transition month - not 5!
            else:
                recommended_base = 5
        elif month in [6, 7, 8]:  # Summer = LOW for bread (people grilling)
            season = 'summer'
            demand_level = 'low'
            recommended_base = 5
        else:  # Sep-Oct = rising toward holiday peak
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
        
    def _build_prompt(self, observable_data: Dict) -> str:
        """Build prompt for Qwen with observable data including seasonal awareness"""
        biweekly_rate = observable_data.get('biweekly_return_rate', observable_data['avg_return_rate'])
        seasonal = observable_data.get('seasonal_info', {})
        season = seasonal.get('season', 'unknown')
        demand_level = seasonal.get('demand_level', 'unknown')
        recommended_base = seasonal.get('recommended_base', 5)
        month = seasonal.get('month', 'unknown')
        
        return f"""You are an AI bread inventory manager. Your goal is to maintain 10-15% return rate (optimal balance between availability and waste).

CURRENT SITUATION:
- Current Stock: {observable_data['current_stock']} loaves
- 2-Week Return Rate (14-day avg): {biweekly_rate:.1f}%  <-- USE THIS for decisions!
- All-Time Return Rate: {observable_data['avg_return_rate']:.1f}%
- Return Trend: {observable_data['trend_direction']}
- Days Since Last Return: {observable_data['days_since_return']}

*** SEASONAL CONTEXT (CRITICAL!) ***
- Current Month: {month}
- Season: {season.upper()}
- Demand Level: {demand_level.upper()}
- Recommended Base Order: {recommended_base} loaves/delivery

SEASONAL DEMAND PATTERN (v7 - WHITE BREAD / WHOLE WHEAT):
- WINTER (Nov-Feb): PEAK demand (~8-12 sales/day) → Order 10 loaves/delivery (HOLIDAYS!)
- SPRING (Mar-May): FALLING demand → Gradually decrease to 5 loaves
- SUMMER (Jun-Aug): LOW demand (~3-4 sales/day) → Order 5 loaves/delivery (people grilling)
- FALL (Sep-Oct): RISING demand → Gradually increase to 10 loaves (holiday prep)

PROACTIVE SEASONAL ADJUSTMENTS:
- If entering FALL (Sep): Start increasing orders BEFORE returns drop (holiday prep)
- If entering WINTER (Nov): Ensure all deliveries are at 10 loaves (peak!)
- If entering SPRING (Mar): Start reducing orders BEFORE returns spike
- If entering SUMMER (Jun): Ensure deliveries drop to 5 loaves (low season)

IMPORTANT: The 2-WEEK return rate lags by 12-27 days due to shelf life!
Use SEASONAL CONTEXT to anticipate demand changes, not just react to returns.

EDITABLE DELIVERIES (4th onwards):
{json.dumps(observable_data['editable_dates'][:7], indent=2)}

*** CRITICAL OVERRIDE - ALWAYS APPLY FIRST! ***
- If 2-WEEK returns > 20%: ALWAYS DECREASE orders (ignore seasonal context!)
- If 2-WEEK returns > 15%: DECREASE orders moderately (seasonal is secondary)
- Returns ALWAYS take priority over seasonal predictions when returns are high!

RULES:
- Target return rate: 10-15% (NOT 0%!)
- If 2-WEEK returns < 10%: INCREASE orders (shelves may be empty)
- If 2-WEEK returns 10-15%: OPTIMAL - maintain current
- If 2-WEEK returns 15-20%: DECREASE slightly (reduce 1 delivery by 5)
- If 2-WEEK returns > 20%: DECREASE moderately (reduce 2 deliveries by 5)
- IMPORTANT: Maximum 10 loaves per delivery (guardrail)!
- Valid quantities: 0, 5, or 10 only (increments of 5)

SEASONAL CONTEXT (use ONLY when returns are 10-15%):
- In WINTER with optimal returns: Can increase slightly for peak holiday demand
- In SUMMER with optimal returns: Can decrease slightly for low demand
- Seasonal context is for FINE-TUNING, not overriding high returns!

COOLDOWN RULE: Once a delivery date is modified, it cannot be changed again.

RESPOND WITH JSON ONLY:
{{"decisions": [{{"date": "YYYY-MM-DD", "new_qty": N}}, ...], "reasoning": "brief explanation including seasonal context"}}
(where N must be 0, 5, or 10 - spread large increases across multiple dates)

If no changes needed, respond: {{"decisions": [], "reasoning": "maintaining current schedule"}}"""

    def get_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """Get AI decisions using Llama 3.1 8B with STRICT quantity validation"""
        if not self.available:
            return self._fallback_decisions(observable_data)
        
        try:
            prompt = self._build_prompt(observable_data)
            
            response = ollama.chat(
                model=self.model,
                messages=[{'role': 'user', 'content': prompt}],
                options={'temperature': 0.2}
            )
            
            response_text = response['message']['content']
            
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            if json_start != -1 and json_end > json_start:
                result = json.loads(response_text[json_start:json_end])
                raw_decisions = result.get('decisions', [])
                reasoning = result.get('reasoning', 'No reasoning provided')
                
                validated_decisions = self._validate_and_clamp_decisions(raw_decisions)
                return validated_decisions, reasoning
            
            return [], "Could not parse Gemma response"
            
        except Exception as e:
            print(f"Gemma error: {e}, using fallback")
            return self._fallback_decisions(observable_data)
    
    def _validate_and_clamp_decisions(self, decisions: List[Dict]) -> List[Dict]:
        """
        STRICT VALIDATION: Clamp all AI quantity suggestions to [0, 5, 10].
        This prevents hallucinations like 3, 4, 7, 8, 9, 15 loaves.
        """
        valid_quantities = [0, 5, 10]
        validated = []
        
        for decision in decisions:
            if 'date' not in decision or 'new_qty' not in decision:
                continue
            
            date_str = decision['date']
            raw_qty = decision['new_qty']
            
            try:
                raw_qty = int(raw_qty)
            except (ValueError, TypeError):
                raw_qty = 5
            
            clamped_qty = min(valid_quantities, key=lambda x: abs(x - raw_qty))
            
            if clamped_qty != raw_qty:
                print(f"  [VALIDATION] Clamped {date_str}: {raw_qty} -> {clamped_qty}")
            
            validated.append({
                'date': date_str,
                'new_qty': clamped_qty
            })
        
        return validated
    
    def _snap_to_increment(self, qty: int) -> int:
        """Snap quantity to nearest 5-unit increment (0, 5, 10) with max 10 guardrail"""
        valid_quantities = [0, 5, 10]  # Max 10 loaves per delivery
        return min(valid_quantities, key=lambda x: abs(x - qty))
    
    def _calculate_weighted_return_rate(self, return_observations: List) -> float:
        """
        Calculate weighted return rate - recent returns weighted more heavily.
        Weights: Most recent = 3x, previous = 2x, older = 1x
        """
        if not return_observations:
            return 0.0
        
        total_weighted_returns = 0
        total_weighted_delivered = 0
        
        for i, obs in enumerate(return_observations):
            recency = len(return_observations) - i
            if recency <= 2:
                weight = 3.0  # Most recent 2 observations
            elif recency <= 5:
                weight = 2.0  # Next 3 observations
            else:
                weight = 1.0  # Older observations
            
            total_weighted_returns += obs.get('returned', 0) * weight
            total_weighted_delivered += obs.get('delivered', 10) * weight
        
        if total_weighted_delivered == 0:
            return 0.0
        
        return (total_weighted_returns / total_weighted_delivered) * 100
    
    def _detect_weekly_pattern(self, observable_data: Dict) -> Dict:
        """
        After 30+ days, detect weekly patterns from return data.
        Returns dict with day_of_week -> avg_return_rate
        """
        return_observations = observable_data.get('return_observations', [])
        
        if len(return_observations) < 20:  # Need enough data
            return {}
        
        weekday_returns = defaultdict(list)
        
        for obs in return_observations:
            if 'date' in obs and 'returned' in obs and 'delivered' in obs:
                try:
                    date = datetime.strptime(obs['date'], '%Y-%m-%d') if isinstance(obs['date'], str) else obs['date']
                    weekday = date.weekday()
                    if obs['delivered'] > 0:
                        rate = (obs['returned'] / obs['delivered']) * 100
                        weekday_returns[weekday].append(rate)
                except:
                    pass
        
        patterns = {}
        for weekday, rates in weekday_returns.items():
            if len(rates) >= 3:
                patterns[weekday] = sum(rates) / len(rates)
        
        return patterns
    
    def _filter_cooldown_dates(self, editable: List) -> List:
        """Filter out dates that have already been modified (cooldown)"""
        result = []
        for date, qty in editable:
            date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
            if date_str not in self.modified_dates:
                result.append((date, qty))
        return result
    
    def _mark_date_modified(self, date_str: str):
        """Mark a date as modified (cannot be changed again)"""
        self.modified_dates.add(date_str)
    
    def _spread_increase_across_deliveries(self, editable: List, needed_increase: int) -> Tuple[List[Dict], str]:
        """
        Spread a large increase across multiple delivery days.
        Max 10 loaves per delivery, increments of 5.
        
        Example: Need 20 more loaves
        - Delivery 1: Current 5 -> 10 (+5)
        - Delivery 2: Current 5 -> 10 (+5)
        - Delivery 3: Current 5 -> 10 (+5)
        - Delivery 4: Current 5 -> 10 (+5)
        Total: +20 spread across 4 deliveries
        """
        decisions = []
        remaining_to_add = needed_increase
        deliveries_modified = 0
        
        for date, current_qty in editable:
            if remaining_to_add <= 0:
                break
            
            # How much room do we have to add? (max 10 per delivery)
            room_to_add = 10 - current_qty
            
            if room_to_add > 0:
                # Add in increments of 5, up to what's needed
                add_amount = min(room_to_add, remaining_to_add)
                add_amount = self._snap_to_increment(add_amount)
                
                if add_amount > 0:
                    new_qty = self._snap_to_increment(current_qty + add_amount)
                    if new_qty > current_qty:
                        decisions.append({'date': date, 'new_qty': new_qty})
                        remaining_to_add -= (new_qty - current_qty)
                        deliveries_modified += 1
        
        if decisions:
            total_added = sum(d['new_qty'] for d in decisions) - sum(
                qty for _, qty in editable[:len(decisions)]
            )
            reason = f"spreading +{needed_increase} across {deliveries_modified} deliveries (max 10 each)"
        else:
            reason = "all deliveries already at max 10"
        
        return decisions, reason
    
    def _spread_decrease_with_cancel(self, editable: List, severity: str) -> Tuple[List[Dict], str]:
        """
        When returns are too high: Reduce deliveries (NO cancellations).
        
        Severity levels (v10 - conservative, no cancels):
        - 'moderate': do not cancel, reduce next 1-2 by 5
        - 'high': do not cancel, reduce next 1-2-3 by 5
        
        Note: 'critical' removed - over-correction was causing summer stockouts!
        """
        decisions = []
        
        if not editable:
            return decisions, "no editable deliveries"
        
        # No cancellations - just reduce deliveries
        reduce_count = {'moderate': 2, 'high': 3}.get(severity, 2)
        
        for date, current_qty in editable[:reduce_count]:
            if current_qty > 0:
                new_qty = self._snap_to_increment(max(0, current_qty - 5))
                if new_qty < current_qty:
                    decisions.append({'date': date, 'new_qty': new_qty})
        
        if decisions:
            reason = f"reduced {len(decisions)} deliveries by 5 (no cancellation)"
        else:
            reason = "all deliveries already at 0"
        
        return decisions, reason
    
    def _fallback_decisions(self, observable_data: Dict) -> Tuple[List[Dict], str]:
        """Improved rule-based fallback logic with WEEKLY aggregated returns, cooldown, and SEASONAL AWARENESS"""
        decisions = []
        current_stock = observable_data['current_stock']
        trend = observable_data['trend_direction']
        editable = observable_data['editable_dates']
        num_observations = observable_data['num_observations']
        current_day = observable_data.get('current_day', 0)
        
        # v6: Get seasonal context
        seasonal = observable_data.get('seasonal_info', {})
        season = seasonal.get('season', 'unknown')
        demand_level = seasonal.get('demand_level', 'unknown')
        recommended_base = seasonal.get('recommended_base', 5)
        
        # PRIMARY: Use 14-day (2-week) rolling average (prevents over-correction!)
        avg_return = observable_data.get('biweekly_return_rate', 0)
        
        # Fallback to all-time average if weekly rate not available
        if avg_return == 0 and observable_data['avg_return_rate'] > 0:
            avg_return = observable_data['avg_return_rate']
        
        # Apply cooldown - filter out already-modified dates
        editable = self._filter_cooldown_dates(editable)
        
        if not editable or num_observations < 3:
            return [], "Not enough data yet"
        
        # Detect weekly patterns after 30 days
        if current_day >= 30:
            self.weekly_patterns = self._detect_weekly_pattern(observable_data)
        
        # v7: CRITICAL OVERRIDE - High returns ALWAYS take priority over seasonal!
        # NEW TARGET: 10-15% optimal
        if avg_return > 25:
            # Returns are critically high - MUST decrease, ignore seasonal
            spread_decisions, spread_reason = self._spread_decrease_with_cancel(editable, 'high')
            decisions.extend(spread_decisions)
            for decision in decisions:
                self._mark_date_modified(decision['date'])
            return decisions, f"CRITICAL: Returns {avg_return:.1f}% too high - {spread_reason} (overrides seasonal)"
        
        if avg_return > 20:
            # Returns are high - decrease moderately
            spread_decisions, spread_reason = self._spread_decrease_with_cancel(editable, 'moderate')
            decisions.extend(spread_decisions)
            for decision in decisions:
                self._mark_date_modified(decision['date'])
            return decisions, f"HIGH: Returns {avg_return:.1f}% elevated - {spread_reason}"
        
        # v7 FIX: In WINTER PEAK with low returns, INCREASE - demand is consuming everything!
        # Low returns in peak season = need more stock (target is 10-15%)
        if season == 'winter' and demand_level == 'peak' and avg_return < 10:
            # Check if any editable dates have < 10 loaves - if so, increase them
            winter_peak_adjustments = []
            for date_str, current_qty in editable[:3]:
                if current_qty < 10:
                    winter_peak_adjustments.append({'date': date_str, 'new_qty': 10})
            if winter_peak_adjustments:
                for decision in winter_peak_adjustments:
                    self._mark_date_modified(decision['date'])
                return winter_peak_adjustments, f"WINTER PEAK: Low returns ({avg_return:.1f}%) below 10% target - increasing to 10 loaves"
            else:
                return [], f"WINTER PEAK: Already at 10 loaves, returns {avg_return:.1f}% - monitoring"
        
        # v7: SEASONAL PROACTIVE ADJUSTMENTS (target: 10-15%)
        # Apply seasonal logic ONLY when returns are in acceptable range
        seasonal_adjustment_needed = False
        
        # v7: In WINTER with returns below target: proactively INCREASE (holiday peak!)
        if season == 'winter' and demand_level == 'peak' and avg_return < 15:
            # Ensure all deliveries are at 10 during holiday peak
            for date_str, current_qty in editable[:2]:
                if current_qty < 10:
                    decisions.append({'date': date_str, 'new_qty': 10})
                    seasonal_adjustment_needed = True
            if seasonal_adjustment_needed:
                reason = f"WINTER PEAK: Increasing to 10 loaves for holidays (returns {avg_return:.1f}% below 15%)"
                for decision in decisions:
                    self._mark_date_modified(decision['date'])
                return decisions, reason
        
        # v7: In SUMMER with high returns: proactively DECREASE (low season)
        if season == 'summer' and demand_level == 'low' and avg_return >= 15:
            # Ensure deliveries are at 5 during low season (only if returns above target)
            for date_str, current_qty in editable[:2]:
                if current_qty > 5:
                    decisions.append({'date': date_str, 'new_qty': 5})
                    seasonal_adjustment_needed = True
            if seasonal_adjustment_needed:
                reason = f"SUMMER LOW: Reducing to 5 loaves (returns {avg_return:.1f}% above 15%)"
                for decision in decisions:
                    self._mark_date_modified(decision['date'])
                return decisions, reason
        
        # v7: TARGET 10-15% - apply standard logic
        if avg_return > 18:
            # Above target - only act if trend is rising
            if trend == 'rising':
                spread_decisions, spread_reason = self._spread_decrease_with_cancel(editable, 'moderate')
                decisions.extend(spread_decisions)
                reason = f"Returns {avg_return:.1f}% above target and rising - {spread_reason}"
            else:
                reason = f"Returns {avg_return:.1f}% slightly high but stable - monitoring"
        
        elif avg_return < 8:  # Way below 10% target - increase aggressively
            needed_increase = 20  # Need significant increase for very low returns
            spread_decisions, spread_reason = self._spread_increase_across_deliveries(
                editable, needed_increase
            )
            decisions.extend(spread_decisions)
            reason = f"Very low returns ({avg_return:.1f}%) - well below 10% target - {spread_reason}"
        
        elif avg_return < 10:  # Below 10% target - increase moderately
            needed_increase = 10  # Need moderate increase to reach 10-15%
            spread_decisions, spread_reason = self._spread_increase_across_deliveries(
                editable, needed_increase
            )
            decisions.extend(spread_decisions)
            reason = f"Low returns ({avg_return:.1f}%) - below 10% target - {spread_reason}"
        
        elif current_stock > 80:  # Only reduce if way overstocked
            spread_decisions, spread_reason = self._spread_decrease_with_cancel(editable, 'moderate')
            decisions.extend(spread_decisions)
            reason = f"High stock ({current_stock}) - {spread_reason}"
        
        else:
            reason = f"Returns optimal ({avg_return:.1f}% in 10-15% range) - maintaining schedule"
        
        # Mark all modified dates for cooldown (don't adjust same delivery twice)
        for decision in decisions:
            date_str = decision['date'] if isinstance(decision['date'], str) else decision['date'].strftime('%Y-%m-%d')
            self._mark_date_modified(date_str)
        
        return decisions, reason


class BreadSimulatorV4:
    """Enhanced bread simulation with 1-year duration and Qwen AI"""
    
    def __init__(self, total_days=365, use_qwen=True):
        self.total_days = total_days
        self.inventory = []
        self.scheduled_deliveries = {}
        self.base_schedule = {}  # Original schedule before AI adjustments
        self.current_date = datetime(2026, 1, 26)
        self.start_date = self.current_date
        self.day = 0
        self.initial_learning_days = 14  # First 2 weeks = cautious ordering
        
        # v7: SEASONAL-AWARE initial quantity
        # January = winter PEAK for bread, so start with 10, not 5!
        start_month = self.current_date.month
        if start_month in [11, 12, 1, 2]:  # Winter peak
            self.initial_quantity = 10  # High demand during holidays
        elif start_month in [6, 7, 8]:  # Summer low
            self.initial_quantity = 5  # Low demand during grilling season
        else:  # Spring/Fall transition
            self.initial_quantity = 7  # Moderate
        
        self.default_quantity = 10  # Full quantity after learning period
        self.shelf_life = 12
        
        self.total_delivered = 0
        self.total_sold = 0
        self.total_returned = 0
        
        self.hidden_sales_trend = self._generate_sales_trend()
        
        self.observed_returns = []
        
        self.daily_stock = []
        self.daily_sales = []
        self.daily_delivered = []
        self.daily_returns = []
        self.daily_return_rates = []
        self.dates = []
        self.zero_stock_days = []  # Track days with zero stock (empty shelves)
        
        self._schedule_initial_deliveries(weeks=60)
        
        self.use_qwen = use_qwen
        self.ai_operator = LlamaBreadOperator() if use_qwen else None
        self.ai_decisions = []
    
    def _get_seasonal_info(self) -> Dict:
        """
        Calculate seasonal demand information based on current simulation day.
        v7: INVERTED for bread - peak in WINTER (holidays), trough in SUMMER.
        
        Returns dict with:
        - season: 'winter', 'spring', 'summer', 'fall'
        - demand_level: 'peak', 'falling', 'low', 'rising' (for bread)
        - seasonal_multiplier: 1.2 (winter) to 0.4 (summer)
        - recommended_base: suggested base order quantity
        """
        current_date = self.start_date + timedelta(days=self.day)
        day_of_year = current_date.timetuple().tm_yday
        
        # v7: INVERTED sine wave - winter peak, summer trough (for bread)
        seasonal_multiplier = 0.8 - 0.4 * math.sin(2 * math.pi * day_of_year / 365 - math.pi/2)
        
        month = current_date.month
        if month in [11, 12, 1, 2]:  # Nov-Feb = PEAK for bread (holidays!)
            season = 'winter'
            demand_level = 'peak'
            recommended_base = 10
        elif month in [3, 4, 5]:  # Spring = falling from holiday peak
            season = 'spring'
            demand_level = 'falling'
            # v7 FIX: Gradual transition - March=10, April=7, May=5
            if month == 3:
                recommended_base = 10
            elif month == 4:
                recommended_base = 7  # Transition month - not 5!
            else:
                recommended_base = 5
        elif month in [6, 7, 8]:  # Summer = LOW for bread (people grilling)
            season = 'summer'
            demand_level = 'low'
            recommended_base = 5
        else:  # Sep-Oct = rising toward holiday peak
            season = 'fall'
            demand_level = 'rising'
            recommended_base = 5 if month == 9 else 10
        
        return {
            'season': season,
            'demand_level': demand_level,
            'seasonal_multiplier': round(seasonal_multiplier, 2),
            'recommended_base': recommended_base,
            'month': current_date.strftime('%B'),
            'day_of_year': day_of_year
        }
    
    def _generate_sales_trend(self):
        """
        Generate 1-year hidden sales pattern with multiple cycles:
        - 4-week primary cycle (2 weeks up, 2 weeks down)
        - v7: INVERTED seasonal (HIGHER in WINTER, LOWER in SUMMER) for bread
        - Random noise for realism
        """
        sales = []
        
        for day in range(self.total_days + 30):
            cycle_day = day % 28
            
            if cycle_day < 14:
                short_trend = cycle_day / 14.0
            else:
                short_trend = 1.0 - ((cycle_day - 14) / 14.0)
            
            # v7: INVERTED - winter peak, summer trough (for bread/holidays)
            seasonal = 0.8 - 0.4 * math.sin(2 * math.pi * day / 365 - math.pi/2)
            
            base_sales = 2
            amplitude = 6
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
        """Mon=0, Tue=1, Thu=3, Fri=4"""
        return date.weekday() in [0, 1, 3, 4]
    
    def _schedule_initial_deliveries(self, weeks=60):
        """Pre-schedule deliveries for the year with slower initial learning"""
        check_date = self.current_date
        for day_offset in range(weeks * 7):
            if self._is_delivery_day(check_date):
                # First 2 weeks: use smaller initial quantity (slower learning)
                if day_offset < self.initial_learning_days:
                    qty = self.initial_quantity
                else:
                    qty = self.default_quantity
                self.scheduled_deliveries[check_date] = qty
                self.base_schedule[check_date] = qty  # Save original for comparison
            check_date += timedelta(days=1)
    
    def _get_upcoming_delivery_dates(self, count=15):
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
        upcoming = self._get_upcoming_delivery_dates(15)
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
        """Hidden sales consume from oldest batches (FIFO)"""
        sales_today = self.hidden_sales_trend[self.day]
        remaining_to_sell = sales_today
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
    
    def _calculate_trend_direction(self) -> str:
        """Detect if returns are rising or falling"""
        if len(self.observed_returns) < 4:
            return 'unknown'
        
        recent = self.observed_returns[-3:]
        older = self.observed_returns[-6:-3] if len(self.observed_returns) >= 6 else self.observed_returns[:3]
        
        recent_avg = sum(r['return_pct'] for r in recent) / len(recent)
        older_avg = sum(r['return_pct'] for r in older) / len(older)
        
        if recent_avg > older_avg + 5:
            return 'rising'
        elif recent_avg < older_avg - 5:
            return 'falling'
        else:
            return 'stable'
    
    def _get_biweekly_return_rate(self) -> float:
        """
        Calculate 14-day (2-week) rolling average return rate instead of daily snapshots.
        This smooths out daily fluctuations and prevents over-correction.
        
        2 weeks is better than 1 week because:
        - 12-day shelf life means 1 week doesn't capture full batch lifecycle
        - Smooths out weekend/weekday patterns
        - Reduces knee-jerk reactions to single bad batches
        
        Returns aggregated data from the past 14 days of observed returns.
        """
        if not self.observed_returns:
            return 0.0
        
        # Get returns from last 14 days (2 weeks)
        two_weeks_ago = self.current_date - timedelta(days=14)
        biweekly_returns = [
            r for r in self.observed_returns 
            if r['date'] >= two_weeks_ago
        ]
        
        if not biweekly_returns:
            # Fall back to last 6 observations if no data in 14-day window
            biweekly_returns = self.observed_returns[-6:] if len(self.observed_returns) >= 6 else self.observed_returns
        
        # Calculate total delivered and returned over 2 weeks
        total_delivered = sum(r['original_qty'] for r in biweekly_returns)
        total_returned = sum(r['returned'] for r in biweekly_returns)
        
        if total_delivered == 0:
            return 0.0
        
        return (total_returned / total_delivered) * 100
    
    def get_ai_observable_data(self):
        """Return only what the AI operator can see"""
        # Use 14-day (2-week) rolling average instead of daily snapshots
        biweekly_return_rate = self._get_biweekly_return_rate()
        
        # Also calculate all-time average for reference
        avg_return = 0.0
        if self.observed_returns:
            avg_return = sum(r['return_pct'] for r in self.observed_returns) / len(self.observed_returns)
        
        days_since_return = 0
        if self.observed_returns:
            last_return_date = self.observed_returns[-1]['date']
            days_since_return = (self.current_date - last_return_date).days
        
        # Serialize return_observations with string dates for pattern detection
        serialized_returns = []
        for obs in self.observed_returns[-10:]:
            serialized = {
                'date': obs['date'].strftime('%Y-%m-%d') if hasattr(obs['date'], 'strftime') else obs['date'],
                'returned': obs.get('returned', 0),
                'delivered': obs.get('original_qty', 10),
                'return_pct': obs.get('return_pct', 0)
            }
            serialized_returns.append(serialized)
        
        seasonal_info = self._get_seasonal_info()
        
        return {
            'current_stock': self.get_current_stock(),
            'return_observations': serialized_returns,
            'biweekly_return_rate': biweekly_return_rate,  # PRIMARY: 14-day rolling average (use this!)
            'avg_return_rate': avg_return,  # SECONDARY: All-time average (for reference)
            'trend_direction': self._calculate_trend_direction(),
            'days_since_return': days_since_return,
            'num_observations': len(self.observed_returns),
            'current_day': self.day,  # For seasonal awareness after 30 days
            'seasonal_info': seasonal_info,  # v6: Seasonal awareness data
            'upcoming_deliveries': self._get_upcoming_schedule(),
            'editable_dates': [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) 
                              for d in self._get_editable_dates()[:10]]
        }
    
    def _get_upcoming_schedule(self):
        """Get upcoming delivery schedule"""
        upcoming = self._get_upcoming_delivery_dates(8)
        return [(d.strftime('%Y-%m-%d'), self.scheduled_deliveries.get(d, 10)) for d in upcoming]
    
    def apply_ai_decisions(self, decisions: List[Dict], reason: str):
        """Apply AI's decisions to modify delivery schedule"""
        current_stock = self.get_current_stock()
        
        for decision in decisions:
            try:
                target_date = datetime.strptime(decision['date'], '%Y-%m-%d')
            except ValueError:
                continue
            
            if target_date not in self.scheduled_deliveries:
                continue
            
            old_qty = self.scheduled_deliveries.get(target_date, 10)
            new_qty = decision.get('new_qty', old_qty)
            
            # ENFORCE 5/10 ONLY: Round non-standard quantities to nearest valid value
            if new_qty not in [5, 10]:
                new_qty = 5 if new_qty < 7.5 else 10
            
            # MINIMUM QUANTITY FLOOR: Never go below 5 unless stock is critically high (>50)
            # This prevents empty shelf situations
            if new_qty < 5 and current_stock <= 50:
                new_qty = 5  # Enforce minimum to prevent stockouts
            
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
        """Record stats for graphing"""
        self.dates.append(self.current_date)
        self.daily_stock.append(self.get_current_stock())
        self.daily_sales.append(self.hidden_sales_trend[self.day])
        
        delivered = self.scheduled_deliveries.get(self.current_date, 0)
        self.daily_delivered.append(delivered if self._is_delivery_day(self.current_date) else 0)
        
        if self.total_delivered > 0:
            self.daily_return_rates.append((self.total_returned / self.total_delivered) * 100)
        else:
            self.daily_return_rates.append(0)
    
    def run_simulation(self, verbose=True):
        """Run the full 1-year simulation"""
        print("\n" + "="*70)
        print("   BREAD SIMULATION LLAMA v1 - WHITE BREAD / WHOLE WHEAT")
        print("="*70)
        print(f"Duration: {self.total_days} days ({self.total_days // 30} months)")
        print(f"AI Operator: {'Llama 3.1 8B (Strict Validation)' if self.use_qwen and QWEN_AVAILABLE else 'Rule-Based Fallback'}")
        print(f"Target Return Rate: 10-15%")
        print(f"Sales trend: HIDDEN (INVERTED seasonal for bread)")
        print(f"WINTER=PEAK (holidays), SUMMER=LOW (people grilling)")
        print(f"Quantity Validation: STRICT [0, 5, 10] only")
        print("="*70)
        
        for day in range(self.total_days):
            self.day = day
            
            self.record_daily_stats()
            
            delivered = self.deliver_bread() if self._is_delivery_day(self.current_date) else 0
            
            sales = self.process_daily_sales()
            
            # Track zero stock days (empty shelves = lost sales)
            current_stock = self.get_current_stock()
            if current_stock == 0:
                self.zero_stock_days.append({
                    'day': day,
                    'date': self.current_date.strftime('%b %d'),
                    'weekday': self.current_date.strftime('%A')
                })
            
            returns = self.check_expiry()
            
            if returns > 0 and verbose:
                print(f"\nDay {day} ({self.current_date.strftime('%b %d')}): EXPIRY - {returns} returned")
            
            if self.ai_operator and len(self.observed_returns) >= 3:
                observable = self.get_ai_observable_data()
                decisions, reason = self.ai_operator.get_decisions(observable)
                
                if decisions:
                    self.apply_ai_decisions(decisions, reason)
                    if verbose:
                        print(f"  AI: {reason}")
                        for d in decisions:
                            print(f"      {d['date']} -> {d['new_qty']} loaves")
            
            if verbose and day % 30 == 0:
                return_rate = (self.total_returned / self.total_delivered * 100) if self.total_delivered > 0 else 0
                print(f"\n--- Month {day // 30} ({self.current_date.strftime('%b %Y')}) ---")
                print(f"Stock: {self.get_current_stock()} | "
                      f"Delivered: {self.total_delivered} | "
                      f"Sold: {self.total_sold} | "
                      f"Returned: {self.total_returned} | "
                      f"Return Rate: {return_rate:.1f}%")
            
            self.current_date += timedelta(days=1)
        
        self.final_report()
        self.generate_graphs()
        self.generate_order_grid()  # Hub Hub style table with S.O./ADJ/F.O.
    
    def final_report(self):
        """Print final statistics and grade the AI"""
        print("\n" + "="*70)
        print("   FINAL SIMULATION REPORT - 1 YEAR")
        print("="*70)
        print(f"Days Simulated: {self.total_days}")
        print(f"Total Delivered: {self.total_delivered}")
        print(f"Total Sold: {self.total_sold}")
        print(f"Total Returned: {self.total_returned}")
        
        if self.total_delivered > 0:
            return_rate = (self.total_returned / self.total_delivered) * 100
            sell_rate = (self.total_sold / self.total_delivered) * 100
            print(f"\nFinal Return Rate: {return_rate:.1f}%")
            print(f"Sell-Through Rate: {sell_rate:.1f}%")
            
            print("\n" + "-"*40)
            print("AI PERFORMANCE GRADE:")
            print("-"*40)
            
            if 10 <= return_rate <= 15:
                grade = "A+"
                comment = "PERFECT! Optimal balance between availability and waste."
            elif 8 <= return_rate < 10:
                grade = "A"
                comment = "Excellent! Slight risk of empty shelves."
            elif 15 < return_rate <= 20:
                grade = "B+"
                comment = "Good, but slightly over-ordering."
            elif 5 <= return_rate < 8:
                grade = "B"
                comment = "Under-ordering - risk of empty shelves and lost sales."
            elif 20 < return_rate <= 25:
                grade = "C+"
                comment = "Needs improvement - noticeable waste."
            elif return_rate < 5:
                grade = "C"
                comment = "Shelves empty too often - customers leaving!"
            elif 25 < return_rate <= 35:
                grade = "D"
                comment = "Poor - significant waste, AI needs tuning."
            else:
                grade = "F"
                comment = "Failing - major waste problem or no AI intervention."
            
            print(f"Grade: {grade}")
            print(f"Comment: {comment}")
        
        print(f"\nAI Decisions Made: {len(self.ai_decisions)}")
        
        increase_count = sum(1 for d in self.ai_decisions if d['new_qty'] > d['old_qty'])
        decrease_count = sum(1 for d in self.ai_decisions if d['new_qty'] < d['old_qty'])
        cancel_count = sum(1 for d in self.ai_decisions if d['new_qty'] == 0)
        
        print(f"  - Increases: {increase_count}")
        print(f"  - Decreases: {decrease_count}")
        print(f"  - Cancellations: {cancel_count}")
        
        # YEARLY BREAKDOWN (for multi-year simulations)
        if self.total_days > 365:
            num_years = (self.total_days + 364) // 365
            print("\n" + "="*60)
            print("YEARLY BREAKDOWN - QWEN DECISION-MAKING ANALYSIS")
            print("="*60)
            
            for year in range(num_years):
                start_day = year * 365
                end_day = min((year + 1) * 365, self.total_days)
                
                # Calculate yearly stats
                year_delivered = sum(self.daily_delivered[start_day:end_day])
                year_sold = sum(self.daily_sales[start_day:end_day])
                
                # Count returns for this year
                year_returns = 0
                for obs in self.observed_returns:
                    obs_day = (obs['date'] - self.start_date).days
                    if start_day <= obs_day < end_day:
                        year_returns += obs['returned']
                
                year_return_rate = (year_returns / year_delivered * 100) if year_delivered > 0 else 0
                
                # Count zero-stock days for this year
                year_zero_days = sum(1 for zs in self.zero_stock_days 
                                     if start_day <= zs['day'] < end_day)
                
                # Count AI decisions for this year
                year_decisions = [d for d in self.ai_decisions 
                                  if start_day <= d['day'] < end_day]
                year_increases = sum(1 for d in year_decisions if d['new_qty'] > d['old_qty'])
                year_decreases = sum(1 for d in year_decisions if d['new_qty'] < d['old_qty'])
                
                # Grade this year (target: 10-15%)
                if 10 <= year_return_rate <= 15:
                    year_grade = "A+"
                elif 8 <= year_return_rate < 10 or 15 < year_return_rate <= 18:
                    year_grade = "A"
                elif 5 <= year_return_rate < 8 or 18 < year_return_rate <= 20:
                    year_grade = "B"
                elif 20 < year_return_rate <= 25:
                    year_grade = "C"
                else:
                    year_grade = "D"
                
                print(f"\n--- YEAR {year + 1} (Days {start_day + 1}-{end_day}) ---")
                print(f"  Delivered: {year_delivered} loaves")
                print(f"  Sold: {year_sold} loaves")
                print(f"  Returned: {year_returns} loaves")
                print(f"  Return Rate: {year_return_rate:.1f}%")
                print(f"  Zero-Stock Days: {year_zero_days}")
                print(f"  AI Decisions: {len(year_decisions)} (↑{year_increases} / ↓{year_decreases})")
                print(f"  Grade: {year_grade}")
            
            print("\n" + "-"*60)
            print("YEAR-OVER-YEAR COMPARISON:")
            print("-"*60)
            print("| Year | Return Rate | Zero-Stock | AI Decisions | Grade |")
            print("|------|-------------|------------|--------------|-------|")
            
            for year in range(num_years):
                start_day = year * 365
                end_day = min((year + 1) * 365, self.total_days)
                
                year_delivered = sum(self.daily_delivered[start_day:end_day])
                year_returns = sum(obs['returned'] for obs in self.observed_returns 
                                   if start_day <= (obs['date'] - self.start_date).days < end_day)
                year_return_rate = (year_returns / year_delivered * 100) if year_delivered > 0 else 0
                year_zero_days = sum(1 for zs in self.zero_stock_days 
                                     if start_day <= zs['day'] < end_day)
                year_decisions = len([d for d in self.ai_decisions 
                                      if start_day <= d['day'] < end_day])
                
                # Grade this year (target: 10-15%)
                if 10 <= year_return_rate <= 15:
                    year_grade = "A+"
                elif 8 <= year_return_rate < 10 or 15 < year_return_rate <= 18:
                    year_grade = "A"
                elif 5 <= year_return_rate < 8 or 18 < year_return_rate <= 20:
                    year_grade = "B"
                elif 20 < year_return_rate <= 25:
                    year_grade = "C"
                else:
                    year_grade = "D"
                
                print(f"|  {year + 1}   |    {year_return_rate:5.1f}%    |     {year_zero_days:3d}    |      {year_decisions:4d}    |   {year_grade:2s}   |")
        
        # Report zero-stock days (empty shelves = lost sales!)
        print("\n" + "-"*40)
        print("ZERO-STOCK DAYS (Empty Shelves):")
        print("-"*40)
        if self.zero_stock_days:
            print(f"Total Days with Empty Shelves: {len(self.zero_stock_days)}")
            print(f"Percentage of Days: {len(self.zero_stock_days)/self.total_days*100:.1f}%")
            print("\nDays with Zero Stock:")
            for zs in self.zero_stock_days[:20]:  # Show first 20
                print(f"  Day {zs['day']} ({zs['date']}, {zs['weekday']})")
            if len(self.zero_stock_days) > 20:
                print(f"  ... and {len(self.zero_stock_days) - 20} more days")
        else:
            print("EXCELLENT! No days with empty shelves!")
        
        print("\nLast 10 AI Decisions:")
        for d in self.ai_decisions[-10:]:
            print(f"  Day {d['day']}: {d['target_date'].strftime('%b %d')} "
                  f"{d['old_qty']} -> {d['new_qty']} ({d['reason'][:50]}...)")
    
    def generate_graphs(self):
        """Generate comprehensive visualization graphs for 1 year"""
        fig, axes = plt.subplots(4, 1, figsize=(16, 14), sharex=True)
        
        plot_dates = self.dates
        
        ax1 = axes[0]
        ax1.fill_between(plot_dates, self.daily_stock, alpha=0.3, color='blue')
        ax1.plot(plot_dates, self.daily_stock, 'b-', linewidth=1, label='Current Stock')
        ax1.axhline(y=30, color='orange', linestyle='--', alpha=0.5, label='Low Stock Warning')
        ax1.axhline(y=60, color='red', linestyle='--', alpha=0.5, label='Overstock Warning')
        ax1.set_ylabel('Stock Level')
        ax1.set_title('Daily Stock Levels')
        ax1.legend(loc='upper right')
        ax1.grid(True, alpha=0.3)
        
        ax2 = axes[1]
        sales_data = self.hidden_sales_trend[:len(plot_dates)]
        ax2.bar(plot_dates, sales_data, color='green', alpha=0.4, width=1.0)
        window = 14
        if len(sales_data) >= window:
            moving_avg = [sum(sales_data[max(0,i-window):i+1])/min(i+1, window) 
                          for i in range(len(sales_data))]
            ax2.plot(plot_dates, moving_avg, 'darkgreen', linewidth=2, label=f'{window}-day Moving Avg')
        ax2.set_ylabel('Units Sold')
        ax2.set_title('Hidden Sales Trend (Revealed Post-Simulation)')
        ax2.legend(loc='upper right')
        ax2.grid(True, alpha=0.3)
        
        ax3 = axes[2]
        ax3.plot(plot_dates, self.daily_return_rates, 'r-', linewidth=1.5, label='Cumulative Return Rate')
        ax3.axhline(y=10, color='green', linestyle='--', alpha=0.7, label='Target Min (10%)')
        ax3.axhline(y=15, color='green', linestyle='--', alpha=0.7, label='Target Max (15%)')
        ax3.fill_between(plot_dates, 10, 15, alpha=0.2, color='green', label='Optimal Zone')
        ax3.set_ylabel('Return Rate (%)')
        ax3.set_title('Return Rate Over Time (Target: 10-15%)')
        ax3.legend(loc='upper right')
        ax3.grid(True, alpha=0.3)
        ax3.set_ylim(0, max(30, max(self.daily_return_rates) + 5))
        
        ax4 = axes[3]
        delivery_dates = [d for d, qty in zip(plot_dates, self.daily_delivered) if qty > 0]
        delivery_qtys = [qty for qty in self.daily_delivered if qty > 0]
        ax4.bar(delivery_dates, delivery_qtys, color='blue', alpha=0.6, label='Deliveries', width=1.0)
        
        if self.observed_returns:
            return_dates = [r['date'] for r in self.observed_returns if r['returned'] > 0]
            return_qtys = [r['returned'] for r in self.observed_returns if r['returned'] > 0]
            if return_dates:
                ax4.bar(return_dates, return_qtys, color='red', alpha=0.8, label='Returns', width=1.0)
        
        ax4.set_ylabel('Units')
        ax4.set_xlabel('Date')
        ax4.set_title('Deliveries vs Returns')
        ax4.legend(loc='upper right')
        ax4.grid(True, alpha=0.3)
        
        for ax in axes:
            ax.xaxis.set_major_locator(mdates.MonthLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        years = self.total_days // 365
        months = (self.total_days % 365) // 30
        if years > 0:
            years_str = f"{years}year" if years == 1 else f"{years}years"
        else:
            years_str = f"{months}months"
        filename = f"bread_simulation_llama_v1_{years_str}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        plt.savefig(filename, dpi=150, bbox_inches='tight')
        print(f"\nGraph saved: {filename}")
        
        try:
            plt.show()
        except:
            pass
    
    def generate_order_grid(self):
        """Generate Hub Hub style order grid showing S.O., ADJ, and F.O. for each delivery date"""
        from matplotlib.backends.backend_pdf import PdfPages
        import matplotlib.patches as mpatches
        
        # Collect all delivery data with adjustments
        delivery_records = {}
        
        # First, get all scheduled deliveries (original quantities)
        for date_str, qty in self.base_schedule.items():
            if isinstance(date_str, str):
                date_obj = datetime.strptime(date_str, '%Y-%m-%d')
            else:
                date_obj = date_str
            delivery_records[date_obj] = {
                'scheduled': qty,
                'adjustment': 0,
                'final': qty,
                'adj_reason': ''
            }
        
        # Apply AI adjustments
        for decision in self.ai_decisions:
            target_date = decision['target_date']
            if isinstance(target_date, str):
                target_date = datetime.strptime(target_date, '%Y-%m-%d')
            
            if target_date in delivery_records:
                old_qty = decision['old_qty']
                new_qty = decision['new_qty']
                adjustment = new_qty - old_qty
                
                # Only record the LAST adjustment for each date
                delivery_records[target_date]['adjustment'] = adjustment
                delivery_records[target_date]['final'] = new_qty
                delivery_records[target_date]['adj_reason'] = decision['reason'][:30]
        
        # Sort by date
        sorted_dates = sorted(delivery_records.keys())
        
        # Group by weeks (7 days per page column group)
        weeks = []
        current_week = []
        week_start = None
        
        for date in sorted_dates:
            if week_start is None:
                week_start = date
            
            # Check if we've moved to a new week
            days_diff = (date - week_start).days
            if days_diff >= 7:
                if current_week:
                    weeks.append(current_week)
                current_week = [date]
                week_start = date
            else:
                current_week.append(date)
        
        if current_week:
            weeks.append(current_week)
        
        # Create PDF with multiple pages (2 weeks per page)
        years = self.total_days // 365
        years_str = f"{years}year" if years == 1 else f"{years}years"
        pdf_filename = f"order_grid_{years_str}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        
        with PdfPages(pdf_filename) as pdf:
            weeks_per_page = 2
            pages_needed = (len(weeks) + weeks_per_page - 1) // weeks_per_page
            
            for page_num in range(pages_needed):
                start_week = page_num * weeks_per_page
                end_week = min(start_week + weeks_per_page, len(weeks))
                page_weeks = weeks[start_week:end_week]
                
                # Flatten dates for this page
                page_dates = []
                for week in page_weeks:
                    page_dates.extend(week)
                
                if not page_dates:
                    continue
                
                # Create figure for this page
                fig, ax = plt.subplots(figsize=(14, 6))
                ax.axis('off')
                
                # Calculate table dimensions
                num_cols = len(page_dates) + 2  # +2 for row labels and week totals
                num_rows = 4  # Header, S.O., ADJ, F.O.
                
                # Create table data
                cell_text = []
                cell_colors = []
                
                # Header row with dates
                header_row = ['Date', '']
                header_colors = ['lightgray', 'lightgray']
                for date in page_dates:
                    day_name = date.strftime('%a')[:3]
                    header_row.append(f"{date.strftime('%b %d')}\n{day_name}")
                    # Color delivery days (Mon, Tue, Thu, Fri) differently
                    if date.weekday() in [0, 1, 3, 4]:  # Mon, Tue, Thu, Fri
                        header_colors.append('lightblue')
                    else:
                        header_colors.append('lightgray')
                header_row.append('Week\nTotal')
                header_colors.append('lightgreen')
                cell_text.append(header_row)
                cell_colors.append(header_colors)
                
                # S.O. row (Scheduled Order)
                so_row = ['S.O.', 'Scheduled']
                so_colors = ['white', 'white']
                so_total = 0
                for date in page_dates:
                    if date in delivery_records:
                        qty = delivery_records[date]['scheduled']
                        so_row.append(str(qty) if qty > 0 else '0')
                        so_total += qty
                        so_colors.append('white')
                    else:
                        so_row.append('-')
                        so_colors.append('white')
                so_row.append(str(so_total))
                so_colors.append('lightgreen')
                cell_text.append(so_row)
                cell_colors.append(so_colors)
                
                # ADJ row (Qwen Adjustments)
                adj_row = ['ADJ', 'Qwen AI']
                adj_colors = ['white', 'white']
                adj_total = 0
                for date in page_dates:
                    if date in delivery_records:
                        adj = delivery_records[date]['adjustment']
                        if adj > 0:
                            adj_row.append(f"+{adj}")
                            adj_colors.append('#90EE90')  # Light green
                        elif adj < 0:
                            adj_row.append(str(adj))
                            adj_colors.append('#FFB6C1')  # Light red
                        else:
                            adj_row.append('0')
                            adj_colors.append('white')
                        adj_total += adj
                    else:
                        adj_row.append('-')
                        adj_colors.append('white')
                if adj_total >= 0:
                    adj_row.append(f"+{adj_total}" if adj_total > 0 else "0")
                else:
                    adj_row.append(str(adj_total))
                adj_colors.append('#90EE90' if adj_total >= 0 else '#FFB6C1')
                cell_text.append(adj_row)
                cell_colors.append(adj_colors)
                
                # F.O. row (Final Order)
                fo_row = ['F.O.', 'Final']
                fo_colors = ['white', 'white']
                fo_total = 0
                for date in page_dates:
                    if date in delivery_records:
                        qty = delivery_records[date]['final']
                        fo_row.append(str(qty) if qty > 0 else '0')
                        fo_total += qty
                        # Color based on quantity
                        if qty == 10:
                            fo_colors.append('#87CEEB')  # Sky blue for max
                        elif qty == 5:
                            fo_colors.append('#FFFACD')  # Light yellow for mid
                        elif qty == 0:
                            fo_colors.append('#FFB6C1')  # Light red for cancelled
                        else:
                            fo_colors.append('white')
                    else:
                        fo_row.append('-')
                        fo_colors.append('white')
                fo_row.append(str(fo_total))
                fo_colors.append('lightgreen')
                cell_text.append(fo_row)
                cell_colors.append(fo_colors)
                
                # Create the table
                table = ax.table(
                    cellText=cell_text,
                    cellColours=cell_colors,
                    cellLoc='center',
                    loc='center',
                    colWidths=[0.06, 0.08] + [0.06] * len(page_dates) + [0.08]
                )
                
                table.auto_set_font_size(False)
                table.set_fontsize(8)
                table.scale(1.2, 1.8)
                
                # Add title
                start_date = page_dates[0].strftime('%b %d, %Y')
                end_date = page_dates[-1].strftime('%b %d, %Y')
                ax.set_title(f"Qwen AI Order Adjustments - {start_date} to {end_date}\nPage {page_num + 1} of {pages_needed}", 
                            fontsize=12, fontweight='bold', pad=20)
                
                # Add legend
                legend_elements = [
                    mpatches.Patch(facecolor='#90EE90', label='Increase (+)'),
                    mpatches.Patch(facecolor='#FFB6C1', label='Decrease (-)'),
                    mpatches.Patch(facecolor='#87CEEB', label='Max (10)'),
                    mpatches.Patch(facecolor='#FFFACD', label='Mid (5)'),
                    mpatches.Patch(facecolor='lightblue', label='Delivery Day'),
                ]
                ax.legend(handles=legend_elements, loc='lower center', ncol=5, 
                         bbox_to_anchor=(0.5, -0.1), fontsize=8)
                
                plt.tight_layout()
                pdf.savefig(fig, bbox_inches='tight')
                plt.close(fig)
        
        print(f"\nOrder Grid PDF saved: {pdf_filename}")
        print(f"  - {pages_needed} pages generated")
        print(f"  - Shows S.O. (Scheduled), ADJ (Qwen changes), F.O. (Final)")
        
        return pdf_filename


if __name__ == "__main__":
    # 3-YEAR SIMULATION for Qwen decision-making analysis
    YEARS = 1
    TOTAL_DAYS = 365 * YEARS
    
    print(f"Starting {YEARS}-Year Bread Simulation with AI Operator...")
    print("This may take several minutes...\n")
    
    random.seed(42)
    
    sim = BreadSimulatorV4(total_days=TOTAL_DAYS, use_qwen=True)
    sim.run_simulation(verbose=True)
