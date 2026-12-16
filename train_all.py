#!/usr/bin/env python3
"""Generate local training data and train Kezlo without hosted models or APIs."""
from pathlib import Path
import argparse
import subprocess
import sys

BASE_DIR = Path(__file__).resolve().parent

PROFILES = {
    "laptop": {
        "n_embd": 64,
        "n_head": 4,
        "n_layer": 2,
        "block_size": 384,
        "batch_size": 2,
        "pretrain_steps": 500,
        "sft_steps": 200,
    },
    "balanced": {
        "n_embd": 128,
        "n_head": 4,
        "n_layer": 4,
        "block_size": 256,
        "batch_size": 1,
        "pretrain_steps": 80,
        "sft_steps": 120,
    },
    "max-local": {
        # A larger local-only architecture selected to remain usable on a
        # mainstream CPU-only laptop. Actual training time depends on hardware.
        "n_embd": 256,
        "n_head": 8,
        "n_layer": 8,
        "block_size": 256,
        "batch_size": 1,
        "pretrain_steps": 120,
        "sft_steps": 180,
    },
}


def run(args):
    command = [sys.executable, str(BASE_DIR / "generate.py"), "--math-count", str(args.math_count)]
    subprocess.run(command, cwd=BASE_DIR, check=True)

    profile = PROFILES[args.profile]
    pretrain_steps = args.pretrain_steps if args.pretrain_steps is not None else profile["pretrain_steps"]
    sft_steps = args.sft_steps if args.sft_steps is not None else profile["sft_steps"]
    train_command = [
        sys.executable, str(BASE_DIR / "train.py"),
        "--stage", "auto",
        "--fresh",
        "--n-embd", str(profile["n_embd"]),
        "--n-head", str(profile["n_head"]),
        "--n-layer", str(profile["n_layer"]),
        "--block-size", str(profile["block_size"]),
        "--batch-size", str(profile["batch_size"]),
        "--pretrain-steps", str(pretrain_steps),
        "--sft-steps", str(sft_steps),
        "--num-threads", str(args.num_threads),
        "--log-every", str(args.log_every),
        "--export-every", str(max(1, pretrain_steps, sft_steps)),
    ]
    subprocess.run(train_command, cwd=BASE_DIR, check=True)

    brain = BASE_DIR / "data" / "brain.json"
    if not brain.exists():
        raise SystemExit("Training finished without writing data/brain.json.")
    print(f"\n[Kezlo] Training complete. Local model saved to: {brain}")
    print("[Kezlo] No external AI provider or hosted training API was used.")


def main():
    parser = argparse.ArgumentParser(description="Train Kezlo locally from scratch")
    parser.add_argument("--profile", choices=PROFILES, default="max-local")
    parser.add_argument("--math-count", type=int, default=300)
    parser.add_argument("--pretrain-steps", type=int)
    parser.add_argument("--sft-steps", type=int)
    parser.add_argument("--num-threads", type=int, default=2)
    parser.add_argument("--log-every", type=int, default=10)
    args = parser.parse_args()
    if args.math_count < 0 or args.num_threads < 1:
        parser.error("math-count must be >= 0 and num-threads must be >= 1")
    run(args)


if __name__ == "__main__":
    main()
