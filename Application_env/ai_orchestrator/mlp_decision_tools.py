#!/usr/bin/env python3
"""
MLP Decision Tools v8.5 - Neural Network Ordering Recommendations
Integrates trained PyTorch MLP (8 inputs, ~12K params) with Qwen Agent tool registry

v8.5 Architecture:
    Qwen Agent -> get_mlp_recommendation -> build 8 features -> MLP inference
    Features: [inventory/50, dow/7, expected_sales/10, actual_sales/10,
               monthly_mult, is_holiday, pipeline/60, returns_rate/20]

The MLP sits between the AI agent and the Selenium ordering tools:
    Qwen Agent -> MLP decision -> per-date recommendations
    Qwen Agent can override decisions or pass to HUB pipeline
"""

import os
import sys
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Optional, Any

sys.path.insert(0, str(Path(__file__).parent))

try:
    import torch
    import torch.nn as nn
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    print("WARNING: PyTorch not available. MLP will use rule-based fallback.")

from database_crumbs.Autonomous_Inventory.config import get_database

SEASONAL_MODEL_PATH = Path(__file__).parent / "models" / "500101.pt"
LEGACY_MODEL_PATH = Path(__file__).parent / "models" / "bread_mlp.pt"


class BreadMLPv85(nn.Module):
    """v8.5 MLP: 8 inputs -> [128, 64, 32] hidden -> 4 classes [0, 5, 10, 20]"""

    def __init__(self, input_size=8, hidden_sizes=None, num_classes=4, dropout=0.2):
        super().__init__()
        if hidden_sizes is None:
            hidden_sizes = [128, 64, 32]
        layers = []
        prev_size = input_size
        for i, hidden_size in enumerate(hidden_sizes):
            layers.append(nn.Linear(prev_size, hidden_size))
            layers.append(nn.ReLU())
            if i < len(hidden_sizes) - 1:
                layers.append(nn.Dropout(dropout))
            prev_size = hidden_size
        self.hidden = nn.Sequential(*layers)
        self.output = nn.Linear(prev_size, num_classes)

    def forward(self, x):
        x = self.hidden(x)
        return self.output(x)


