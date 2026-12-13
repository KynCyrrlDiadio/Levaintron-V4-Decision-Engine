#!/usr/bin/env python3
"""Grid probe: compare a trained checkpoint's argmax against the generator's
get_correct_decision on fresh samples. Distinguishes "model wrong" (mismatches)
from "policy wrong" (0 mismatches but a bad simulation). Read-only.

    python scripts/grid_probe.py --sku 500109 [--samples 20000] [--seed 7]
"""
import argparse, importlib, sys
from pathlib import Path
import numpy as np, torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "Application_env" / "ai_orchestrator"))
from mlp_engine.mlp_model import BreadMLP  # noqa: E402

GEN = {  # sku -> (module, generate_fn, tensors_fn)
    '500109': ('data_generator_500109', 'generate_bagels_everything_training_data', 'bagels_everything_samples_to_tensors'),
    '500110': ('data_generator_500110', 'generate_bagels_original_training_data', 'bagels_original_samples_to_tensors'),
}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--sku', required=True); ap.add_argument('--samples', type=int, default=20000)
    ap.add_argument('--seed', type=int, default=7); ap.add_argument('--model', default=None); a = ap.parse_args()
    import random; random.seed(a.seed); np.random.seed(a.seed)
    modname, genfn, tfn = GEN[a.sku]
    g = importlib.import_module(f"Application_env.ai_orchestrator.mlp_engine.{modname}")
    samples = getattr(g, genfn)(a.samples); X, y = getattr(g, tfn)(samples)
    ck = torch.load(a.model or ROOT / "Application_env/ai_orchestrator/models" / f"{a.sku}.pt", map_location='cpu', weights_only=False)
    sd = ck['model_state_dict']; n_cls = sd['output.weight'].shape[0]; n_in = sd[next(k for k in sd if k.endswith('weight'))].shape[1]
    m = BreadMLP(input_size=n_in, num_classes=n_cls); m.load_state_dict(sd); m.eval()
    classes = ck.get('classes', g.ORDER_CLASSES)
    assert list(classes) == list(g.ORDER_CLASSES), f"checkpoint classes {classes} != generator {g.ORDER_CLASSES}"
    with torch.no_grad():
        pred = m(torch.tensor(X)).argmax(1).numpy()
    mism = pred != y
    print(f"{a.sku}: checkpoint type={ck.get('model_type')} head={n_cls} classes={classes} val_acc={ck.get('best_val_acc')}")
    print(f"probe {a.samples} fresh samples (seed {a.seed}): mismatches {mism.sum()} = {mism.mean()*100:.2f}%")
    cm = np.zeros((n_cls, n_cls), int)
    for t, p in zip(y, pred): cm[t, p] += 1
    print("confusion (rows = generator truth, cols = model):"); print("       " + " ".join(f"{c:>6}" for c in classes))
    for i, c in enumerate(classes): print(f"  {c:>4} " + " ".join(f"{v:>6}" for v in cm[i]))
    # where do mismatches live? bucket by coverage days
    if mism.any():
        s = np.array(samples, dtype=object)[mism]
        import collections
        b = collections.Counter()
        for smp in s:
            d = (smp.current_inventory + smp.pipeline_incoming) / max(0.5, smp.expected_daily_sales)
            b[f"days_eff {int(d)}-{int(d)+1}"] += 1
        print("mismatch buckets:", dict(sorted(b.items())[:12]))
    return 0 if mism.mean() < 0.01 else 1

if __name__ == '__main__':
    sys.exit(main())
