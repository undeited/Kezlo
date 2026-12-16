from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILES = {
    "laptop": {"n_embd": 128, "n_head": 4, "n_layer": 4, "block_size": 128, "batch_size": 4, "num_threads": 2},
    "balanced": {"n_embd": 192, "n_head": 6, "n_layer": 6, "block_size": 192, "batch_size": 4, "num_threads": 3},
    "max-local": {"n_embd": 256, "n_head": 8, "n_layer": 8, "block_size": 256, "batch_size": 2, "num_threads": 4},
}


def run(command: list[str]) -> None:
    print("$ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Kezlo's complete local training pipeline")
    parser.add_argument("--profile", choices=("laptop", "balanced", "max-local"), default="laptop")
    parser.add_argument("--reward-epochs", type=int, default=3)
    parser.add_argument("--grpo-epochs", type=int, default=1)
    parser.add_argument("--ocr-steps", type=int, default=200)
    args = parser.parse_args()
    if min(args.reward_epochs, args.grpo_epochs, args.ocr_steps) < 1:
        parser.error("Training epochs and steps must be positive.")

    profile = PROFILES[args.profile]
    run([
        sys.executable, "train.py",
        "--n-embd", str(profile["n_embd"]),
        "--n-head", str(profile["n_head"]),
        "--n-layer", str(profile["n_layer"]),
        "--block-size", str(profile["block_size"]),
        "--batch-size", str(profile["batch_size"]),
        "--num-threads", str(profile["num_threads"]),
    ])
    run([sys.executable, "train_reward.py", "--epochs", str(args.reward_epochs)])
    run([sys.executable, "grpo.py", "--epochs", str(args.grpo_epochs)])
    run([sys.executable, "-m", "ocr.train", "--steps", str(args.ocr_steps), "--batch-size", "4", "--device", "auto", "--resume"])


if __name__ == "__main__":
    main()
