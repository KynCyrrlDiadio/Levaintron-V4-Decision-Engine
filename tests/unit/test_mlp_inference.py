#!/usr/bin/env python3
"""
Test MLP Inference

Normalization must match training data_generator.py:
  inventory / 50.0, day_of_week / 6.0, hour / 23.0,
  sales_rate / 6.0, weather 0-1, holiday 0/1

For Levaintron-V4-Decision-Engine project.
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from Application_env.ai_orchestrator.mlp_decision_tools import get_mlp_engine


def main():
    print("=" * 60)
    print("Bread MLP Inference Test - Levaintron")
    print("=" * 60)

    engine = get_mlp_engine()

    test_cases = [
        {"name": "Critical stockout (ORDER 20)",
         "features": [0/50, 4/6, 10/23, 4.0/6, 0.8, 0.0], "expected": 20},
        {"name": "Very low stock (ORDER 20)",
         "features": [2/50, 1/6, 9/23, 3.5/6, 0.7, 0.0], "expected": 20},
        {"name": "Low inventory (ORDER 10)",
         "features": [5/50, 4/6, 10/23, 3.0/6, 0.8, 0.0], "expected": 10},
        {"name": "High inventory, low demand (ORDER 0)",
         "features": [30/50, 1/6, 15/23, 0.8/6, 0.5, 0.0], "expected": 0},
        {"name": "Medium inventory (ORDER 5)",
         "features": [15/50, 3/6, 12/23, 2.5/6, 0.7, 0.0], "expected": 5},
        {"name": "Empty shelf emergency (ORDER 20)",
         "features": [0/50, 5/6, 8/23, 4.5/6, 0.9, 0.0], "expected": 20},
        {"name": "Holiday rush low stock (ORDER 10)",
         "features": [6/50, 4/6, 10/23, 3.0/6, 0.8, 1.0], "expected": 10},
        {"name": "Overstocked summer (ORDER 0)",
         "features": [35/50, 2/6, 14/23, 1.0/6, 0.3, 0.0], "expected": 0},
        {"name": "Winter peak moderate stock (ORDER 5)",
         "features": [12/50, 5/6, 9/23, 3.5/6, 0.85, 0.0], "expected": 5},
    ]

    print("\nRunning test cases...\n")

    passed = 0
    total = len(test_cases)

    for tc in test_cases:
        name = tc["name"]
        expected = tc["expected"]
        features = tc["features"]

        result = engine.predict(features)
        decision = result["decision"]
        confidence = result["confidence"]
        match = decision == expected
        if match:
            passed += 1
        status = "PASS" if match else "FAIL"

        print(f"[{status}] {name}")
        print(f"       Decision: ORDER {decision} ({confidence:.1%} confidence)")
        print(f"       Expected: ORDER {expected}")
        if not match:
            probs = result.get("probabilities", {})
            print(f"       Probabilities: {probs}")
        print()

    print("=" * 60)
    print(f"Results: {passed}/{total} tests passed")
    if passed < total:
        print("NOTE: Some mismatches are expected - MLP learns statistical")
        print("      patterns, not exact rules. Check if decisions are sensible.")
    print("=" * 60)


if __name__ == "__main__":
    main()
