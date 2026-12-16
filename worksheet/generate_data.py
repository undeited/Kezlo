#!/usr/bin/env python3
"""Generate completely local worksheet/router/math/OCR data from templates."""
from __future__ import annotations
import argparse
import json
import random
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "worksheet"


def build_router_rows(seed: int = 73, examples_per_type: int = 1500):
    rng = random.Random(seed)
    rows = []
    for kind in ["math", "multiple_choice", "short_answer", "instruction_or_other"]:
      for _ in range(examples_per_type):
        if kind == "math":
            choice = rng.randrange(8)
            if choice == 0:
                a, b, c = rng.randint(1, 12), rng.randint(-15, 15), rng.randint(-20, 40)
                value = f"Solve for x: {a}x + ({b}) = {c}"
            elif choice == 1:
                a, b = rng.randint(1, 80), rng.randint(1, 30)
                value = f"Evaluate {a} + {b} * 2"
            elif choice == 2:
                percent, amount = rng.choice([10, 12, 15, 20, 25, 30, 40, 50, 75]), rng.randint(10, 200)
                value = f"What is {percent}% of {amount}?"
            elif choice == 3:
                a, b, c = rng.randint(1, 8), rng.randint(1, 12), rng.randint(1, 15)
                value = f"Simplify {a}x + {b}x - {c}"
            elif choice == 4:
                a, b, c = rng.randint(1, 6), rng.randint(-8, 8), rng.randint(-8, 8)
                value = f"Factor {a}x^2 + {b}x + {c}"
            elif choice == 5:
                value = f"Find the area of a rectangle with length {rng.randint(2, 40)} and width {rng.randint(2, 30)}"
            elif choice == 6:
                values = [rng.randint(1, 100) for _ in range(4)]
                value = f"Find the mean of {', '.join(map(str, values))}"
            else:
                value = f"Solve {rng.randint(1, 8)}x - {rng.randint(1, 12)} = {rng.randint(1, 40)}"
        elif kind == "multiple_choice":
            stem = rng.choice(["Which statement is correct?", "What is the best answer?", "Choose the correct definition:", "Which option matches the question?"])
            value = f"{stem} A) option one B) option two C) option three D) option four"
        elif kind == "short_answer":
            value = rng.choice([
                "Explain why plants need sunlight for photosynthesis.",
                "What is the main purpose of the United States Constitution?",
                "Describe how water moves through the water cycle.",
                "Why do authors use evidence in an argumentative essay?",
                "Define an ecosystem and give one example.",
                "What causes day and night on Earth?",
                "Explain the difference between potential and kinetic energy.",
            ])
        else:
            value = rng.choice([
                "Read the passage and answer questions 1 through 4.",
                "Show all work and label each answer.",
                "Use the graph to answer the following questions.",
                "Write a complete sentence for each response.",
                "Match each vocabulary word with its definition.",
            ])
        rows.append({"text": value, "label": kind, "source": "locally-generated-template", "seed": seed})
    return rows