class MLPDecisionEngine:
    """
    v8.5 MLP-powered ordering decision engine.
    Loads trained PyTorch model, queries live inventory from PostgreSQL,
    and returns structured ordering recommendations.
    """

    ORDER_CLASSES = [0, 5, 10, 20]

    def __init__(self, model_path: str = None, device: str = None):
        self.model = None
        self.input_size = 8
        self.device = device or ('cuda:1' if TORCH_AVAILABLE and torch.cuda.is_available() else 'cpu')
        self.model_path = model_path or str(SEASONAL_MODEL_PATH)

        if not os.path.exists(self.model_path):
            self.model_path = str(LEGACY_MODEL_PATH)

        self._load_model()

    def _load_model(self):
        if not TORCH_AVAILABLE:
            print("MLP Decision Engine: PyTorch not available, using fallback")
            return

        if not os.path.exists(self.model_path):
            print(f"MLP Decision Engine: No model found at {self.model_path}")
            return

        try:
            checkpoint = torch.load(self.model_path, map_location=self.device, weights_only=False)

            if isinstance(checkpoint, dict):
                self.input_size = checkpoint.get('input_size', 8)

            self.model = BreadMLPv85(input_size=self.input_size)

            if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
                self.model.load_state_dict(checkpoint['model_state_dict'])
            elif isinstance(checkpoint, dict) and 'state_dict' in checkpoint:
                self.model.load_state_dict(checkpoint['state_dict'])
            else:
                self.model.load_state_dict(checkpoint)

            self.model.to(self.device)
            self.model.eval()

            params = sum(p.numel() for p in self.model.parameters())
            print(f"MLP Decision Engine: Loaded v8.5 model ({params:,} params, {self.input_size} inputs) on {self.device}")

        except Exception as e:
            print(f"MLP Decision Engine: Failed to load model: {e}")
            self.model = None

    def _get_forecast(self, product_id: str, target_date: datetime, db) -> Dict:
        dow_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        try:
            db.cursor.execute('''
                SELECT expected_sales, monthly_multiplier, dow_multiplier
                FROM daily_forecast
                WHERE sku = %s AND store_id = '70012004'
                  AND day_of_week = %s AND month = %s
                LIMIT 1
            ''', (product_id, dow_names[target_date.weekday()], target_date.month))

            result = db.cursor.fetchone()
            if result:
                return {
                    'expected_sales': float(result['expected_sales']),
                    'monthly_multiplier': float(result['monthly_multiplier']),
                    'source': 'daily_forecast'
                }
        except Exception as e:
            print(f"\n{'='*60}")
            print(f"⚠️  CRITICAL: Forecast DB query FAILED for product {product_id}")
            print(f"    Error: {e}")
            print(f"    MLP will NOT proceed with estimated data.")
            print(f"{'='*60}\n")
            raise RuntimeError(f"Forecast query failed for {product_id}: {e}. Pipeline cannot proceed with estimated data.")

        month_mults = {
            1: 1.10, 2: 1.05, 3: 0.95, 4: 0.85, 5: 0.80, 6: 0.70,
            7: 0.75, 8: 0.80, 9: 0.90, 10: 1.00, 11: 1.10, 12: 1.15
        }
        dow_mults = {0: 1.0, 1: 0.9, 2: 0.8, 3: 1.0, 4: 1.2, 5: 1.3, 6: 0.7}
        mm = month_mults.get(target_date.month, 1.0)
        dm = dow_mults.get(target_date.weekday(), 1.0)
        return {
            'expected_sales': round(4.0 * mm * dm, 2),
            'monthly_multiplier': mm,
            'source': 'seasonal_defaults'
        }

    def _get_actual_sales_rate(self, product_id: str, db) -> float:
        try:
            fourteen_days_ago = (datetime.now() - timedelta(days=14)).strftime('%Y-%m-%d')
            db.cursor.execute('''
                SELECT COUNT(*) as sold_count
                FROM product_tokens
                WHERE product_id = %s AND status = 'sold' AND consumed_date >= %s
            ''', (product_id, fourteen_days_ago))
            result = db.cursor.fetchone()
            sold = result['sold_count'] if result else 0
            if sold > 0:
                return sold / 14.0
        except Exception as e:
            print(f"\n{'='*60}")
            print(f"⚠️  CRITICAL: Sales rate DB query FAILED for product {product_id}")
            print(f"    Error: {e}")
            print(f"    MLP will NOT proceed with estimated data.")
            print(f"{'='*60}\n")
            raise RuntimeError(f"Sales rate query failed for {product_id}: {e}. Pipeline cannot proceed with estimated data.")
        return 0.0

    def _get_returns_rate(self, product_id: str, db) -> float:
        try:
            thirty_days_ago = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')

            db.cursor.execute('''
                SELECT COALESCE(SUM(units_returned), 0) as returned
                FROM returns_invoices
                WHERE product_id = %s AND invoice_date >= %s
            ''', (product_id, thirty_days_ago))
            returned = db.cursor.fetchone()['returned'] or 0

            db.cursor.execute('''
                SELECT COUNT(*) as delivered
                FROM product_tokens
                WHERE product_id = %s AND arrival_date >= %s
            ''', (product_id, thirty_days_ago))
            delivered = db.cursor.fetchone()['delivered'] or 0

            if delivered > 0:
                return (returned / delivered) * 100.0
        except Exception as e:
            print(f"\n{'='*60}")
            print(f"⚠️  CRITICAL: Returns rate DB query FAILED for product {product_id}")
            print(f"    Error: {e}")
            print(f"    MLP will NOT proceed with estimated data.")
            print(f"{'='*60}\n")
            raise RuntimeError(f"Returns rate query failed for {product_id}: {e}. Pipeline cannot proceed with estimated data.")
        return 0.0

    def _get_pipeline_incoming(self, product_id: str, db) -> int:
        try:
            today = datetime.now().strftime('%Y-%m-%d')
            db.cursor.execute('''
                SELECT COALESCE(SUM(mlp_decision), 0) as pipeline
                FROM mlp_order_log
                WHERE product_id = %s AND delivery_date > %s
                  AND hub_write_success = true
            ''', (product_id, today))
            result = db.cursor.fetchone()
            return int(result['pipeline']) if result else 0
        except Exception as e:
            print(f"\n{'='*60}")
            print(f"⚠️  CRITICAL: Pipeline incoming DB query FAILED for product {product_id}")
            print(f"    Error: {e}")
            print(f"    MLP will NOT proceed with estimated data.")
            print(f"{'='*60}\n")
            raise RuntimeError(f"Pipeline incoming query failed for {product_id}: {e}. Pipeline cannot proceed with estimated data.")

    def _build_features_v85(self, product_id: str, stock_level: int,
                             db, target_date: datetime = None,
                             pipeline_override: int = None) -> tuple:
        if target_date is None:
            target_date = datetime.now() + timedelta(days=3)

        forecast = self._get_forecast(product_id, target_date, db)
        actual_sales = self._get_actual_sales_rate(product_id, db)
        returns_rate = self._get_returns_rate(product_id, db)
        pipeline = pipeline_override if pipeline_override is not None else self._get_pipeline_incoming(product_id, db)

        dow = target_date.weekday()
        is_holiday = 0.0

        features = [
            min(stock_level / 50.0, 2.0),
            dow / 7.0,
            min(forecast['expected_sales'] / 10.0, 2.0),
            min(actual_sales / 10.0, 2.0),
            forecast['monthly_multiplier'],
            is_holiday,
            min(pipeline / 60.0, 2.0),
            min(returns_rate / 20.0, 2.0),
        ]

        metadata = {
            'stock_level': stock_level,
            'expected_sales': forecast['expected_sales'],
            'actual_sales_rate': round(actual_sales, 2),
            'monthly_multiplier': forecast['monthly_multiplier'],
            'returns_rate': round(returns_rate, 2),
            'pipeline_incoming': pipeline,
            'day_of_week': dow,
            'target_date': target_date.strftime('%Y-%m-%d'),
            'forecast_source': forecast['source'],
        }

        return features, metadata

    def predict(self, features: list) -> Dict:
        if self.model is not None and TORCH_AVAILABLE:
            return self._predict_mlp(features)
        return self._predict_fallback(features)

    def _predict_mlp(self, features: list) -> Dict:
        with torch.no_grad():
            x = torch.tensor([features], dtype=torch.float32).to(self.device)
            logits = self.model(x)
            probs = torch.softmax(logits, dim=1)
            predicted_class = torch.argmax(probs, dim=1).item()
            confidence = probs[0][predicted_class].item()
            decision = self.ORDER_CLASSES[predicted_class]

            return {
                'decision': decision,
                'confidence': round(confidence, 4),
                'probabilities': {
                    '0_loaves': round(probs[0][0].item(), 4),
                    '5_loaves': round(probs[0][1].item(), 4),
                    '10_loaves': round(probs[0][2].item(), 4),
                    '20_loaves': round(probs[0][3].item(), 4)
                },
                'method': 'mlp_v85_seasonal'
            }

    def _predict_fallback(self, features: list) -> Dict:
        stock = features[0] * 50.0
        expected = features[2] * 10.0
        actual = features[3] * 10.0
        pipeline = features[6] * 60.0
        returns_rate = features[7] * 20.0

        sales = max(expected, actual, 1.0)
        effective_stock = stock + pipeline
        days_eff = effective_stock / sales

        if returns_rate > 8 and days_eff > 3:
            decision, confidence = 0, 0.85
        elif returns_rate > 5 and days_eff > 4:
            decision, confidence = 5, 0.75
        elif days_eff > 6:
            decision, confidence = 5 if sales < 6 else 0, 0.80
        elif days_eff < 2:
            decision, confidence = 20, 0.90
        elif days_eff < 4:
            decision, confidence = 10, 0.85
        else:
            decision, confidence = 5, 0.70

        return {
            'decision': decision,
            'confidence': confidence,
            'probabilities': {
                '0_loaves': 0.85 if decision == 0 else 0.03,
                '5_loaves': 0.85 if decision == 5 else 0.05,
                '10_loaves': 0.85 if decision == 10 else 0.05,
                '20_loaves': 0.85 if decision == 20 else 0.02
            },
            'days_effective': round(days_eff, 1),
            'method': 'fallback_v85'
        }

    def _log_decision(self, product_id: str, features: list, metadata: Dict,
                      prediction: Dict, db):
        try:
            db.cursor.execute('''
                INSERT INTO mlp_order_log
                (product_id, store_id, delivery_date, current_stock,
                 expected_sales, actual_sales_rate, monthly_multiplier,
                 pipeline_incoming, returns_rate, day_of_week, is_holiday,
                 mlp_decision, mlp_confidence, mlp_method, features)
                VALUES (%s, '70012004', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ''', (
                product_id,
                metadata.get('target_date'),
                metadata.get('stock_level'),
                metadata.get('expected_sales'),
                metadata.get('actual_sales_rate'),
                metadata.get('monthly_multiplier'),
                metadata.get('pipeline_incoming'),
                metadata.get('returns_rate'),
                metadata.get('day_of_week'),
                False,
                prediction['decision'],
                prediction['confidence'],
                prediction['method'],
                json.dumps(features)
            ))
            db.conn.commit()
        except Exception as e:
            print(f"Warning: Failed to log MLP decision: {e}")
            try:
                db.conn.rollback()
            except:
                pass

    def _generate_reasoning(self, stock, sales, days_eff, decision, confidence,
                           pipeline=0, returns_rate=0.0):
        parts = [f"Stock: {stock} units"]
        if pipeline > 0:
            parts.append(f"+ {pipeline} pipeline")
        parts.append(f"({days_eff:.1f} days eff.)")
        parts.append(f"Sales: {sales:.1f}/day")
        if returns_rate > 0:
            parts.append(f"Returns: {returns_rate:.1f}%")

        action_map = {0: "No order", 5: "Order 5", 10: "Order 10", 20: "Order 20"}
        parts.append(f"-> {action_map.get(decision, f'Order {decision}')} [{confidence:.0%}]")
        return " | ".join(parts)

    def get_recommendation(self, product_id: str,
                           pipeline_incoming: int = None) -> Dict:
        try:
            db = get_database()

            db.cursor.execute('''
                SELECT COUNT(*) as total_units
                FROM product_tokens
                WHERE product_id = %s AND status = 'in_stock'
            ''', (str(product_id),))
            result = db.cursor.fetchone()
            stock_level = result['total_units'] if result else 0

            db.cursor.execute('''
                SELECT product_name, tray_factor FROM products WHERE product_id = %s
            ''', (str(product_id),))
            product_info = db.cursor.fetchone()
            product_name = product_info['product_name'] if product_info else 'Unknown'
            tray_factor = product_info['tray_factor'] if product_info and product_info['tray_factor'] else 9

            target_date = datetime.now() + timedelta(days=3)
            features, metadata = self._build_features_v85(
                product_id, stock_level, db,
                target_date=target_date,
                pipeline_override=pipeline_incoming
            )
            prediction = self.predict(features)
            self._log_decision(product_id, features, metadata, prediction, db)

            sales = max(metadata['expected_sales'], metadata['actual_sales_rate'], 1.0)
            effective_stock = stock_level + metadata['pipeline_incoming']
            days_eff = effective_stock / sales

            num_trays = prediction['decision'] / tray_factor if tray_factor > 0 else prediction['decision']
            total_units = prediction['decision']

            result = {
                'success': True,
                'product_id': product_id,
                'product_name': product_name,
                'current_stock': stock_level,
                'estimated_sales_rate': metadata['actual_sales_rate'],
                'expected_sales': metadata['expected_sales'],
                'days_effective_inventory': round(days_eff, 1),
                'monthly_multiplier': metadata['monthly_multiplier'],
                'returns_rate': metadata['returns_rate'],
                'pipeline_incoming': metadata['pipeline_incoming'],
                'recommendation': prediction['decision'],
                'confidence': prediction['confidence'],
                'probabilities': prediction['probabilities'],
                'method': prediction['method'],
                'tray_factor': tray_factor,
                'trays_needed': round(num_trays, 2),
                'total_units': total_units,
                'delivery_date': target_date.strftime('%Y-%m-%d'),
                'reasoning': self._generate_reasoning(
                    stock_level, sales, days_eff,
                    prediction['decision'], prediction['confidence'],
                    metadata['pipeline_incoming'], metadata['returns_rate']
                ),
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'can_override': True,
                'message': (
                    f"MLP v8.5 recommends ordering {prediction['decision']} loaves "
                    f"({round(num_trays, 2)} trays x {tray_factor} = {total_units} units) "
                    f"for {target_date.strftime('%b %d')} "
                    f"(confidence: {prediction['confidence']:.1%}) for {product_name}"
                )
            }

            db.close()
            return result

        except Exception as e:
            return {'success': False, 'error': str(e), 'product_id': product_id}

    def get_recent_decisions(self, product_id: str = None, limit: int = 10) -> Dict:
        try:
            db = get_database()
            if product_id:
                db.cursor.execute('''
                    SELECT product_id, decision_time::text, delivery_date::text,
                           current_stock, expected_sales, actual_sales_rate,
                           pipeline_incoming, returns_rate,
                           mlp_decision, mlp_confidence, mlp_method,
                           was_overridden, override_reason,
                           hub_write_success
                    FROM mlp_order_log WHERE product_id = %s
                    ORDER BY decision_time DESC LIMIT %s
                ''', (str(product_id), limit))
            else:
                db.cursor.execute('''
                    SELECT product_id, decision_time::text, delivery_date::text,
                           current_stock, expected_sales, actual_sales_rate,
                           pipeline_incoming, returns_rate,
                           mlp_decision, mlp_confidence, mlp_method,
                           was_overridden, override_reason,
                           hub_write_success
                    FROM mlp_order_log ORDER BY decision_time DESC LIMIT %s
                ''', (limit,))

            decisions = []
            for row in db.cursor.fetchall():
                decisions.append(dict(row))

            db.close()
            return {
                'success': True,
                'decisions': decisions,
                'count': len(decisions),
                'message': f"Retrieved {len(decisions)} recent MLP v8.5 decisions"
            }
        except Exception as e:
            return {'success': False, 'error': str(e), 'decisions': []}


