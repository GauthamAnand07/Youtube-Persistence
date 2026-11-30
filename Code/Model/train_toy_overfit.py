#!/usr/bin/env python3
"""Toy overfit model: memorize name -> outcome with W&B loss logging.

Purpose: a DEMONSTRATION of overfitting, not the real model. The input is
only a name (one-hot), no video features at all. The model is a small MLP
with far more parameters than the 89 training examples, trained on all
89 train attempts until it memorizes them.

  python3 Code/Model/train_toy_overfit.py [--input attempt_id|creator_id]

Defaults: --input attempt_id, 1000 epochs max, hidden 64, lr 0.01.
Early stops when train loss < 0.001 and train accuracy == 100%.

Why attempt_id is the default: it is unique per attempt, so one input
maps to exactly one label and 100% memorization is possible. creator_id
is NOT unique per attempt (76 creators for 89 attempts): 13 creators
appear twice with different outcomes (earlier attempt = restarted,
later attempt = completed / still / quit), so the same input carries
both labels and no model can reach 100% on creator_id. The script
prints that conflict count, and the max accuracy possible with the
chosen input, before training.

W&B: loss + train accuracy are logged every 10 epochs with wandb.
If wandb is not installed or no API key / login is found, the script
falls back to offline mode (or to print-only logging if wandb is
missing entirely) and still trains — check the printed mode line.
To get a live dashboard, run `wandb login` once on pastoral first,
or set WANDB_API_KEY, then re-run with --wandb-mode online.

Reads only: Code/Model/Dataset Split/train/train_challenge_attempts.csv
(89 attempts, labels from COMPLETED_LABEL = 'completed_or_day_75').
Sealed creators are never read. Nothing is written except the optional
model file Code/Model/toy_overfit_model.pt and the local wandb/ run dir.
"""
import argparse
import csv
import os
import sys

import torch
import torch.nn as nn

BASE = "/home/ganand/Documents/Youtube-Persistence/Code"
COMPLETED_LABEL = "completed_or_day_75"


