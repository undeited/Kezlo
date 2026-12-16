                      
"""Train the local multinomial Naive Bayes worksheet router from generated JSONL."""
from __future__ import annotations
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from .router import tokens

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "worksheet" / "router_training.jsonl"
OUTPUT = ROOT / "data" / "worksheet" / "router_model.json"


def train(dataset: Path = DATA, output: Path = OUTPUT, alpha: float = 0.8):
    label_counts = Counter()
    token_counts = defaultdict(Counter)
    vocabulary = set()
    rows = 0
    with Path(dataset).open("r", encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            label = str(item.get("label", "")).strip()
            text = str(item.get("text", "")).strip()
            if not label or not text:
                continue
            label_counts[label] += 1
            words = tokens(text)
            token_counts[label].update(words)
            vocabulary.update(words)
            rows += 1
    if not rows or not vocabulary:
        raise ValueError("The worksheet training dataset is empty.")
    payload = {
        "format": "kezlo-worksheet-naive-bayes-v1",
        "labels": sorted(label_counts),
        "vocabulary": sorted(vocabulary),
        "label_counts": dict(label_counts),
        "totals": {label: sum(counts.values()) for label, counts in token_counts.items()},
        "token_counts": {label: dict(counts) for label, counts in token_counts.items()},
        "priors": {label: count / rows for label, count in label_counts.items()},
        "alpha": float(alpha),
        "training": {"rows": rows, "from_scratch": True, "external_apis": False},
    }
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Trained local worksheet router on {rows} examples; vocabulary={len(vocabulary)}")
    print(f"Saved: {output}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--alpha", type=float, default=0.8)
    args = parser.parse_args()
    train(args.dataset, args.output, args.alpha)

if __name__ == "__main__":
    main()
