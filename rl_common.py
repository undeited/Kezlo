#!/usr/bin/env python3
"""Shared, exact-model utilities for Kezlo's local PyTorch alignment pipeline."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import torch

from train import KezloTokenizer, KezloV2

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODEL_CARD_PATH = DATA_DIR / "model_card.json"
BASE_CHECKPOINT_PATH = DATA_DIR / "checkpoint.pth"
TOKENIZER_PATH = DATA_DIR / "tokenizer.json"
TOKENIZER_SNAPSHOT_PATH = DATA_DIR / "rl_tokenizer_vocab.json"


def get_device(requested: str = "auto") -> torch.device:
    if requested and requested != "auto":
        return torch.device(requested)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def load_model_config() -> dict[str, Any]:
    if not MODEL_CARD_PATH.exists():
        raise FileNotFoundError(f"Missing model card: {MODEL_CARD_PATH}")
    card = json.loads(MODEL_CARD_PATH.read_text(encoding="utf-8"))
    required = ("n_embd", "n_head", "n_layer", "block_size")
    if any(name not in card for name in required):
        raise ValueError(f"Model card must include {required}.")
    return {
        "n_embd": int(card["n_embd"]),
        "n_head": int(card["n_head"]),
        "n_layer": int(card["n_layer"]),
        "block_size": int(card["block_size"]),
        "dropout": 0.0,
        "architecture": card.get("architecture", "kezlo-v2-rope-swiglu"),
    }


def load_tokenizer(checkpoint: dict | None = None) -> KezloTokenizer:
    # Rebuild using the same code path as train.py. This current project uses
    # the sorted character fallback vocabulary (101 tokens); a matching BPE
    # tokenizer.json is honored automatically if one exists.
    pretrain_path = DATA_DIR / "pretrain.txt"
    fallback = [pretrain_path.read_text(encoding="utf-8", errors="ignore")] if pretrain_path.exists() else []
    tokenizer = KezloTokenizer(TOKENIZER_PATH, fallback_texts=fallback)
    if checkpoint and int(checkpoint.get("vocab_size", tokenizer.vocab_size)) != tokenizer.vocab_size:
        raise ValueError(
            "The tokenizer vocabulary no longer matches data/checkpoint.pth. "
            "Restore the tokenizer used to train the base checkpoint before alignment."
        )
    TOKENIZER_SNAPSHOT_PATH.write_text(
        json.dumps({"is_bpe": tokenizer.is_bpe, "stoi": tokenizer.stoi, "itos": {str(k): v for k, v in tokenizer.itos.items()}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return tokenizer


def load_base_checkpoint(path: Path = BASE_CHECKPOINT_PATH, map_location="cpu") -> tuple[dict, dict]:
    if not path.exists():
        raise FileNotFoundError(
            f"Base checkpoint not found at {path}. Train it first with `python train_all.py --profile max-local`."
        )
    try:
        checkpoint = torch.load(path, map_location=map_location, weights_only=False)
    except TypeError:
        checkpoint = torch.load(path, map_location=map_location)
    config = load_model_config()
    for field in ("n_embd", "n_head", "n_layer", "block_size"):
        checkpoint_value = checkpoint.get(field)
        if checkpoint_value is not None and int(checkpoint_value) != int(config[field]):
            raise ValueError(f"Base checkpoint {field} does not match data/model_card.json.")
    if checkpoint.get("architecture") not in {None, config.get("architecture")}:
        raise ValueError("Base checkpoint architecture does not match data/model_card.json.")
    tokenizer = load_tokenizer(checkpoint)
    if tokenizer.vocab_size != int(checkpoint["vocab_size"]):
        raise ValueError("Tokenizer and base checkpoint vocabulary sizes differ.")
    config["vocab_size"] = tokenizer.vocab_size
    return checkpoint, config


def build_base_model(checkpoint: dict | None = None, config: dict | None = None, device="cpu") -> tuple[KezloV2, KezloTokenizer, dict]:
    if checkpoint is None or config is None:
        checkpoint, config = load_base_checkpoint()
    tokenizer = load_tokenizer(checkpoint)
    model = KezloV2(
        vocab_size=tokenizer.vocab_size,
        n_embd=int(config["n_embd"]),
        n_head=int(config["n_head"]),
        n_layer=int(config["n_layer"]),
        block_size=int(config["block_size"]),
        dropout=float(config.get("dropout", 0.0)),
    )
    model.load_state_dict(checkpoint["model_state"], strict=True)
    return model.to(device), tokenizer, config


def safe_encode(text: str, tokenizer: KezloTokenizer) -> list[int]:
    """Encode with the exact base tokenizer, replacing out-of-vocabulary chars with spaces."""
    text = str(text or "")
    if tokenizer.is_bpe:
        return tokenizer.encode(text)
    normalized = "".join(ch if ch in tokenizer.stoi else " " for ch in text)
    ids = tokenizer.encode(normalized)
    return ids or [tokenizer.stoi.get(" ", 0)]


def make_chat_sequence(prompt: str, completion: str, tokenizer: KezloTokenizer, max_length: int) -> tuple[list[int], int]:
    prompt_ids = safe_encode(f"User: {prompt.strip()}\nKezlo: ", tokenizer)
    completion_ids = safe_encode(f"{completion.strip()}\n<END>\n", tokenizer)
    if max_length < 2:
        raise ValueError("max_length must be at least 2 tokens.")
    if len(completion_ids) >= max_length:
        completion_ids = completion_ids[: max_length - 1]
        prompt_ids = prompt_ids[-1:]
    else:
        allowed_prompt = max_length - len(completion_ids)
        prompt_ids = prompt_ids[-allowed_prompt:]
    prompt_len = max(1, len(prompt_ids))
    ids = prompt_ids + completion_ids
    return ids[:max_length], min(prompt_len, len(ids))
