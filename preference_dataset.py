#!/usr/bin/env python3
"""JSONL preference dataset and padding-aware DataLoader helpers."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

import torch
from torch.utils.data import Dataset

from rl_common import make_chat_sequence


class PreferenceDataset(Dataset):
    """Read JSONL rows shaped as {prompt, chosen, rejected}."""
    def __init__(self, jsonl_path: str | Path, tokenizer, max_length: int):
        self.path = Path(jsonl_path)
        self.tokenizer = tokenizer
        self.max_length = int(max_length)
        if self.max_length < 2:
            raise ValueError("max_length must be at least 2.")
        self.rows: list[dict[str, str]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON on {self.path}:{line_no}: {exc}") from exc
                if not all(isinstance(row.get(key), str) and row[key].strip() for key in ("prompt", "chosen", "rejected")):
                    raise ValueError(f"Each preference row must contain non-empty prompt/chosen/rejected strings ({self.path}:{line_no}).")
                self.rows.append({key: row[key] for key in ("prompt", "chosen", "rejected")})
        if not self.rows:
            raise ValueError(f"No preference pairs were found in {self.path}.")

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index: int) -> dict[str, Any]:
        row = self.rows[index]
        chosen_ids, chosen_prompt_len = make_chat_sequence(row["prompt"], row["chosen"], self.tokenizer, self.max_length)
        rejected_ids, rejected_prompt_len = make_chat_sequence(row["prompt"], row["rejected"], self.tokenizer, self.max_length)
        return {
            "chosen_input_ids": torch.tensor(chosen_ids, dtype=torch.long),
            "rejected_input_ids": torch.tensor(rejected_ids, dtype=torch.long),
            "chosen_prompt_length": chosen_prompt_len,
            "rejected_prompt_length": rejected_prompt_len,
        }


def collate_preference_batch(rows: list[dict[str, Any]], pad_token_id: int = 0) -> dict[str, torch.Tensor]:
    if not rows:
        raise ValueError("Cannot collate an empty preference batch.")
    def pad(key):
        sequences = [row[key] for row in rows]
        max_len = max(sequence.numel() for sequence in sequences)
        ids = torch.full((len(sequences), max_len), int(pad_token_id), dtype=torch.long)
        mask = torch.zeros((len(sequences), max_len), dtype=torch.long)
        for index, sequence in enumerate(sequences):
            ids[index, :sequence.numel()] = sequence
            mask[index, :sequence.numel()] = 1
        return ids, mask
    chosen_ids, chosen_mask = pad("chosen_input_ids")
    rejected_ids, rejected_mask = pad("rejected_input_ids")
    return {
        "chosen_input_ids": chosen_ids,
        "chosen_attention_mask": chosen_mask,
        "rejected_input_ids": rejected_ids,
        "rejected_attention_mask": rejected_mask,
    }
