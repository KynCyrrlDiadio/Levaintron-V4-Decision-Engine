#!/usr/bin/env python3
"""
Training script for Seasonal-Aware Bread MLP v8.5 (Returns-Aware + 3-Day Lead Time)

Features (8 inputs):
  [0] current_inventory / 50.0
  [1] day_of_week / 6.0
  [2] expected_daily_sales / 10.0  (from daily_forecast)
  [3] actual_sales_rate / 10.0     (observed sales)
  [4] monthly_multiplier           (~0.78-1.28)
  [5] is_holiday                   (0 or 1)
  [6] pipeline_incoming / 60.0     (scheduled deliveries in next 3 days)
  [7] returns_rate / 20.0          (recent return rate 0-15%)

Outputs (3 classes, v9.1 full-tray):
  [0] ORDER 0  - Cancel / skip delivery
  [1] ORDER 5  - Light / trim
  [2] ORDER 10 - Standard delivery
  [3] ORDER 15 - Peak season standard
  [4] ORDER 20 - Emergency only

Usage:
    cd ~/Levaintron-V4-Decision-Engine
    python scripts/train_mlp_500101.py --samples 50000 --epochs 1000 --gpu 1

Output model: Application_env/ai_orchestrator/models/500101.pt
"""

import argparse
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "Application_env" / "ai_orchestrator"))

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset
import numpy as np

from mlp_engine.mlp_model import BreadMLP
from mlp_engine.data_generator_500101 import (
    generate_seasonal_training_data,
    seasonal_samples_to_tensors,
    get_seasonal_class_distribution
)

INPUT_SIZE = 8


