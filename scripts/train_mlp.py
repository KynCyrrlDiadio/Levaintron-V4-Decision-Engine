#!/usr/bin/env python3
"""
Train the Bread MLP Model

Usage:
    python scripts/train_mlp.py
    python scripts/train_mlp.py --samples 1000 --epochs 200

For Levaintron-V4-Decision-Engine project.
"""
import argparse
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from Application_env.ai_orchestrator.mlp_engine import train_model, evaluate_model

# Default model save path
MODEL_DIR = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models"


def main():
    parser = argparse.ArgumentParser(description="Train the Bread MLP model")
    parser.add_argument("--samples", type=int, default=10000,
                        help="Number of training samples (default: 10000)")
    parser.add_argument("--epochs", type=int, default=500,
                        help="Training epochs (default: 500)")
    parser.add_argument("--batch-size", type=int, default=32,
                        help="Batch size (default: 32)")
    parser.add_argument("--lr", type=float, default=0.001,
                        help="Learning rate (default: 0.001)")
    parser.add_argument("--device", type=str, default="auto",
                        choices=["auto", "cuda", "cpu"],
                        help="Device (default: auto)")
    parser.add_argument("--output", type=str, default=None,
                        help="Model output path")

    args = parser.parse_args()

    # Ensure model directory exists
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    output_path = args.output or str(MODEL_DIR / "bread_mlp.pt")

    print("=" * 60)
    print("Bread MLP Model Training - Levaintron")
    print("=" * 60)
    print(f"Samples: {args.samples}")
    print(f"Epochs: {args.epochs}")
    print(f"Batch size: {args.batch_size}")
    print(f"Learning rate: {args.lr}")
    print(f"Device: {args.device}")
    print(f"Output: {output_path}")
    print("=" * 60)

    # Train
    model, history = train_model(
        num_samples=args.samples,
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        device=args.device,
        model_save_path=output_path,
        verbose=True
    )

    # Evaluate
    print("\n" + "=" * 60)
    print("Evaluating on fresh test data...")
    print("=" * 60)

    metrics = evaluate_model(model, num_samples=200, device=args.device)

    print(f"\nFinal Results:")
    print(f"  Test Accuracy: {metrics['accuracy']:.4f}")
    print(f"  Avg Confidence: {metrics['avg_confidence']:.4f}")
    print(f"  Per-class accuracy:")
    for decision, acc in metrics['class_accuracy'].items():
        print(f"    Order {decision}: {acc:.4f}")

    print("\n" + "=" * 60)
    print(f"Model saved to: {output_path}")
    print("Training complete!")
    print("=" * 60)


if __name__ == "__main__":
    main()
