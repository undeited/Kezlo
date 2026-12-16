#!/usr/bin/env python3
"""Evaluate the local symbolic worksheet solver on generated labeled data.

The symbolic solver is deterministic code, not a learned neural model. This
script creates an auditable local evaluation card from synthetic examples.
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
import math
try:
    import sympy as sp
except Exception:
    sp = None
from collections import Counter
from .math_solver import solve_math_question

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "worksheet" / "math_training.jsonl"
OUTPUT = ROOT / "data" / "worksheet" / "math_solver_card.json"


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9./+-]", "", str(value).casefold())


def evaluate(dataset: Path = DATA, output: Path = OUTPUT, limit: int = 0):
    total = solved = exact = 0
    categories = Counter()
    failures = []
    with Path(dataset).open("r", encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            question = str(row.get("question", ""))
            target = str(row.get("answer", ""))
            category = str(row.get("category", "unknown"))
            result = solve_math_question(question)
            total += 1
            if result.get("ok"):
                solved += 1
                predicted = str(result.get("answer", ""))
                expected = str(target)
                # Compare exact symbolic values, accepting rational/decimal equivalence.
                def values(value):
                    body = value.split("=", 1)[1] if "=" in value else value
                    parts = [part.strip() for part in body.split(",")]
                    if sp is None:
                        return sorted(norm(part) for part in parts)
                    try:
                        return sorted(float(sp.N(sp.sympify(part))) for part in parts)
                    except Exception:
                        return sorted(norm(part) for part in parts)
                pred_values, expected_values = values(predicted), values(expected)
                if len(pred_values) == len(expected_values) and all(
                    (math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-8) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a == b)
                    for a, b in zip(pred_values, expected_values)
                ):
                    exact += 1
                elif len(failures) < 30:
                    failures.append({"question": question, "expected": target, "predicted": result.get("answer"), "reason": result.get("method")})
            categories[category] += 1
            if limit and total >= limit:
                break
    card = {
        "name": "Kezlo Local Symbolic Worksheet Solver",
        "version": 1,
        "implementation": "deterministic SymPy-backed local solver; no model API",
        "generated_data_only": True,
        "dataset": str(Path(dataset).name),
        "examples": total,
        "solved": solved,
        "exact_match": exact,
        "solve_rate": round(solved / max(1, total), 4),
        "exact_rate": round(exact / max(1, total), 4),
        "categories": dict(categories),
        "sample_failures": failures,
        "notice": "Synthetic template evaluation is a regression check, not an estimate of real-world OCR/worksheet accuracy.",
    }
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(json.dumps(card, indent=2), encoding="utf-8")
    print(json.dumps(card, indent=2))
    return card


def main():
    parser = argparse.ArgumentParser(description="Evaluate the offline worksheet math solver")
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    evaluate(args.dataset, args.output, args.limit)

if __name__ == "__main__":
    main()
