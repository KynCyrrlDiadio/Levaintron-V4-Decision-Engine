#!/usr/bin/env python3
"""
Levaintron LLM Inference
"""

import torch
import torch.nn.functional as F
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model import LevaintronLLM, ModelConfig


class SimpleTokenizer:
    """Character-level tokenizer - MUST match train.py exactly!"""

    def __init__(self, vocab_size: int = 32000):
        self.vocab_size = vocab_size
        self.char_to_id = {}
        self.id_to_char = {}

        # Build basic vocab - SAME as train.py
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


class LevaintronInference:
    """Inference engine for trained Levaintron LLM"""
    
    def __init__(self, model_path: str, device: str = None):
        if device is None:
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        self.device = torch.device(device)
        
        print(f"Loading model from {model_path}...")
        checkpoint = torch.load(model_path, map_location=self.device, weights_only=False)
        
        # Load config
        config_data = checkpoint.get('config', {})
        
        if isinstance(config_data, ModelConfig):
            self.config = config_data
        else:
            self.config = ModelConfig(
                vocab_size=getattr(config_data, 'vocab_size', 32000),
                d_model=getattr(config_data, 'd_model', 512),
                n_heads=getattr(config_data, 'n_heads', 8),
                n_layers=getattr(config_data, 'n_layers', 8),
                d_ff=getattr(config_data, 'd_ff', 2048),
                max_seq_len=getattr(config_data, 'max_seq_len', 512),
                dropout=0.0
            )
        
        # Initialize model
        self.model = LevaintronLLM(self.config)
        self.model.load_state_dict(checkpoint['model_state_dict'])
        self.model.to(self.device)
        self.model.eval()
        
        # Use the SAME tokenizer as training!
        self.tokenizer = SimpleTokenizer(self.config.vocab_size)
        
        params = sum(p.numel() for p in self.model.parameters())
        print(f"Model loaded: {params:,} parameters on {self.device}")
        print(f"Best training loss: {checkpoint.get('best_loss', 'N/A')}")
    
    @torch.no_grad()
    def generate(self, prompt: str, max_new_tokens: int = 200,
                 temperature: float = 0.7, top_k: int = 50) -> str:
        
        tokens = self.tokenizer.encode(prompt)
        tokens = torch.tensor([tokens], dtype=torch.long, device=self.device)
        
        for _ in range(max_new_tokens):
            if tokens.size(1) > self.config.max_seq_len:
                tokens = tokens[:, -self.config.max_seq_len:]
            
            output = self.model(tokens)
            
            # Handle tuple output (logits, loss)
            if isinstance(output, tuple):
                logits = output[0]
            else:
                logits = output
            
            logits = logits[:, -1, :] / max(temperature, 1e-8)
            
            if top_k > 0:
                v, _ = torch.topk(logits, min(top_k, logits.size(-1)))
                logits[logits < v[:, [-1]]] = float('-inf')
            
            probs = F.softmax(logits, dim=-1)
            next_token = torch.multinomial(probs, num_samples=1)
            tokens = torch.cat([tokens, next_token], dim=1)
            
            # Check for stop
            current = self.tokenizer.decode(tokens[0].tolist())
            if '</answer>' in current or '\n\n\n' in current:
                break
        
        return self.tokenizer.decode(tokens[0].tolist())
    
    def ask(self, question: str, **kwargs) -> str:
        prompt = f"<question>{question}</question>\n<think>"
        return self.generate(prompt, **kwargs)


def interactive_mode(model):
    print("\n" + "=" * 60)
    print("Levaintron LLM - Interactive Mode")
    print("=" * 60)
    print("Ask questions about bread inventory decisions.")
    print("Type 'quit' to exit.\n")
    
    while True:
        try:
            user_input = input("\nYou: ").strip()
            if not user_input:
                continue
            if user_input.lower() == 'quit':
                break
            
            print("\nLevaintron: ", end="", flush=True)
            response = model.ask(user_input, temperature=0.7, max_new_tokens=300)
            
            # Extract answer
            if "<answer>" in response and "</answer>" in response:
                start = response.find("<answer>") + 8
                end = response.find("</answer>")
                print(response[start:end].strip())
            elif "<think>" in response:
                # Show from <think> onwards
                idx = response.find("<think>")
                print(response[idx:])
            else:
                print(response)
                    
        except KeyboardInterrupt:
            print("\nGoodbye!")
            break


def main():
    parser = argparse.ArgumentParser(description="Levaintron LLM Inference")
    parser.add_argument("--model", "-m", type=str, required=True)
    parser.add_argument("--device", "-d", type=str, default=None)
    parser.add_argument("--prompt", "-p", type=str, default=None)
    parser.add_argument("--raw", action="store_true", help="Show raw output")
    
    args = parser.parse_args()
    model = LevaintronInference(args.model, device=args.device)
    
    if args.prompt:
        response = model.generate(args.prompt)
        print(response)
    else:
        interactive_mode(model)


if __name__ == "__main__":
    main()