def train_seasonal_model(
    samples=50000,
    epochs=1000,
    batch_size=256,
    lr=0.001,
    patience=150,
    gpu_id=1,
    save_path=None
):
    if save_path is None:
        save_path = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models" / "500101.pt"

    save_path = Path(save_path)
    save_path.parent.mkdir(parents=True, exist_ok=True)

    if torch.cuda.is_available():
        device = torch.device(f'cuda:{gpu_id}')
        print(f"Using GPU {gpu_id}: {torch.cuda.get_device_name(gpu_id)}")
    else:
        device = torch.device('cpu')
        print("Using CPU (no GPU available)")

    print(f"\n{'='*60}")
    print(f"  SEASONAL + RETURNS-AWARE MLP TRAINING (v8.5)")
    print(f"{'='*60}")
    print(f"  Samples:    {samples:,}")
    print(f"  Epochs:     {epochs}")
    print(f"  Batch:      {batch_size}")
    print(f"  LR:         {lr}")
    print(f"  Patience:   {patience}")
    print(f"  Device:     {device}")
    print(f"  Inputs:     {INPUT_SIZE} features (pipeline + returns_rate)")
    print(f"  Lead Time:  3 days (was 4)")
    print(f"  Save to:    {save_path}")
    print(f"{'='*60}\n")

    print("Generating seasonal-aware training data (with returns_rate)...")
    all_samples = generate_seasonal_training_data(samples)

    print(f"\nClass distribution:")
    dist = get_seasonal_class_distribution(all_samples)
    for k, v in dist.items():
        print(f"  ORDER {k:2d}: {v}")

    X, y = seasonal_samples_to_tensors(all_samples)
    print(f"  Feature shape: {X.shape} ({INPUT_SIZE} inputs per sample)")

    split = int(0.85 * len(X))
    X_train, X_val = X[:split], X[split:]
    y_train, y_val = y[:split], y[split:]

    train_ds = TensorDataset(
        torch.tensor(X_train, dtype=torch.float32),
        torch.tensor(y_train, dtype=torch.long)
    )
    val_ds = TensorDataset(
        torch.tensor(X_val, dtype=torch.float32),
        torch.tensor(y_val, dtype=torch.long)
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size)

    NUM_CLASSES = 3  # [0, 10, 20] — v9.1 full trays only (2026-07-31)
    model = BreadMLP(input_size=INPUT_SIZE, num_classes=NUM_CLASSES).to(device)
    params = sum(p.numel() for p in model.parameters())
    print(f"\nModel: {params:,} parameters ({INPUT_SIZE} inputs)")
    print(f"Architecture: {model}")

    class_counts = np.bincount(y_train, minlength=NUM_CLASSES)
    weights = 1.0 / (class_counts + 1)
    weights = weights / weights.sum() * NUM_CLASSES
    class_weights = torch.tensor(weights, dtype=torch.float32).to(device)
    print(f"\nClass weights: {class_weights.cpu().numpy()}")

    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = optim.Adam(model.parameters(), lr=lr)
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=50, factor=0.5)

    best_val_loss = float('inf')
    best_val_acc = 0
    patience_counter = 0
    best_state = None

    start_time = time.time()

    for epoch in range(epochs):
        model.train()
        train_loss = 0
        train_correct = 0
        train_total = 0

        for X_batch, y_batch in train_loader:
            X_batch, y_batch = X_batch.to(device), y_batch.to(device)
            optimizer.zero_grad()
            outputs = model(X_batch)
            loss = criterion(outputs, y_batch)
            loss.backward()
            optimizer.step()

            train_loss += loss.item()
            _, predicted = torch.max(outputs, 1)
            train_correct += (predicted == y_batch).sum().item()
            train_total += y_batch.size(0)

        model.eval()
        val_loss = 0
        val_correct = 0
        val_total = 0
        class_correct = [0] * NUM_CLASSES
        class_total = [0] * NUM_CLASSES

        with torch.no_grad():
            for X_batch, y_batch in val_loader:
                X_batch, y_batch = X_batch.to(device), y_batch.to(device)
                outputs = model(X_batch)
                loss = criterion(outputs, y_batch)
                val_loss += loss.item()
                _, predicted = torch.max(outputs, 1)
                val_correct += (predicted == y_batch).sum().item()
                val_total += y_batch.size(0)

                for i in range(NUM_CLASSES):
                    mask = y_batch == i
                    class_total[i] += mask.sum().item()
                    class_correct[i] += ((predicted == y_batch) & mask).sum().item()

        train_acc = train_correct / train_total
        val_acc = val_correct / val_total
        avg_val_loss = val_loss / len(val_loader)

        scheduler.step(avg_val_loss)

        ORDER_CLASSES = [0, 10, 20]
        if (epoch + 1) % 50 == 0 or epoch == 0:
            class_acc = []
            for i in range(NUM_CLASSES):
                acc = class_correct[i] / max(1, class_total[i]) * 100
                class_acc.append(f"O{ORDER_CLASSES[i]}:{acc:.0f}%")
            print(f"  Epoch {epoch+1:4d} | "
                  f"Train: {train_acc:.3f} | Val: {val_acc:.3f} | "
                  f"Loss: {avg_val_loss:.4f} | "
                  f"{' '.join(class_acc)}")

        if avg_val_loss < best_val_loss:
            best_val_loss = avg_val_loss
            best_val_acc = val_acc
            patience_counter = 0
            best_state = model.state_dict().copy()
        else:
            patience_counter += 1
            if patience_counter >= patience:
                print(f"\n  Early stopping at epoch {epoch+1} (patience={patience})")
                break

    elapsed = time.time() - start_time

    if best_state:
        model.load_state_dict(best_state)

    torch.save({
        'model_state_dict': model.state_dict(),
        'best_val_loss': best_val_loss,
        'best_val_acc': best_val_acc,
        'epochs_trained': epoch + 1,
        'model_type': 'seasonal_returns_v9.1_3class',
        'input_size': INPUT_SIZE,
        'lead_time_days': 3,
        'features': ['inventory/50', 'dow/6', 'expected_sales/10',
                     'actual_sales/10', 'monthly_mult', 'is_holiday',
                     'pipeline_incoming/60', 'returns_rate/20'],
        'classes': [0, 10, 20],
    }, str(save_path))

    print(f"\n{'='*60}")
    print(f"  TRAINING COMPLETE")
    print(f"{'='*60}")
    print(f"  Time:       {elapsed:.1f}s ({elapsed/60:.1f} min)")
    print(f"  Best Val:   {best_val_acc:.3f} accuracy, {best_val_loss:.4f} loss")
    print(f"  Epochs:     {epoch+1}")
    print(f"  Saved to:   {save_path}")
    print(f"{'='*60}")

    model.eval()
    with torch.no_grad():
        print("\nQuick inference test (8 features including pipeline + returns):")
        test_cases = [
            {"inv": 0,  "exp": 7.0, "act": 6.5, "mult": 1.28, "hol": 0, "dow": 5, "pipe": 0,  "ret": 1.0,  "label": "Empty, peak summer, no pipeline, low returns"},
            {"inv": 0,  "exp": 7.0, "act": 6.5, "mult": 1.28, "hol": 0, "dow": 5, "pipe": 20, "ret": 1.0,  "label": "Empty, peak summer, 20 coming, low returns"},
            {"inv": 5,  "exp": 5.0, "act": 5.5, "mult": 1.0,  "hol": 0, "dow": 2, "pipe": 10, "ret": 2.0,  "label": "Low stock, 10 pipeline, healthy returns"},
            {"inv": 12, "exp": 5.5, "act": 5.0, "mult": 1.0,  "hol": 0, "dow": 1, "pipe": 15, "ret": 1.5,  "label": "Target stock, 15 coming, healthy returns"},
            {"inv": 25, "exp": 4.0, "act": 3.5, "mult": 0.78, "hol": 0, "dow": 3, "pipe": 10, "ret": 8.0,  "label": "Overstocked, slow Jan, HIGH returns"},
            {"inv": 30, "exp": 5.5, "act": 5.0, "mult": 1.0,  "hol": 0, "dow": 0, "pipe": 0,  "ret": 12.0, "label": "Way overstocked, VERY HIGH returns"},
            {"inv": 8,  "exp": 7.5, "act": 7.0, "mult": 1.28, "hol": 0, "dow": 4, "pipe": 0,  "ret": 3.0,  "label": "Low stock, peak, no pipeline, moderate returns"},
            {"inv": 8,  "exp": 7.5, "act": 7.0, "mult": 1.28, "hol": 0, "dow": 4, "pipe": 20, "ret": 6.0,  "label": "Low stock, peak, 20 coming, elevated returns"},
            {"inv": 15, "exp": 5.0, "act": 5.0, "mult": 1.0,  "hol": 0, "dow": 1, "pipe": 10, "ret": 0.5,  "label": "Comfortable, 10 coming, zero returns"},
            {"inv": 15, "exp": 5.0, "act": 5.0, "mult": 1.0,  "hol": 0, "dow": 1, "pipe": 10, "ret": 9.0,  "label": "Comfortable, 10 coming, HIGH returns - should reduce"},
        ]

        ORDER_CLASSES_INF = [0, 10, 20]
        for tc in test_cases:
            features = torch.tensor([[
                tc["inv"] / 50.0,
                tc["dow"] / 6.0,
                tc["exp"] / 10.0,
                tc["act"] / 10.0,
                tc["mult"],
                float(tc["hol"]),
                tc["pipe"] / 60.0,
                tc["ret"] / 20.0,
            ]], dtype=torch.float32).to(device)

            logits = model(features)
            probs = torch.softmax(logits, dim=1)
            pred_class = torch.argmax(probs, dim=1).item()
            conf = probs[0][pred_class].item()
            order = ORDER_CLASSES_INF[pred_class]
            print(f"  inv={tc['inv']:2d}, exp={tc['exp']:.1f}, pipe={tc['pipe']:2d}, ret={tc['ret']:.1f}%, mult={tc['mult']:.2f} "
                  f"-> ORDER {order:2d} ({conf:.0%}) | {tc['label']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Train Seasonal+Returns Bread MLP v8.5')
    parser.add_argument('--samples', type=int, default=50000)
    parser.add_argument('--epochs', type=int, default=1000)
    parser.add_argument('--batch', type=int, default=256)
    parser.add_argument('--lr', type=float, default=0.001)
    parser.add_argument('--patience', type=int, default=150)
    parser.add_argument('--gpu', type=int, default=1)
    parser.add_argument('--output', type=str, default=None)
    args = parser.parse_args()

    train_seasonal_model(
        samples=args.samples,
        epochs=args.epochs,
        batch_size=args.batch,
        lr=args.lr,
        patience=args.patience,
        gpu_id=args.gpu,
        save_path=args.output,
    )
