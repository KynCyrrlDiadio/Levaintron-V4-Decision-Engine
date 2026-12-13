#!/usr/bin/env python3
"""
Training script for Mock up Bagels Original 6PK 500110 Seasonal MLP

Product: Mock up Bagels Original 6PK (500110)
Tray factor: 12 | Lead time: 3 days | Shelf life: 16 days
Avg sales: ~4.02/day (from DB) | Classes: [0, 12, 24] (v2, full trays only)

Sibling of 500109 (Bagels Everything) — same 8 features. v2 (2026-07-31)
drops the half-tray class. Multipliers loaded from Postgres via
multiplier_loader.

Usage:
    python scripts/train_mlp_500110.py --samples 100000 --epochs 1000 --gpu 1

Output: Application_env/ai_orchestrator/models/500110.pt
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
from mlp_engine.data_generator_500110 import (
    generate_bagels_original_training_data,
    bagels_original_samples_to_tensors,
    get_bagels_original_class_distribution,
    ORDER_CLASSES,
    get_correct_decision,
    MONTHLY_MULTIPLIERS,
    BASE_SALES,
)

INPUT_SIZE = 8
NUM_CLASSES = 4


def train_bagels_original_model(
    samples=100000,
    epochs=1000,
    batch_size=256,
    lr=0.001,
    patience=150,
    gpu_id=1,
    save_path=None
):
    if save_path is None:
        save_path = PROJECT_ROOT / "Application_env" / "ai_orchestrator" / "models" / "500110.pt"

    save_path = Path(save_path)
    save_path.parent.mkdir(parents=True, exist_ok=True)

    if torch.cuda.is_available():
        device = torch.device(f'cuda:{gpu_id}')
        print(f"Using GPU {gpu_id}: {torch.cuda.get_device_name(gpu_id)}")
    else:
        device = torch.device('cpu')
        print("Using CPU (no GPU available)")

    print(f"\n{'='*60}")
    print(f"  MOCK UP BAGELS ORIGINAL 500110 — SEASONAL MLP TRAINING")
    print(f"{'='*60}")
    print(f"  Product:    Mock up Bagels Original 6PK")
    print(f"  SKU:        500110")
    print(f"  Classes:    {ORDER_CLASSES} (tray factor 12)")
    print(f"  Base sales: {BASE_SALES:.2f}/day")
    print(f"  Lead time:  3 days")
    print(f"  Shelf life: 16 days")
    print(f"  Samples:    {samples:,}")
    print(f"  Epochs:     {epochs}")
    print(f"  Batch:      {batch_size}")
    print(f"  LR:         {lr}")
    print(f"  Patience:   {patience}")
    print(f"  Device:     {device}")
    print(f"  Save to:    {save_path}")
    print(f"{'='*60}\n")

    print("Generating Bagels Original seasonal training data...")
    all_samples = generate_bagels_original_training_data(samples)

    print(f"\nClass distribution:")
    dist = get_bagels_original_class_distribution(all_samples)
    for k, v in dist.items():
        print(f"  ORDER {k:2d}: {v}")

    X, y = bagels_original_samples_to_tensors(all_samples)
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
        'model_type': 'bagels_original_seasonal_v3_4class_halftray',
        'product_id': '500110',
        'product_name': 'Mock up Bagels Original 6PK',
        'input_size': INPUT_SIZE,
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'tray_factor': 12,
        'features': ['inventory/50', 'dow/6', 'expected_sales/10',
                     'actual_sales/10', 'monthly_mult', 'is_holiday',
                     'pipeline_incoming/60', 'returns_rate/20'],
        'classes': ORDER_CLASSES,
        'seasonal_multipliers': MONTHLY_MULTIPLIERS,
        'base_sales': BASE_SALES,
    }, str(save_path))

    print(f"\n{'='*60}")
    print(f"  TRAINING COMPLETE — BAGELS ORIGINAL 500110")
    print(f"{'='*60}")
    print(f"  Time:       {elapsed:.1f}s ({elapsed/60:.1f} min)")
    print(f"  Best Val:   {best_val_acc:.3f} accuracy, {best_val_loss:.4f} loss")
    print(f"  Epochs:     {epoch+1}")
    print(f"  Saved to:   {save_path}")
    print(f"{'='*60}")

    # Quick inference test — scenarios tuned to 500110's multiplier landscape
    model.eval()
    with torch.no_grad():
        print("\nQuick inference test (Bagels Original scenarios):")
        test_cases = [
            {"inv": 0,  "exp": 4.7, "act": 5.0, "mult": 1.17, "hol": 0, "dow": 1, "pipe": 0,  "ret": 1.0,  "label": "Empty, Dec peak, no pipeline"},
            {"inv": 0,  "exp": 4.7, "act": 4.5, "mult": 1.17, "hol": 0, "dow": 1, "pipe": 12, "ret": 1.0,  "label": "Empty, Dec peak, 12 coming"},
            {"inv": 5,  "exp": 4.0, "act": 4.2, "mult": 1.00, "hol": 0, "dow": 0, "pipe": 12, "ret": 2.0,  "label": "Low stock, Feb avg"},
            {"inv": 12, "exp": 4.0, "act": 3.8, "mult": 1.00, "hol": 0, "dow": 2, "pipe": 12, "ret": 1.5,  "label": "Comfortable, Feb (Wed trough)"},
            {"inv": 20, "exp": 2.9, "act": 3.0, "mult": 0.71, "hol": 0, "dow": 3, "pipe": 12, "ret": 2.0,  "label": "Well-stocked, slow Apr"},
            {"inv": 10, "exp": 2.9, "act": 3.0, "mult": 0.71, "hol": 0, "dow": 4, "pipe": 0,  "ret": 1.0,  "label": "Apr slow, 10 stock"},
            {"inv": 3,  "exp": 4.7, "act": 5.0, "mult": 1.16, "hol": 0, "dow": 1, "pipe": 0,  "ret": 1.0,  "label": "Low stock, Jan peak"},
            {"inv": 8,  "exp": 3.8, "act": 4.0, "mult": 0.95, "hol": 0, "dow": 5, "pipe": 12, "ret": 3.0,  "label": "Oct moderate, 12 coming"},
            {"inv": 15, "exp": 4.7, "act": 4.5, "mult": 1.17, "hol": 0, "dow": 1, "pipe": 0,  "ret": 0.5,  "label": "Dec peak, no pipeline"},
            {"inv": 2,  "exp": 4.7, "act": 5.0, "mult": 1.17, "hol": 1, "dow": 6, "pipe": 12, "ret": 2.0,  "label": "Near empty, Dec holiday, 12 coming"},
            {"inv": 5,  "exp": 4.0, "act": 3.8, "mult": 1.00, "hol": 0, "dow": 6, "pipe": 0,  "ret": 0.5,  "label": "Nov moderate, 5 stock"},
            {"inv": 25, "exp": 4.4, "act": 4.5, "mult": 1.10, "hol": 0, "dow": 0, "pipe": 24, "ret": 1.0,  "label": "May, well-stocked + pipeline"},
        ]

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
            order = ORDER_CLASSES[pred_class]
            truth = get_correct_decision(tc["inv"], tc["exp"], tc["act"], tc["mult"],
                                         bool(tc["hol"]), tc["dow"], tc["pipe"], tc["ret"])
            flag = "" if truth == order else "   <-- MISMATCH vs generator"
            print(f"  inv={tc['inv']:2d}, exp={tc['exp']:.1f}, pipe={tc['pipe']:2d}, ret={tc['ret']:.1f}%, mult={tc['mult']:.2f} "
                  f"-> ORDER {order:2d} ({conf:.0%}) | generator says {truth:2d} | {tc['label']}{flag}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Train Mock up Bagels Original 500110 Seasonal MLP')
    parser.add_argument('--samples', type=int, default=100000)
    parser.add_argument('--epochs', type=int, default=1000)
    parser.add_argument('--batch', type=int, default=256)
    parser.add_argument('--lr', type=float, default=0.001)
    parser.add_argument('--patience', type=int, default=150)
    parser.add_argument('--gpu', type=int, default=1)
    parser.add_argument('--output', type=str, default=None)
    args = parser.parse_args()

    train_bagels_original_model(
        samples=args.samples,
        epochs=args.epochs,
        batch_size=args.batch,
        lr=args.lr,
        patience=args.patience,
        gpu_id=args.gpu,
        save_path=args.output,
    )
