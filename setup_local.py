                      
"""One-command local Kezlo setup, data preparation, model checks, and launch.

This script is local-only: it binds the web server to 127.0.0.1 and does not
call any hosted AI, OCR, math, or training API. It installs lightweight API
requirements plus local-only PyTorch, Tokenizers, and managed Chromium.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(args: list[str], env: dict | None = None):
    print("\n[KEZLO SETUP]", " ".join(args), flush=True)
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def install_local_training_dependencies(python: str):
    torch_command = [python, "-m", "pip", "install"]
    torch_index = os.environ.get("KEZLO_TORCH_INDEX_URL", "").strip()
    if not torch_index and sys.platform.startswith(("win32", "linux")):
        torch_index = "https://download.pytorch.org/whl/cpu"
    if torch_index:
        torch_command.extend(["--index-url", torch_index])
    torch_command.append("torch>=2.2")
    _run(torch_command)
    _run([python, "-m", "pip", "install", "tokenizers>=0.15"])


def bootstrap(args):
    if not args.no_venv and os.environ.get("KEZLO_SETUP_IN_VENV") != "1":
        interpreter = venv_python()
        if not interpreter.exists():
            print(f"[KEZLO SETUP] Creating local virtual environment: {VENV}", flush=True)
            venv.EnvBuilder(with_pip=True, clear=False, symlinks=(os.name != "nt")).create(VENV)
        child_env = os.environ.copy()
        child_env["KEZLO_SETUP_IN_VENV"] = "1"
        forwarded = [str(interpreter), str(Path(__file__).resolve())] + [a for a in sys.argv[1:] if a != "--no-venv"]
        os.execve(str(interpreter), forwarded, child_env)

    python = sys.executable
    if not args.skip_install:
        _run([python, "-m", "pip", "install", "--upgrade", "pip"])
        _run([python, "-m", "pip", "install", "-r", "requirements.txt"])
        install_local_training_dependencies(python)

    try:
        from kezlo_browser_runtime import ensure_managed_chromium
        browser = ensure_managed_chromium()
        print(f"[KEZLO SETUP] Managed Chromium is ready: {browser['executable']}", flush=True)
    except Exception as exc:
        print(f"[KEZLO SETUP] Chromium setup will retry when browser cloning is used: {exc}", flush=True)

    _run([python, "-m", "worksheet.generate_data", "--examples-per-type", str(args.router_examples), "--math-count", str(args.math_examples), "--ocr-count", str(args.ocr_examples)])
    _run([python, "-m", "worksheet.train_router"])
    _run([python, "-m", "worksheet.train_math", "--limit", str(args.math_eval_limit)])
    sample_dir = ROOT / "data" / "worksheet" / "sample_pages"
    sample_manifest = sample_dir / "manifest.json"
    sample_ready = False
    if sample_manifest.is_file():
        try:
            sample_ready = int(json.loads(sample_manifest.read_text(encoding="utf-8")).get("sample_pages", 0)) >= args.sample_pages
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            sample_ready = False
    if not sample_ready:
        _run([python, "-m", "worksheet.sample_pages", "--count", str(args.sample_pages)])
    else:
        print(f"[KEZLO SETUP] Reusing {args.sample_pages} generated worksheet test pages.", flush=True)

    ocr_checkpoint = ROOT / "data" / "ocr" / "ocr_model.pt"
    current_ocr_steps = 0
    if args.fresh_ocr and ocr_checkpoint.exists():
        ocr_checkpoint.unlink()
        print("[KEZLO SETUP] Removed previous OCR checkpoint; next training run starts from random weights.", flush=True)
    if ocr_checkpoint.is_file():
        try:
            import torch
            payload = torch.load(ocr_checkpoint, map_location="cpu", weights_only=False)
            current_ocr_steps = int((payload.get("training") or {}).get("steps", 0))
        except Exception as exc:
            print(f"[KEZLO SETUP] Could not read OCR training metadata: {exc}", flush=True)
            current_ocr_steps = 0

    force_ocr_training = bool(args.retrain_ocr or args.resume_ocr or args.fresh_ocr)
    steps_needed = args.ocr_steps if force_ocr_training else max(0, args.ocr_target_steps - current_ocr_steps)
    if not ocr_checkpoint.is_file() and steps_needed == 0:
        steps_needed = args.ocr_target_steps
    if steps_needed > 0 and not args.full_training:
        ocr_command = [python, "-m", "ocr.train", "--steps", str(steps_needed), "--batch-size", str(args.ocr_batch_size), "--device", "auto"]
        if current_ocr_steps > 0 and not args.fresh_ocr:
            ocr_command.append("--resume")
        _run(ocr_command)
    elif steps_needed == 0:
        print(f"[KEZLO SETUP] OCR checkpoint already has {current_ocr_steps} steps; target is {args.ocr_target_steps}.", flush=True)

    if args.full_training:
        _run([python, "train_all.py", "--profile", args.transformer_profile])
        _run([python, "train_reward.py", "--epochs", str(args.reward_epochs)])
        _run([python, "grpo.py", "--epochs", str(args.grpo_epochs)])
        full_ocr_steps = steps_needed if steps_needed > 0 else (args.ocr_steps if force_ocr_training else 0)
        if full_ocr_steps > 0:
            full_ocr = [python, "-m", "ocr.train", "--steps", str(full_ocr_steps), "--batch-size", str(args.ocr_batch_size), "--device", "auto"]
            if current_ocr_steps > 0 and not args.fresh_ocr:
                full_ocr.append("--resume")
            _run(full_ocr)

    required = [
        ROOT / "data" / "ocr" / "ocr_model.pt",
        ROOT / "data" / "worksheet" / "router_model.json",
        ROOT / "data" / "worksheet" / "math_solver_card.json",
    ]
    if args.full_training:
        required.extend([
            ROOT / "data" / "brain.json",
            ROOT / "data" / "checkpoint.pth",
            ROOT / "data" / "reward_model.pt",
            ROOT / "data" / "aligned_model.pt",
        ])
    missing = [str(path.relative_to(ROOT)) for path in required if not path.exists()]
    if missing:
        raise SystemExit("Setup is incomplete; missing required artifacts: " + ", ".join(missing))
    if not args.full_training:
        optional_transformer = [ROOT / "data" / "brain.json", ROOT / "data" / "checkpoint.pth", ROOT / "data" / "reward_model.pt", ROOT / "data" / "aligned_model.pt"]
        absent_optional = [str(path.relative_to(ROOT)) for path in optional_transformer if not path.exists()]
        if absent_optional:
            print("[KEZLO SETUP] Optional transformer/RL artifacts not built: " + ", ".join(absent_optional), flush=True)
            print("[KEZLO SETUP] Retrieval, worksheet routing, local math solving, and OCR can still run.", flush=True)

    print("\n[KEZLO SETUP] Required local models and generated worksheet data are ready.", flush=True)
    print("[KEZLO SETUP] No hosted AI/OCR/math APIs were used.", flush=True)
    if args.setup_only:
        return

    local_env = os.environ.copy()
    local_env["KEZLO_ENABLE_LOCAL_RUNNER"] = "1"
    local_env["KEZLO_ENABLE_BROWSER_CLONE"] = "1"
    local_env["KEZLO_ENABLE_BACKGROUND_TRAINING"] = "1"
    local_env["KEZLO_OCR_USE_TESSERACT"] = "0" if args.from_scratch_ocr_only else local_env.get("KEZLO_OCR_USE_TESSERACT", "1")
    print(f"\n[KEZLO] Starting local-only server at http://127.0.0.1:{args.port}", flush=True)
    _run([python, "server.py", "--host", "127.0.0.1", "--port", str(args.port)], env=local_env)


def main():
    parser = argparse.ArgumentParser(description="Set up and launch Kezlo locally without hosted AI APIs")
    parser.add_argument("--no-venv", action="store_true", help="Use the currently active Python environment")
    parser.add_argument("--skip-install", action="store_true", help="Do not install Python dependencies")
    parser.add_argument("--setup-only", action="store_true", help="Prepare data/models but do not start the web server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--router-examples", type=int, default=3000, help="Synthetic examples per router class")
    parser.add_argument("--math-examples", type=int, default=15000)
    parser.add_argument("--math-eval-limit", type=int, default=1500, help="Number of synthetic math rows to check during each setup run; 0 evaluates all")
    parser.add_argument("--ocr-examples", type=int, default=30000)
    parser.add_argument("--sample-pages", type=int, default=20, help="Generate local worksheet test images")
    parser.add_argument("--retrain-ocr", action="store_true", help="Train for an additional --ocr-steps on top of the bundled OCR model")
    parser.add_argument("--resume-ocr", action="store_true", help="Alias for continuing OCR training for --ocr-steps")
    parser.add_argument("--fresh-ocr", action="store_true", help="Delete the previous OCR checkpoint and start from random weights")
    parser.add_argument("--from-scratch-ocr-only", action="store_true", help="Force the Kezlo-created neural OCR only (default)")
    parser.add_argument("--ocr-target-steps", type=int, default=1400, help="Minimum total OCR training steps ensured by setup")
    parser.add_argument("--ocr-steps", type=int, default=1400, help="Additional OCR training steps for --retrain-ocr/--resume-ocr")
    parser.add_argument("--ocr-batch-size", type=int, default=4)
    parser.add_argument("--full-training", action="store_true", help="Also retrain Transformer, RewardModel, GRPO, and OCR")
    parser.add_argument("--transformer-profile", choices=["laptop", "balanced", "max-local"], default="laptop")
    parser.add_argument("--reward-epochs", type=int, default=3)
    parser.add_argument("--grpo-epochs", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.router_examples < 1 or args.math_examples < 1 or args.ocr_examples < 1 or args.sample_pages < 1 or args.ocr_target_steps < 1 or args.ocr_steps < 1 or args.math_eval_limit < 0:
        parser.error("Port and generated dataset sizes must be positive and within range.")
    bootstrap(args)

if __name__ == "__main__":
    main()
