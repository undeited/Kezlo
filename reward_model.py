#!/usr/bin/env python3
"""Scalar reward head wrapped around the exact Kezlo KezloV2 Transformer."""
from __future__ import annotations

from pathlib import Path
import torch
import torch.nn as nn

from rl_common import DATA_DIR, build_base_model, load_base_checkpoint


class RewardModel(nn.Module):
    """Use KezloV2's pretrained trunk and replace its LM head with a scalar head."""

    def __init__(self, backbone, n_embd: int):
        super().__init__()
        self.backbone = backbone
        # The exact same architecture/weights are loaded before this replacement.
        self.backbone.lm_head = nn.Linear(n_embd, 1, bias=True)
        self.backbone.lm_head._is_reward_head = True
        nn.init.normal_(self.backbone.lm_head.weight, mean=0.0, std=0.02)
        nn.init.zeros_(self.backbone.lm_head.bias)

    @classmethod
    def from_base_checkpoint(cls, device="cpu"):
        base, tokenizer, config = build_base_model(device=device)
        model = cls(base, int(config["n_embd"]))
        return model.to(device), tokenizer, config

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor | None = None) -> torch.Tensor:
        if input_ids.ndim != 2:
            raise ValueError("input_ids must have shape [batch, sequence].")
        if attention_mask is None:
            attention_mask = torch.ones_like(input_ids, dtype=torch.long)
        if attention_mask.shape != input_ids.shape:
            raise ValueError("attention_mask must match input_ids shape.")
        hidden = self.backbone.forward_hidden(input_ids, attention_mask=attention_mask)
        token_scores = self.backbone.lm_head(hidden).squeeze(-1)
        positions = torch.arange(input_ids.size(1), device=input_ids.device).unsqueeze(0).expand_as(input_ids)
        last_non_padding = positions.masked_fill(~attention_mask.bool(), -1).max(dim=1).values
        if torch.any(last_non_padding < 0):
            raise ValueError("Every reward-model sequence must contain at least one non-padding token.")
        return token_scores.gather(1, last_non_padding.unsqueeze(1)).squeeze(1)


def load_reward_model(checkpoint_path: Path | str | None = None, device="cpu"):
    checkpoint_path = Path(checkpoint_path or DATA_DIR / "reward_model.pt")
    if not checkpoint_path.exists():
        raise FileNotFoundError(
            f"Reward checkpoint not found: {checkpoint_path}. Run `python train_reward.py` first."
        )
    try:
        payload = torch.load(checkpoint_path, map_location=device, weights_only=False)
    except TypeError:
        payload = torch.load(checkpoint_path, map_location=device)
    config = payload["config"]
    from train import KezloV2
    backbone = KezloV2(
        vocab_size=int(config["vocab_size"]),
        n_embd=int(config["n_embd"]),
        n_head=int(config["n_head"]),
        n_layer=int(config["n_layer"]),
        block_size=int(config["block_size"]),
        dropout=0.0,
    )
    model = RewardModel(backbone, int(config["n_embd"]))
    model.load_state_dict(payload["model_state"], strict=True)
    model.to(device)
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    model.eval()
    return model, payload


def pairwise_ranking_loss(chosen_rewards: torch.Tensor, rejected_rewards: torch.Tensor) -> torch.Tensor:
    """Exact Bradley-Terry pairwise ranking objective requested for Kezlo."""
    return -torch.nn.functional.logsigmoid(chosen_rewards - rejected_rewards).mean()