def load_attempts(base, input_col):
    path = os.path.join(base, "Model", "Dataset Split", "train",
                        "train_challenge_attempts.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(f"train attempts not found: {path}")
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    names, labels = [], []
    for r in rows:
        names.append(r[input_col])
        labels.append(1 if r["outcome_label"] == COMPLETED_LABEL else 0)
    return names, labels, path


def report_conflicts(names, labels):
    """Same input name with both labels -> cannot be memorized perfectly."""
    from collections import defaultdict
    by_name = defaultdict(set)
    for n, y in zip(names, labels):
        by_name[n].add(y)
    conflicted = {n: s for n, s in by_name.items() if len(s) > 1}
    # Max accuracy: for each name, predict its majority label.
    from collections import Counter
    correct = 0
    for n in by_name:
        c = Counter(y for nn_, y in zip(names, labels) if nn_ == n)
        correct += max(c.values())
    return conflicted, correct / len(labels) if labels else 0.0


def init_wandb(mode, config):
    """Return a wandb run or None. Never crashes training if W&B is absent."""
    try:
        import wandb
    except ImportError:
        print("wandb: not installed — logging to stdout only "
              "(pip install wandb on pastoral for W&B logging)")
        return None
    if mode == "auto":
        try:
            api_key = wandb.api.api_key
        except Exception:
            api_key = None
        mode = "online" if (api_key or os.environ.get("WANDB_API_KEY")) else "offline"
    try:
        run = wandb.init(project="75hard-toy-overfit",
                         name=f"overfit-{config['input']}",
                         config=config, mode=mode)
        print(f"wandb: mode={mode} run={run.name} "
              f"url={getattr(run, 'url', 'n/a (offline)')}")
        return run
    except Exception as e:
        print(f"wandb: init failed ({type(e).__name__}: {e}) — "
              "continuing with stdout logging only")
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", dest="input_col", default="attempt_id",
                    choices=["attempt_id", "creator_id"],
                    help="name feature: attempt_id (unique, memorizable) "
                         "or creator_id (has label conflicts)")
    ap.add_argument("--epochs", type=int, default=1000)
    ap.add_argument("--hidden", type=int, default=64)
    ap.add_argument("--lr", type=float, default=0.01)
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--wandb-mode", default="auto",
                    choices=["auto", "online", "offline", "disabled"])
    ap.add_argument("--out", default=None,
                    help="optional path to save the trained model "
                         "(default: <base>/Model/toy_overfit_model.pt)")
    args = ap.parse_args()

    torch.manual_seed(42)
    names, labels, path = load_attempts(args.base, args.input_col)
    print(f"train attempts file: {path}")
    print(f"input: {args.input_col} — {len(names)} attempts, "
          f"{len(set(names))} unique names, "
          f"labels 1={sum(labels)} / 0={len(labels) - sum(labels)}")

    conflicted, max_acc = report_conflicts(names, labels)
    print(f"names with both labels (unmemorizable conflicts): {len(conflicted)}")
    for n, s in sorted(conflicted.items()):
        print(f"  conflict: {n} -> labels {sorted(s)}")
    print(f"max train accuracy possible with {args.input_col}: {max_acc:.3f}")

    uniq = sorted(set(names))
    idx = {n: i for i, n in enumerate(uniq)}
    x = torch.zeros(len(names), len(uniq))
    for i, n in enumerate(names):
        x[i, idx[n]] = 1.0
    y = torch.tensor(labels, dtype=torch.float32).unsqueeze(1)

    model = nn.Sequential(nn.Linear(len(uniq), args.hidden), nn.ReLU(),
                          nn.Linear(args.hidden, args.hidden), nn.ReLU(),
                          nn.Linear(args.hidden, 1))
    n_params = sum(p.numel() for p in model.parameters())
    print(f"model: MLP {len(uniq)} -> {args.hidden} -> {args.hidden} -> 1, "
          f"{n_params} params vs {len(names)} examples (params >> examples: "
          "built to overfit)")
    opt = torch.optim.Adam(model.parameters(), lr=args.lr)
    loss_fn = nn.BCEWithLogitsLoss()

    config = {"input": args.input_col, "n_names": len(uniq),
              "n_examples": len(names), "hidden": args.hidden,
              "lr": args.lr, "epochs": args.epochs,
              "max_possible_acc": max_acc}
    run = None if args.wandb_mode == "disabled" else init_wandb(args.wandb_mode, config)

    for epoch in range(1, args.epochs + 1):
        model.train()
        opt.zero_grad()
        logits = model(x)
        loss = loss_fn(logits, y)
        loss.backward()
        opt.step()
        with torch.no_grad():
            pred = (torch.sigmoid(logits) > 0.5).float()
            acc = (pred == y).float().mean().item()
        if epoch == 1 or epoch % 10 == 0 or acc == 1.0:
            print(f"epoch {epoch:4d}: loss {loss.item():.4f}  train_acc {acc:.3f}")
        if run is not None:
            import wandb
            wandb.log({"loss": loss.item(), "train_acc": acc, "epoch": epoch})
        if loss.item() < 0.001 and acc == 1.0:
            print(f"early stop at epoch {epoch}: loss < 0.001 and acc == 1.0")
            break

    with torch.no_grad():
        logits = model(x)
        final_loss = loss_fn(logits, y).item()
        final_acc = ((torch.sigmoid(logits) > 0.5).float() == y).float().mean().item()
    print(f"FINAL: train loss {final_loss:.4f}, train accuracy {final_acc:.3f} "
          f"({int(round(final_acc * len(names)))}/{len(names)})")
    if args.input_col == "attempt_id":
        print("expected: loss -> ~0, accuracy -> 1.0 (unique names memorized)")
    else:
        print(f"expected: accuracy caps at {max_acc:.3f} — creator-name "
              "conflicts make 1.0 impossible, by design of this toy check")
    if run is not None:
        import wandb
        wandb.finish()
        print(f"wandb run finished — see the run above for the loss curve")
    out = args.out or os.path.join(args.base, "Model", "toy_overfit_model.pt")
    torch.save(model.state_dict(), out)
    print(f"saved model weights to {out}")
    print("NOTE: this is a toy overfit demo only — it proves the training "
          "loop + W&B logging work. It says nothing about real persistence: "
          "an unseen name has no one-hot slot, so this model cannot "
          "generalize to new creators.")


if __name__ == "__main__":
    main()