def build_math_rows(count: int = 5000, seed: int = 74):
    rng = random.Random(seed)
    rows = []
    for index in range(count):
        kind = index % 8
        if kind in (0, 1, 2):
            a = rng.choice([i for i in range(-12, 13) if i])
            x = rng.randint(-20, 20)
            b = rng.randint(-30, 30)
            c = a * x + b
            question = rng.choice([
                f"Solve for x: {a}x + ({b}) = {c}",
                f"Find x: {a}x + ({b}) = {c}",
                f"Problem: {a}x + ({b}) = {c}",
            ])
            answer = f"x = {x}"
            steps = [f"Subtract {b} from both sides: {a}x = {c-b}.", f"Divide both sides by {a}: x = {x}."]
            category = "linear_equation"
        elif kind == 3:
            left, right = rng.randint(-12, 12), rng.randint(-12, 12)
            a, b, c = 1, -(left + right), left * right
            question = f"Solve x^2 + ({b})x + ({c}) = 0"
            answer = f"x = {left}" if left == right else f"x = {left}, {right}"
            steps = [f"Factor the quadratic: (x - ({left}))(x - ({right})) = 0.", f"Set each factor equal to zero: x = {left} or x = {right}."]
            category = "quadratic_equation"
        elif kind == 4:
            rate, amount = rng.choice([10, 15, 20, 25, 40, 50, 75]), rng.randint(20, 400)
            value = Fraction(rate, 100) * amount
            question = f"What is {rate}% of {amount}?"
            answer = str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"
            steps = [f"Convert {rate}% to {rate/100:g}.", f"Multiply {amount} by {rate/100:g} to get {answer}."]
            category = "percentage"
        elif kind == 5:
            a, b = rng.randint(1, 50), rng.randint(1, 50)
            question = f"Evaluate {a} + {b} * 2"
            answer = str(a + b * 2)
            steps = [f"Multiply first: {b} × 2 = {b*2}.", f"Add: {a} + {b*2} = {a+b*2}."]
            category = "arithmetic"
        elif kind == 6:
            length, width = rng.randint(1, 50), rng.randint(1, 50)
            question = f"Find the area of a rectangle with length {length} and width {width}"
            answer = str(length * width)
            steps = ["Use A = length × width.", f"A = {length} × {width} = {length*width}."]
            category = "geometry"
        else:
            values = [rng.randint(1, 40) for _ in range(4)]
            mean = Fraction(sum(values), len(values))
            question = f"Find the mean of {', '.join(map(str, values))}"
            answer = str(mean.numerator) if mean.denominator == 1 else f"{mean.numerator}/{mean.denominator}"
            steps = [f"Add the values to get {sum(values)}.", f"Divide by 4: {sum(values)} / 4 = {answer}."]
            category = "statistics"
        rows.append({"id": index + 1, "question": question, "answer": answer, "steps": steps, "category": category, "source": "synthetic-local-template"})
    return rows


def build_ocr_rows(math_rows: list[dict], count: int = 8000, seed: int = 75):
    rng = random.Random(seed)
    starters = ["Solve", "Find", "Simplify", "Evaluate", "Factor", "Determine", "Calculate"]
    rows = []
    questions = [row["question"] for row in math_rows]
    for index in range(count):
        question = rng.choice(questions)
        if rng.random() < 0.35:
            question = f"Problem {rng.randint(1, 30)}. {question}"
        if rng.random() < 0.25:
            question = question.replace("x", "x ").replace(" = ", " = ")
        rows.append({"text": question, "target": question, "kind": "math-worksheet-line", "source": "synthetic-local-template"})
    # Add common printed directions/labels too.
    for _ in range(max(100, count // 8)):
        rows.append({"text": rng.choice(["Show all work.", "Round to the nearest tenth.", "Write your answer in simplest form.", "Graph the equation.", "Check your answer.", "Name: __________ Date: __________"]), "kind": "worksheet-direction", "source": "synthetic-local-template"})
    return rows


def _write_jsonl(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Generate offline worksheet and math OCR training datasets")
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--examples-per-type", type=int, default=1500)
    parser.add_argument("--math-count", type=int, default=5000)
    parser.add_argument("--ocr-count", type=int, default=8000)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    router_rows = build_router_rows(args.seed, max(1, args.examples_per_type))
    math_rows = build_math_rows(max(1, args.math_count), args.seed + 1)
    ocr_rows = build_ocr_rows(math_rows, max(1, args.ocr_count), args.seed + 2)
    _write_jsonl(OUT / "router_training.jsonl", router_rows)
    _write_jsonl(OUT / "math_training.jsonl", math_rows)
    _write_jsonl(OUT / "math_ocr_training.jsonl", ocr_rows)
    manifest = {
        "generated_locally": True, "external_apis": False, "seed": args.seed,
        "router_rows": len(router_rows), "math_rows": len(math_rows), "math_ocr_rows": len(ocr_rows),
        "categories": sorted({row["category"] for row in math_rows}),
        "notice": "Synthetic template examples support bootstrapping and regression checks; they are not human-graded worksheet images.",
    }
    (OUT / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))

if __name__ == "__main__":
    main()
