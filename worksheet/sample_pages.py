#!/usr/bin/env python3
"""Create local printable worksheet-page test images and ground-truth answers.

These are synthetic evaluation fixtures, not externally sourced school papers.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "worksheet" / "sample_pages"


def _font(size: int, paths: list[str]):
    for path in paths:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_page(index: int, seed: int = 901, output_dir: Path = OUT) -> dict:
    rng = random.Random(seed + index)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf",
    ]
    regular = _font(31, font_paths)
    bold = _font(35, [p.replace("DejaVuSans.ttf", "DejaVuSans-Bold.ttf") for p in font_paths] + font_paths)
    small = _font(24, font_paths)

    templates = [
        [
            ("Solve for x: 2x + 3 = 11", "x = 4"),
            ("What is 25% of 80?", "20"),
            ("Solve x^2 - 5x + 6 = 0", "x = 2, 3"),
            ("Evaluate 7 + 4 * 2", "15"),
            ("Find the mean of 4, 8, 10, 14", "9"),
        ],
        [
            ("Solve for x: 3x - 5 = 16", "x = 7"),
            ("What is 15% of 200?", "30"),
            ("Factor x^2 - 7x + 12", "(x - 3)(x - 4)"),
            ("Evaluate 12 + 6 * 3", "30"),
            ("Find the area of a rectangle with length 9 and width 4", "36"),
        ],
        [
            ("Solve for x: 5x + 2 = 27", "x = 5"),
            ("What is 40% of 75?", "30"),
            ("Solve x^2 - 9 = 0", "x = -3, 3"),
            ("Find the area of a triangle with base 10 and height 6", "30"),
            ("Simplify 3x + 4x - 2", "7x - 2"),
        ],
    ]
    questions = templates[(index - 1) % len(templates)]
    image = Image.new("RGB", (1500, 1900), (250, 250, 247))
    draw = ImageDraw.Draw(image)
    ink = (20, 24, 29)
    draw.text((120, 85), "INTERMEDIATE ALGEBRA", fill=ink, font=bold)
    draw.text((120, 145), f"Practice Worksheet {index:02d}", fill=ink, font=regular)
    draw.text((120, 220), "Name: ______________________________     Date: __________", fill=ink, font=small)
    draw.text((120, 285), "Directions: Solve each problem. Show your work.", fill=ink, font=small)
    y = 400
    for number, (question, _answer) in enumerate(questions, 1):
        draw.text((130, y), f"{number}.  {question}", fill=ink, font=regular)
        y += 92
        draw.line((190, y + 24, 1350, y + 24), fill=(190, 190, 185), width=2)
        y += 205
    # Add mild capture variation: low brightness, noise-like speckles, and skew.
    if index % 4 == 0:
        image = ImageEnhance.Brightness(image).enhance(0.78)
    elif index % 4 == 1:
        image = ImageEnhance.Contrast(image).enhance(0.74)
    if index % 3 == 0:
        image = image.rotate(rng.uniform(-1.4, 1.4), resample=Image.Resampling.BICUBIC, fillcolor=(240, 240, 236), expand=False)
    if index % 5 == 0:
        image = image.filter(ImageFilter.GaussianBlur(0.35))
    image_path = output_dir / f"worksheet_{index:02d}.jpg"
    image.save(image_path, quality=90, optimize=True)
    return {
        "file": image_path.name,
        "index": index,
        "questions": [{"number": n, "question": q, "answer": a} for n, (q, a) in enumerate(questions, 1)],
        "synthetic": True,
        "seed": seed + index,
    }


def generate(count: int = 20, seed: int = 901, output_dir: Path = OUT):
    records = [make_page(index, seed=seed, output_dir=output_dir) for index in range(1, max(1, count) + 1)]
    manifest = {
        "generated_from_scratch": True,
        "external_apis": False,
        "sample_pages": len(records),
        "format": "synthetic printed algebra worksheet images with JSON ground truth",
        "records": records,
    }
    (Path(output_dir) / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Generated {len(records)} local worksheet test pages in {output_dir}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Generate local worksheet OCR and solving test pages.")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=901)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    generate(args.count, args.seed, args.output)


if __name__ == "__main__":
    main()
