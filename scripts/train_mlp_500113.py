#!/usr/bin/env python3
"""
Train MLP for Mock up English Muffin Extra Crisp 6PK (SKU 500113).

TF 18, 4 classes [0, 18, 36, 54], 12-day shelf life, 3-day lead time.
Strong seasonal swing (0.60-1.35). Multipliers loaded from DB.

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python scripts/train_mlp_500113.py --samples 30000
    python scripts/train_mlp_500113.py --samples 100000 --epochs 1000

Output model: Application_env/ai_orchestrator/models/500113.pt
"""
import argparse
import sys
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "Application_env" / "ai_orchestrator"))

from mlp_engine.mlp_model import BreadMLP
from mlp_engine.data_generator_500113 import (
    generate_training_data,
    samples_to_tensors,
    get_class_distribution,
    ORDER_CLASSES,
    SKU,
    PRODUCT_NAME,
    TRAY_FACTOR,
    SHELF_LIFE_DAYS,
)

MODELS_DIR = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models"


def train_muffin(
    num_samples: int = 30000,
    epochs: int = 500,
    batch_size: int = 64,
    learning_rate: float = 0.001,
    val_split: float = 0.2,
    target_accuracy: float = 0.96,
    early_stop_patience: int = 100,
):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Training on: {device}")
    if device.type == "cuda":
        print(f"GPU: {torch.cuda.get_device_name(0)}")

    print(f"\n{'='*70}")
    print(f"SKU {SKU} — {PRODUCT_NAME}")
    print(f"TF {TRAY_FACTOR} | {len(ORDER_CLASSES)} classes: {ORDER_CLASSES}")
    print(f"Shelf life: {SHELF_LIFE_DAYS} days")
    print(f"{'='*70}")

    print(f"\nGenerating {num_samples:,} training samples...")
    samples = generate_training_data(num_samples)
    print(f"Class distribution: {get_class_distribution(samples)}")

    X, y = samples_to_tensors(samples)

    split_idx = int(len(X) * (1 - val_split))
    X_train, X_val = X[:split_idx], X[split_idx:]
    y_train, y_val = y[:split_idx], y[split_idx:]

    X_train_t = torch.from_numpy(X_train).to(device)
    y_train_t = torch.from_numpy(y_train).to(device)
    X_val_t = torch.from_numpy(X_val).to(device)
    y_val_t = torch.from_numpy(y_val).to(device)

    train_dataset = TensorDataset(X_train_t, y_train_t)
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)

    num_classes = len(ORDER_CLASSES)
    model = BreadMLP(input_size=8, num_classes=num_classes).to(device)
    print(f"Model parameters: {model.count_parameters():,}")

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=learning_rate)
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode='min', patience=15, factor=0.5)

    best_val_acc = 0.0
    best_val_loss = float('inf')
    best_model_state = None
    patience_counter = 0
    start_time = time.time()

    print(f"\nTarget accuracy: {target_accuracy:.1%}")
    print(f"Early stop patience: {early_stop_patience} epochs")
    print("-" * 70)

    for epoch in range(epochs):
        model.train()
        train_loss = 0.0
        train_correct = 0
        train_total = 0

        for batch_X, batch_y in train_loader:
            optimizer.zero_grad()
            outputs = model(batch_X)
            loss = criterion(outputs, batch_y)
            loss.backward()
            optimizer.step()

            train_loss += loss.item() * batch_X.size(0)
            _, predicted = outputs.max(1)
            train_total += batch_y.size(0)
            train_correct += predicted.eq(batch_y).sum().item()

        train_loss /= train_total
        train_acc = train_correct / train_total

        model.eval()
        with torch.no_grad():
            val_outputs = model(X_val_t)
            val_loss = criterion(val_outputs, y_val_t).item()
            _, val_predicted = val_outputs.max(1)
            val_acc = val_predicted.eq(y_val_t).sum().item() / len(y_val_t)

        scheduler.step(val_loss)

        improved = False
        if val_acc > best_val_acc:
            best_val_acc = val_acc
            best_val_loss = val_loss
            best_model_state = model.state_dict().copy()
            patience_counter = 0
            improved = True
        else:
            patience_counter += 1

        if (epoch + 1) % 10 == 0:
            lr = optimizer.param_groups[0]['lr']
            status = " ** NEW BEST **" if improved else ""
            print(f"Epoch {epoch+1:3d}/{epochs} | "
                  f"Train: {train_loss:.4f} / {train_acc:.4f} | "
                  f"Val: {val_loss:.4f} / {val_acc:.4f} | "
                  f"LR: {lr:.6f}{status}")

        if val_acc >= target_accuracy:
            print(f"\n*** TARGET ACCURACY {target_accuracy:.1%} REACHED at epoch {epoch+1}! ***")
            break

        if patience_counter >= early_stop_patience:
            print(f"\n*** Early stopping: No improvement for {early_stop_patience} epochs ***")
            break

    if best_model_state:
        model.load_state_dict(best_model_state)

    elapsed = time.time() - start_time
    print(f"\nTraining completed in {elapsed:.1f}s")
    print(f"Best validation accuracy: {best_val_acc:.4f} ({best_val_acc*100:.1f}%)")
    print(f"Best validation loss: {best_val_loss:.4f}")

    # Save model
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    save_path = Path(MODELS_DIR) / "500113.pt"
    torch.save({
        "model_state_dict": model.state_dict(),
        "input_size": 8,
        "num_classes": num_classes,
        "order_classes": ORDER_CLASSES,
        "product_id": SKU,
        "product_name": PRODUCT_NAME,
        "tray_factor": TRAY_FACTOR,
        "shelf_life_days": SHELF_LIFE_DAYS,
        "training_config": {
            "num_samples": num_samples,
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "val_split": val_split,
        },
        "best_val_acc": best_val_acc,
        "best_val_loss": best_val_loss,
        "trained_at": datetime.now().isoformat(),
    }, save_path)
    print(f"Model saved to: {save_path}")

    # Per-class accuracy
    model.eval()
    with torch.no_grad():
        val_outputs = model(X_val_t)
        _, val_preds = val_outputs.max(1)

    print("\nPer-class accuracy:")
    for cls_idx, cls_name in enumerate(ORDER_CLASSES):
        mask = y_val_t == cls_idx
        if mask.sum() > 0:
            acc = (val_preds[mask] == y_val_t[mask]).float().mean().item()
            print(f"  ORDER {cls_name:2d}: {acc:.4f} ({acc*100:.1f}%) — {mask.sum().item()} samples")

    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=f"Train MLP for {SKU}")
    parser.add_argument("--samples", type=int, default=30000, help="Number of training samples")
    parser.add_argument("--epochs", type=int, default=500, help="Max epochs")
    parser.add_argument("--target", type=float, default=0.96, help="Target accuracy")
    args = parser.parse_args()

    train_muffin(num_samples=args.samples, epochs=args.epochs, target_accuracy=args.target)
