"""
Levaintron LLM Training Script
Runs in background on RTX 5060 Ti
"""

import os
import sys
import json
import time
import argparse
from datetime import datetime
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from torch.cuda.amp import autocast, GradScaler

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))
from model import LevaintronLLM, ModelConfig, create_model


class TextDataset(Dataset):
    """Simple text dataset for training."""

    def __init__(self, data_path: str, tokenizer, max_length: int = 512):
        self.max_length = max_length
        self.tokenizer = tokenizer
        self.samples = []

        if os.path.exists(data_path):
            with open(data_path, 'r', encoding='utf-8') as f:
                text = f.read()
            # Simple chunking
            tokens = tokenizer.encode(text)
            for i in range(0, len(tokens) - max_length, max_length // 2):
                self.samples.append(tokens[i:i + max_length])
        else:
            print(f"Warning: {data_path} not found, using dummy data")
            # Generate dummy training data
            for _ in range(1000):
                self.samples.append(torch.randint(0, 32000, (max_length,)).tolist())

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        tokens = self.samples[idx]
        if len(tokens) < self.max_length:
            tokens = tokens + [0] * (self.max_length - len(tokens))
        return torch.tensor(tokens[:self.max_length], dtype=torch.long)


class SimpleTokenizer:
    """Character-level tokenizer for simplicity."""

    def __init__(self, vocab_size: int = 32000):
        self.vocab_size = vocab_size
        self.char_to_id = {}
        self.id_to_char = {}

        # Build basic vocab
        chars = list(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 \n\t.,!?;:'\"()-[]{}/<>@#$%^&*+=_\\|`~")
        for i, c in enumerate(chars):
            self.char_to_id[c] = i
            self.id_to_char[i] = c

        # Special tokens
        self.pad_id = len(chars)
        self.unk_id = len(chars) + 1
        self.bos_id = len(chars) + 2
        self.eos_id = len(chars) + 3

    def encode(self, text: str) -> list:
        return [self.char_to_id.get(c, self.unk_id) for c in text]

    def decode(self, ids: list) -> str:
        return ''.join([self.id_to_char.get(i, '?') for i in ids])


class Trainer:
    """Training loop with logging and checkpointing."""

    def __init__(
            self,
            model: LevaintronLLM,
            config: ModelConfig,
            train_loader: DataLoader,
            lr: float = 3e-4,
            weight_decay: float = 0.1,
            warmup_steps: int = 100,
            max_steps: int = 10000,
            checkpoint_dir: str = "checkpoints",
            log_file: str = "training.log",
            device: str = "cuda"
    ):
        self.model = model.to(device)
        self.config = config
        self.train_loader = train_loader
        self.device = device
        self.max_steps = max_steps
        self.warmup_steps = warmup_steps
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(exist_ok=True)
        self.log_file = log_file

        # Optimizer
        self.optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=lr,
            weight_decay=weight_decay,
            betas=(0.9, 0.95)
        )

        # Mixed precision
        self.scaler = GradScaler()

        # Tracking
        self.step = 0
        self.best_loss = float('inf')
        self.losses = []

    def log(self, message: str):
        """Log to file and stdout."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_msg = f"[{timestamp}] {message}"
        print(log_msg)
        with open(self.log_file, 'a') as f:
            f.write(log_msg + '\n')

    def get_lr(self) -> float:
        """Learning rate with warmup and cosine decay."""
        if self.step < self.warmup_steps:
            return 3e-4 * self.step / self.warmup_steps
        else:
            progress = (self.step - self.warmup_steps) / (self.max_steps - self.warmup_steps)
            return 3e-4 * 0.5 * (1 + torch.cos(torch.tensor(progress * 3.14159)))

    def train_step(self, batch: torch.Tensor) -> float:
        """Single training step."""
        self.model.train()
        batch = batch.to(self.device)

        # Update learning rate
        lr = self.get_lr()
        for param_group in self.optimizer.param_groups:
            param_group['lr'] = lr

        self.optimizer.zero_grad()

        with autocast():
            logits, loss = self.model(batch, labels=batch)

        self.scaler.scale(loss).backward()
        self.scaler.unscale_(self.optimizer)
        torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
        self.scaler.step(self.optimizer)
        self.scaler.update()

        return loss.item()

    def save_checkpoint(self, name: str = "latest"):
        """Save model checkpoint."""
        path = self.checkpoint_dir / f"levaintron_{name}.pt"
        torch.save({
            'step': self.step,
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'config': self.config,
            'best_loss': self.best_loss,
        }, path)
        self.log(f"Checkpoint saved: {path}")

    def load_checkpoint(self, path: str):
        """Load checkpoint."""
        checkpoint = torch.load(path, map_location=self.device)
        self.model.load_state_dict(checkpoint['model_state_dict'])
        self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        self.step = checkpoint['step']
        self.best_loss = checkpoint.get('best_loss', float('inf'))
        self.log(f"Loaded checkpoint from step {self.step}")

    def train(self):
        """Main training loop."""
        self.log("=" * 60)
        self.log("Levaintron LLM Training Started")
        self.log(f"Model Parameters: {self.model.count_parameters():,}")
        self.log(f"Device: {self.device}")
        self.log(f"Max Steps: {self.max_steps}")
        self.log("=" * 60)

        start_time = time.time()
        running_loss = 0.0

        data_iter = iter(self.train_loader)

        while self.step < self.max_steps:
            try:
                batch = next(data_iter)
            except StopIteration:
                data_iter = iter(self.train_loader)
                batch = next(data_iter)

            loss = self.train_step(batch)
            running_loss += loss
            self.losses.append(loss)
            self.step += 1

            # Log every 100 steps
            if self.step % 100 == 0:
                avg_loss = running_loss / 100
                elapsed = time.time() - start_time
                steps_per_sec = self.step / elapsed
                eta = (self.max_steps - self.step) / steps_per_sec / 3600

                self.log(
                    f"Step {self.step}/{self.max_steps} | "
                    f"Loss: {avg_loss:.4f} | "
                    f"LR: {self.get_lr():.2e} | "
                    f"Speed: {steps_per_sec:.1f} steps/s | "
                    f"ETA: {eta:.1f}h"
                )
                running_loss = 0.0

                if avg_loss < self.best_loss:
                    self.best_loss = avg_loss
                    self.save_checkpoint("best")

            # Save checkpoint every 1000 steps
            if self.step % 1000 == 0:
                self.save_checkpoint("latest")
                self.save_checkpoint(f"step_{self.step}")

        # Final save
        self.save_checkpoint("final")
        total_time = (time.time() - start_time) / 3600
        self.log(f"Training complete! Total time: {total_time:.2f} hours")

        # Save training stats
        stats = {
            'total_steps': self.step,
            'final_loss': self.losses[-1] if self.losses else None,
            'best_loss': self.best_loss,
            'training_hours': total_time,
            'parameters': self.model.count_parameters(),
        }
        with open(self.checkpoint_dir / 'training_stats.json', 'w') as f:
            json.dump(stats, f, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Train Levaintron LLM")
    parser.add_argument("--size", type=str, default="20M",
                        choices=["tiny", "20M", "50M", "100M"],
                        help="Model size")
    parser.add_argument("--data", type=str, default="data/training_corpus.txt",
                        help="Training data path")
    parser.add_argument("--steps", type=int, default=10000,
                        help="Training steps")
    parser.add_argument("--batch-size", type=int, default=8,
                        help="Batch size")
    parser.add_argument("--lr", type=float, default=3e-4,
                        help="Learning rate")
    parser.add_argument("--checkpoint", type=str, default=None,
                        help="Resume from checkpoint")
    parser.add_argument("--gpu", type=int, default=0,
                        help="GPU device ID")
    args = parser.parse_args()

    # Set device
    device = f"cuda:{args.gpu}" if torch.cuda.is_available() else "cpu"
    print(f"Using device: {device}")

    # Create model
    model, config = create_model(args.size)
    print(f"Created {args.size} model with {model.count_parameters():,} parameters")

    # Create tokenizer and dataset
    tokenizer = SimpleTokenizer()
    dataset = TextDataset(args.data, tokenizer, max_length=config.max_seq_len)
    train_loader = DataLoader(
        dataset,
        batch_size=args.batch_size,
        shuffle=True,
        num_workers=2,
        pin_memory=True
    )

    print(f"Dataset size: {len(dataset)} samples")

    # Create trainer with correct paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent.parent.parent
    model_dir = project_root / "Application_env" / "ai_orchestrator" / "models" / f"llm_{args.size}"
    model_dir.mkdir(parents=True, exist_ok=True)

    trainer = Trainer(
        model=model,
        config=config,
        train_loader=train_loader,
        lr=args.lr,
        max_steps=args.steps,
        checkpoint_dir=str(model_dir),
        log_file=str(model_dir / "training.log"),
        device=device
    )

    # Resume if checkpoint provided
    if args.checkpoint:
        trainer.load_checkpoint(args.checkpoint)

    # Train!
    trainer.train()


if __name__ == "__main__":
    main()