_mlp_engine = None

def get_mlp_engine() -> MLPDecisionEngine:
    global _mlp_engine
    if _mlp_engine is None:
        _mlp_engine = MLPDecisionEngine()
    return _mlp_engine


def get_mlp_recommendation(product_id: str, pipeline_incoming: int = None) -> Dict:
    engine = get_mlp_engine()
    return engine.get_recommendation(product_id, pipeline_incoming)


def get_mlp_recent_decisions(product_id: str = None, limit: int = 10) -> Dict:
    engine = get_mlp_engine()
    return engine.get_recent_decisions(product_id, limit)


def get_mlp_tools_for_agent() -> Dict:
    return {
        'get_mlp_recommendation': {
            'description': (
                'Get MLP v8.5 neural network ordering recommendation for a product. '
                'Uses 8 input features: inventory, day of week, expected sales, '
                'actual sales rate, seasonal multiplier, holiday flag, '
                'pipeline incoming, and 14-day return rate. '
                'Returns recommendation to order 0, 5, 10, or 20 loaves with confidence score.'
            ),
            'parameters': {
                'product_id': 'str - Product ID (e.g., "500101")',
                'pipeline_incoming': 'int - Optional override for pipeline units (from HUB scraper)'
            },
            'function': get_mlp_recommendation
        },
        'get_mlp_recent_decisions': {
            'description': (
                'View recent MLP v8.5 ordering decisions from the log. '
                'Shows past recommendations with all 8 input features, '
                'confidence scores, HUB write status, and override history.'
            ),
            'parameters': {
                'product_id': 'str - Optional product ID filter',
                'limit': 'int - Maximum decisions to return (default: 10)'
            },
            'function': get_mlp_recent_decisions
        }
    }


if __name__ == "__main__":
    print("MLP Decision Tools v8.5 - Test Mode\n")
    engine = MLPDecisionEngine()

    test_features = [
        [0.10, 0.14, 0.40, 0.30, 1.05, 0.0, 0.0, 0.05],
        [0.60, 0.57, 0.40, 0.30, 1.05, 0.0, 0.50, 0.02],
        [0.30, 0.43, 0.50, 0.40, 0.80, 0.0, 0.10, 0.00],
        [0.04, 0.71, 0.60, 0.50, 1.15, 0.0, 0.00, 0.01],
    ]

    labels = [
        "Low stock, no pipeline",
        "High stock, big pipeline",
        "Medium stock, some pipeline",
        "Critical stock, no pipeline"
    ]

    for features, label in zip(test_features, labels):
        result = engine.predict(features)
        stock = features[0] * 50
        pipeline = features[6] * 60
        print(f"{label} (stock={stock:.0f}, pipeline={pipeline:.0f}):")
        print(f"  -> Decision: ORDER {result['decision']} ({result['confidence']:.1%})")
        print(f"  -> Method: {result['method']}")
        print()
