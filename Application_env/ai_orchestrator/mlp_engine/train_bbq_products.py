#!/usr/bin/env python3
"""
Train MLP models for BBQ-adjacent products (9 inputs with weather).

Products: 500104 (HD), 500105 (HB), 500106 (Mock up HB), 500108 (Sausage)

Usage:
    python -m Application_env.ai_orchestrator.mlp_engine.train_bbq_products
    python -m Application_env.ai_orchestrator.mlp_engine.train_bbq_products --samples 100000
    python -m Application_env.ai_orchestrator.mlp_engine.train_bbq_products --product 500104
"""
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset
import time
import argparse
from datetime import datetime
from pathlib import Path

from .mlp_model import BreadMLP

MODELS_DIR = Path(__file__).parent.parent / "models"

PRODUCTS = {
    '500104': {
        'name': 'Mock up HD Original 12PK',
        'generator_module': '.data_generator_500104',
        'generate_fn': 'generate_hd_original_training_data',
        'tensors_fn': 'hd_original_samples_to_tensors',
        'dist_fn': 'get_hd_original_class_distribution',
        'order_classes': [0, 8, 16, 24, 32],
        'num_classes': 5,
    },
    '500105': {
        'name': 'Mock up HB Original 12PK',
        'generator_module': '.data_generator_500105',
        'generate_fn': 'generate_hb_original_training_data',
        'tensors_fn': 'hb_original_samples_to_tensors',
        'dist_fn': 'get_hb_original_class_distribution',
        'order_classes': [0, 7, 14, 21],
        'num_classes': 4,
    },
    '500106': {
        'name': 'Mock up Classic HB 8PK',
        'generator_module': '.data_generator_500106',
        'generate_fn': 'generate_mock_up_hb_training_data',
        'tensors_fn': 'mock_up_hb_samples_to_tensors',
        'dist_fn': 'get_mock_up_hb_class_distribution',
        'order_classes': [0, 6, 12, 18],
        'num_classes': 4,
    },
    '500108': {
        'name': 'Mock up Classic Sausage Bun 6PK',
        'generator_module': '.data_generator_500108',
        'generate_fn': 'generate_sausage_bun_training_data',
        'tensors_fn': 'sausage_bun_samples_to_tensors',
        'dist_fn': 'get_sausage_bun_class_distribution',
        'order_classes': [0, 9, 18],
        'num_classes': 3,
    },
    '500114': {
        'name': 'Mock up Signature HB White 8PK',
        'generator_module': '.data_generator_500114',
        'generate_fn': 'generate_hb_white_training_data',
        'tensors_fn': 'hb_white_samples_to_tensors',
        'dist_fn': 'get_hb_white_class_distribution',
        'order_classes': [0, 6, 12],
        'num_classes': 3,
    },
    '500115': {
        'name': 'Mock up Sig Hamburger Gold 8PK',
        'generator_module': '.data_generator_500115',
        'generate_fn': 'generate_hb_gold_training_data',
        'tensors_fn': 'hb_gold_samples_to_tensors',
        'dist_fn': 'get_hb_gold_class_distribution',
        'order_classes': [0, 6, 12, 18],
        'num_classes': 4,
    },
}

INPUT_SIZE = 9


def train_product(
    product_id: str,
    num_samples: int = 30000,
    epochs: int = 500,
    batch_size: int = 64,
    learning_rate: float = 0.001,
    val_split: float = 0.2,
    target_accuracy: float = 0.96,
    early_stop_patience: int = 100,
):
    config = PRODUCTS[product_id]
    print("\n" + "=" * 70)
    print(f"  TRAINING: {config['name']} ({product_id})")
    print(f"  Classes: {config['order_classes']} | Input size: {INPUT_SIZE}")
    print("=" * 70)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")
    if device.type == "cuda":
        print(f"GPU: {torch.cuda.get_device_name(0)}")

    import importlib
    mod = importlib.import_module(config['generator_module'], package='Application_env.ai_orchestrator.mlp_engine')
    generate_fn = getattr(mod, config['generate_fn'])
    tensors_fn = getattr(mod, config['tensors_fn'])
    dist_fn = getattr(mod, config['dist_fn'])

    print(f"\nGenerating {num_samples} training samples...")
    samples = generate_fn(num_samples)
    print(f"Class distribution: {dist_fn(samples)}")

    X, y = tensors_fn(samples)

    split_idx = int(len(X) * (1 - val_split))
    X_train, X_val = X[:split_idx], X[split_idx:]
    y_train, y_val = y[:split_idx], y[split_idx:]

    X_train_t = torch.from_numpy(X_train).to(device)
    y_train_t = torch.from_numpy(y_train).to(device)
    X_val_t = torch.from_numpy(X_val).to(device)
    y_val_t = torch.from_numpy(y_val).to(device)

    train_dataset = TensorDataset(X_train_t, y_train_t)
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)

    model = BreadMLP(input_size=INPUT_SIZE, num_classes=config['num_classes']).to(device)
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

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    save_path = MODELS_DIR / f"{product_id}.pt"
    torch.save({
        "model_state_dict": model.state_dict(),
        "input_size": INPUT_SIZE,
        "num_classes": config['num_classes'],
        "order_classes": config['order_classes'],
        "product_id": product_id,
        "product_name": config['name'],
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

    model.eval()
    with torch.no_grad():
        val_outputs = model(X_val_t)
        _, val_preds = val_outputs.max(1)

    print("\nPer-class accuracy:")
    for cls_idx, cls_name in enumerate(config['order_classes']):
        mask = y_val_t == cls_idx
        if mask.sum() > 0:
            acc = (val_preds[mask] == y_val_t[mask]).float().mean().item()
            print(f"  ORDER {cls_name:2d}: {acc:.4f} ({acc*100:.1f}%) — {mask.sum().item()} samples")

    return model, best_val_acc


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=30000)
    parser.add_argument("--product", type=str, default=None)
    parser.add_argument("--epochs", type=int, default=500)
    parser.add_argument("--target", type=float, default=0.96)
    args = parser.parse_args()

    products_to_train = [args.product] if args.product else list(PRODUCTS.keys())

    results = {}
    for pid in products_to_train:
        if pid not in PRODUCTS:
            print(f"Unknown product: {pid}")
            continue
        model, acc = train_product(
            pid,
            num_samples=args.samples,
            epochs=args.epochs,
            target_accuracy=args.target,
        )
        results[pid] = acc

    print("\n" + "=" * 70)
    print("  TRAINING SUMMARY")
    print("=" * 70)
    for pid, acc in results.items():
        name = PRODUCTS[pid]['name']
        grade = "A+" if acc >= 0.96 else "A" if acc >= 0.93 else "B" if acc >= 0.90 else "C"
        print(f"  {pid} {name:<40s} {acc*100:.1f}% [{grade}]")
