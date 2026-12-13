#!/usr/bin/env python3
"""
Qwen Analyzer - Uses local Qwen model to analyze baseline comparisons
Generates natural language summaries of order trends and deviations
"""

import sys, os, json, argparse
import requests
from datetime import datetime

# Default Qwen endpoint (Ollama or similar)
QWEN_ENDPOINT = os.environ.get('QWEN_ENDPOINT', 'http://localhost:11434/api/generate')
QWEN_MODEL = os.environ.get('QWEN_MODEL', 'qwen2.5:7b')

def call_qwen(prompt, model=None, endpoint=None):
    """Call local Qwen model via Ollama API"""
    model = model or QWEN_MODEL
    endpoint = endpoint or QWEN_ENDPOINT
    
    try:
        response = requests.post(endpoint, json={
            "model": model,
            "prompt": prompt,
            "stream": False
        }, timeout=120)
        
        if response.status_code == 200:
            result = response.json()
            return result.get("response", "No response generated")
        else:
            return f"Error: {response.status_code} - {response.text}"
            
    except requests.exceptions.ConnectionError:
        return "Qwen not available (connection refused)"
    except Exception as e:
        return f"Qwen error: {str(e)}"

def analyze_single_store_change(store_name, store_id, baseline, current):
    """Generate Qwen analysis for a single store's changes"""
    
    baseline_w1 = baseline.get("week1_total", 0)
    baseline_w2 = baseline.get("week2_total", 0)
    current_w1 = current.get("week1_total", 0)
    current_w2 = current.get("week2_total", 0)
    
    w1_diff = current_w1 - baseline_w1
    w2_diff = current_w2 - baseline_w2
    w1_pct = (w1_diff / baseline_w1 * 100) if baseline_w1 else 0
    w2_pct = (w2_diff / baseline_w2 * 100) if baseline_w2 else 0
    
    prompt = f"""Analyze this order data change for {store_name} (Store ID: {store_id}):

BASELINE (previous):
- Week 1 Total: {baseline_w1} orders
- Week 2 Total: {baseline_w2} orders

CURRENT:
- Week 1 Total: {current_w1} orders ({w1_diff:+d}, {w1_pct:+.1f}%)
- Week 2 Total: {current_w2} orders ({w2_diff:+d}, {w2_pct:+.1f}%)

In 2-3 sentences, describe:
1. Whether orders are increasing, decreasing, or stable
2. If this change is significant (>10% is notable)
3. Any pattern you observe (e.g., one week ramping up while another stable)

Be concise and factual."""

    return call_qwen(prompt)

def analyze_route_summary(route_results):
    """Generate Qwen analysis for all Route 7001 stores"""
    
    stores_with_changes = []
    stores_stable = []
    
    for store in route_results.get("stores", []):
        if store.get("changes_detected"):
            stores_with_changes.append({
                "name": store["store_name"],
                "summary": store.get("change_summary", "Unknown change")
            })
        else:
            stores_stable.append(store["store_name"])
    
    changes_text = "\n".join([f"- {s['name']}: {s['summary']}" for s in stores_with_changes])
    stable_text = ", ".join(stores_stable[:5]) + (f" and {len(stores_stable)-5} more" if len(stores_stable) > 5 else "")
    
    prompt = f"""Summarize the order monitoring results for Route 7001 (34 stores):

STORES WITH CHANGES ({len(stores_with_changes)}):
{changes_text if changes_text else "None"}

STABLE STORES ({len(stores_stable)}):
{stable_text if stable_text else "All stores have changes"}

In 3-4 sentences:
1. Overall trend assessment (route is ramping up, declining, or stable)
2. Highlight any stores with significant changes (>20%)
3. Any patterns across store types (e.g., grocery vs fast food)

Be concise and actionable for a route driver."""

    return call_qwen(prompt)

def compare_baselines(baseline1, baseline2, store_name=None):
    """Compare two baselines and generate Qwen analysis"""
    
    b1_date = baseline1.get("baseline_date", "Unknown")
    b2_date = baseline2.get("baseline_date", "Unknown")
    b1_type = baseline1.get("baseline_type", "unknown")
    b2_type = baseline2.get("baseline_type", "unknown")
    
    b1_w1 = baseline1.get("week1_total", 0)
    b1_w2 = baseline1.get("week2_total", 0)
    b2_w1 = baseline2.get("week1_total", 0)
    b2_w2 = baseline2.get("week2_total", 0)
    
    store_label = store_name or baseline1.get("store_name", "Store")
    
    prompt = f"""Compare these two baselines for {store_label}:

BASELINE 1 ({b1_type} - {b1_date}):
- Week 1 FO Total: {b1_w1}
- Week 2 FO Total: {b1_w2}

BASELINE 2 ({b2_type} - {b2_date}):
- Week 1 FO Total: {b2_w1}
- Week 2 FO Total: {b2_w2}

CHANGES:
- Week 1: {b2_w1 - b1_w1:+d} orders ({((b2_w1-b1_w1)/b1_w1*100) if b1_w1 else 0:+.1f}%)
- Week 2: {b2_w2 - b1_w2:+d} orders ({((b2_w2-b1_w2)/b1_w2*100) if b1_w2 else 0:+.1f}%)

In 2-3 sentences, describe the trend between these baselines. Is demand ramping up, declining, or stable? Any notable patterns?"""

    return call_qwen(prompt)

def main():
    parser = argparse.ArgumentParser(description='Qwen Analyzer for Order Trends')
    parser.add_argument('--mode', required=True,
                        choices=['single', 'route', 'compare'],
                        help='Analysis mode')
    parser.add_argument('--data', help='JSON data to analyze (or use stdin)')
    parser.add_argument('--endpoint', help='Override Qwen endpoint')
    parser.add_argument('--model', help='Override Qwen model')
    
    args = parser.parse_args()
    
    # Read data from args or stdin
    if args.data:
        data = json.loads(args.data)
    else:
        data = json.load(sys.stdin)
    
    if args.mode == 'single':
        result = analyze_single_store_change(
            data.get("store_name", "Unknown"),
            data.get("store_id", "Unknown"),
            data.get("baseline", {}),
            data.get("current", {})
        )
    elif args.mode == 'route':
        result = analyze_route_summary(data)
    elif args.mode == 'compare':
        result = compare_baselines(
            data.get("baseline1", {}),
            data.get("baseline2", {}),
            data.get("store_name")
        )
    else:
        result = f"Unknown mode: {args.mode}"
    
    print(json.dumps({"analysis": result}))

if __name__ == "__main__":
    main()
