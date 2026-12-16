#!/usr/bin/env python3
"""Train Kezlo's pairwise Bradley-Terry RewardModel using pure PyTorch."""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path

import torch
from torch.utils.data import DataLoader, random_split

from preference_dataset import PreferenceDataset, collate_preference_batch
from reward_model import RewardModel, pairwise_ranking_loss
from rl_common import BASE_DIR, DATA_DIR, build_base_model, get_device, load_base_checkpoint, load_tokenizer


def score_accuracy(model, loader, device):
    model.eval()
    correct = total = 0
    total_loss = 0.0
    with torch.no_grad():
        for batch in loader:
            chosen = batch["chosen_input_ids"].to(device)
            chosen_mask = batch["chosen_attention_mask"].to(device)
            rejected = batch["rejected_input_ids"].to(device)
            rejected_mask = batch["rejected_attention_mask"].to(device)
            chosen_scores = model(chosen, chosen_mask)
            rejected_scores = model(rejected, rejected_mask)
            total_loss += pairwise_ranking_loss(chosen_scores, rejected_scores).item()
            correct += int((chosen_scores > rejected_scores).sum().item())
            total += int(chosen_scores.numel())
    return (correct / max(total, 1), total_loss / max(len(loader), 1))


def train(args):
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    if args.threads:
        torch.set_num_threads(args.threads)
    device = get_device(args.device)
    base_ckpt, config = load_base_checkpoint()
    tokenizer = load_tokenizer(base_ckpt)
    dataset = PreferenceDataset(args.dataset, tokenizer, config["block_size"])
    if len(dataset) < 2:
        raise ValueError("At least two preference pairs are required for train/validation split.")
    val_count = max(1, int(round(len(dataset) * args.validation_fraction)))
    train_count = len(dataset) - val_count
    if train_count < 1:
        raise ValueError("Dataset is too small for the selected validation fraction.")
    train_set, val_set = random_split(dataset, [train_count, val_count], generator=torch.Generator().manual_seed(args.seed))
    collate = lambda rows: collate_preference_batch(rows, pad_token_id=0)
    train_loader = DataLoader(train_set, batch_size=args.batch_size, shuffle=True, collate_fn=collate)
    val_loader = DataLoader(val_set, batch_size=args.batch_size, shuffle=False, collate_fn=collate)

    base, _, _ = build_base_model(base_ckpt, config, device)
    model = RewardModel(base, config["n_embd"]).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=args.weight_decay)
    step = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for batch in train_loader:
            if args.max_steps and step >= args.max_steps:
                break
            chosen_scores = model(batch["chosen_input_ids"].to(device), batch["chosen_attention_mask"].to(device))
            rejected_scores = model(batch["rejected_input_ids"].to(device), batch["rejected_attention_mask"].to(device))
            loss = pairwise_ranking_loss(chosen_scores, rejected_scores)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), args.max_grad_norm)
            optimizer.step()
            step += 1
            running += float(loss.detach().cpu())
            if step % args.log_every == 0:
                print(f"[Reward] epoch={epoch} step={step} loss={loss.item():.4f}", flush=True)
        val_accuracy, val_loss = score_accuracy(model, val_loader, device)
        print(f"[Reward] epoch={epoch} train_loss={running / max(1, step):.4f} val_loss={val_loss:.4f} val_accuracy={val_accuracy:.3f}", flush=True)
        if args.max_steps and step >= args.max_steps:
            break

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model_state": model.state_dict(),
        "config": {key: config[key] for key in ("vocab_size", "n_embd", "n_head", "n_layer", "block_size")},
        "stoi": tokenizer.stoi,
        "itos": {str(k): v for k, v in tokenizer.itos.items()},
        "training": {"objective": "-logsigmoid(chosen_reward-rejected_reward).mean()", "steps": step, "epochs": args.epochs, "device": str(device), "dataset": str(Path(args.dataset).name), "validation_accuracy": val_accuracy},
    }
    torch.save(payload, output)
    print(f"[Reward] Saved trained scalar RewardModel to {output} ({sum(p.numel() for p in model.parameters()):,} parameters).")
    return model


def main():
    parser = argparse.ArgumentParser(description="Train Kezlo's local RewardModel")
    parser.add_argument("--dataset", default=str(DATA_DIR / "preferences.jsonl"))
    parser.add_argument("--output", default=str(DATA_DIR / "reward_model.pt"))
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--max-grad-norm", type=float, default=1.0)
    parser.add_argument("--validation-fraction", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--log-every", type=int, default=10)
    parser.add_argument("--max-steps", type=int, default=0, help="Optional training-step cap (0 = all epochs)")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1:
        parser.error("epochs and batch-size must be positive")
    train(args)

if __name__ == "__main__":
    main()
