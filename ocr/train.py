                      
"""Train KezloOCR from random weights on locally generated synthetic text images."""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path
import sys

import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from .model import KezloOCR, NUM_CLASSES, CHARSET, BLANK_INDEX
from .data import SyntheticTextLineDataset, collate_text_lines

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BASE_DIR / "data" / "ocr" / "ocr_model.pt"


def train(args):
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if args.threads:
        torch.set_num_threads(args.threads)
    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else ("mps" if hasattr(torch.backends, "mps") and torch.backends.mps.is_available() else "cpu")
    device = torch.device(device)

    dataset = SyntheticTextLineDataset(samples=max(args.steps * args.batch_size, args.batch_size), seed=args.seed)
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=True, collate_fn=collate_text_lines, num_workers=0)
    model = KezloOCR().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    criterion = nn.CTCLoss(blank=BLANK_INDEX, zero_infinity=True)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    completed_before = 0
    initialized_from_random_weights = True
    if args.resume and output.is_file():
        payload = torch.load(output, map_location=device, weights_only=False)
        model.load_state_dict(payload["model_state"], strict=True)
        previous_training = payload.get("training") or {}
        initialized_from_random_weights = bool(previous_training.get(
            "initialized_from_random_weights", previous_training.get("from_random_weights", False)
        ))
        if payload.get("optimizer_state"):
            try:
                optimizer.load_state_dict(payload["optimizer_state"])
            except (ValueError, KeyError):
                print("[OCR] Previous optimizer state was incompatible; continuing with fresh AdamW state.", flush=True)
        completed_before = int((payload.get("training") or {}).get("steps", 0))
        print(f"[OCR] Resuming from saved step {completed_before}.", flush=True)
    model.train()
    iterator = iter(loader)

    def save_checkpoint(completed_steps: int):
        payload = {
            "model_state": model.state_dict(),
            "optimizer_state": optimizer.state_dict(),
            "config": {"num_classes": NUM_CLASSES, "hidden_size": model.hidden_size, "charset": CHARSET},
            "training": {
                "from_random_weights": initialized_from_random_weights,
                "initialized_from_random_weights": initialized_from_random_weights,
                "resumed_from_checkpoint": bool(args.resume and completed_before),
                "steps": completed_steps,
                "additional_steps_this_run": args.steps,
                "samples_rendered_this_run": args.steps * args.batch_size,
                "dataset": "on-the-fly local synthetic text and math worksheet lines from bundled/local corpus",
                "device": str(device),
                "limitations": "Printable-ASCII line OCR prototype. Synthetic data is not a substitute for real handwriting, photographed worksheets, charts, or real-scene validation.",
            },
        }
        temporary = output.with_suffix(output.suffix + ".tmp")
        torch.save(payload, temporary)
        temporary.replace(output)

    for local_step in range(1, args.steps + 1):
        step = completed_before + local_step
        try:
            images, targets, input_lengths, target_lengths, _labels = next(iterator)
        except StopIteration:
            iterator = iter(loader)
            images, targets, input_lengths, target_lengths, _labels = next(iterator)
        images = images.to(device)
        targets = targets.to(device)
        input_lengths = input_lengths.to(device)
        target_lengths = target_lengths.to(device)
        logits = model(images)
        log_probs = logits.log_softmax(dim=-1).transpose(0, 1)
        loss = criterion(log_probs, targets, input_lengths, target_lengths)
        if not torch.isfinite(loss):
            raise RuntimeError(f"Non-finite OCR CTC loss at step {step}.")
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        optimizer.step()
        if local_step == 1 or local_step % args.log_every == 0 or local_step == args.steps:
            print(f"[OCR] step={step} (+{local_step}/{args.steps}) ctc_loss={loss.item():.4f} device={device}", flush=True)
        if local_step % args.save_every == 0 or local_step == args.steps:
            save_checkpoint(step)

    save_checkpoint(completed_before + args.steps)
    print(f"[OCR] Saved from-scratch OCR model to {output}")


def main():
    parser = argparse.ArgumentParser(description="Train Kezlo's offline CRNN/CTC text recognizer.")
    parser.add_argument("--steps", type=int, default=1200)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=8e-4)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--log-every", type=int, default=50)
    parser.add_argument("--save-every", type=int, default=100)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--resume", action="store_true", help="Continue from the existing OCR checkpoint when present")
    args = parser.parse_args()
    if args.steps < 1 or args.batch_size < 1 or args.save_every < 1:
        parser.error("steps, batch-size, and save-every must be positive")
    train(args)

if __name__ == "__main__":
    main()
