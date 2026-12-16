#!/usr/bin/env python3
"""Small from-scratch multinomial Naive Bayes worksheet question router."""
from __future__ import annotations
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "data" / "worksheet" / "router_model.json"


def tokens(text: str) -> list[str]:
    value = str(text or "").casefold()
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?|[+*/=^%-]", value)
    bigrams = [f"{a}_{b}" for a, b in zip(words, words[1:])]
    return words + bigrams


class WorksheetRouter:
    def __init__(self, model_path: Path = MODEL_PATH):
        self.model_path = Path(model_path)
        self.payload = None
        if self.model_path.is_file():
            try:
                self.payload = json.loads(self.model_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.payload = None

    def classify(self, text: str) -> dict:
        if not self.payload:
            return {"label": "unknown", "confidence": 0.0, "available": False}
        labels = self.payload.get("labels", [])
        vocab = self.payload.get("vocabulary", [])
        vocab_set = set(vocab)
        counts = self.payload.get("token_counts", {})
        totals = self.payload.get("totals", {})
        priors = self.payload.get("priors", {})
        terms = [term for term in tokens(text) if term in vocab_set]
        scored = {}
        alpha = float(self.payload.get("alpha", 0.8))
        for label in labels:
            total = max(1, int(totals.get(label, 0)))
            score = math.log(max(1e-12, float(priors.get(label, 1e-9))))
            row = counts.get(label, {})
            denom = total + alpha * max(1, len(vocab))
            for term in terms:
                score += math.log((int(row.get(term, 0)) + alpha) / denom)
            scored[label] = score
        if not scored:
            return {"label": "unknown", "confidence": 0.0, "available": True}
        peak = max(scored.values())
        exp = {label: math.exp(score - peak) for label, score in scored.items()}
        total_exp = sum(exp.values()) or 1.0
        ranked = sorted(((label, value / total_exp) for label, value in exp.items()), key=lambda item: item[1], reverse=True)
        return {"label": ranked[0][0], "confidence": round(ranked[0][1], 4), "available": True, "alternatives": ranked[:3]}


_ROUTER = None

def classify_question(text: str) -> dict:
    global _ROUTER
    if _ROUTER is None:
        _ROUTER = WorksheetRouter()
    return _ROUTER.classify(text)
