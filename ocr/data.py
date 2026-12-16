#!/usr/bin/env python3
"""On-the-fly synthetic OCR training data; all samples are generated locally."""
from __future__ import annotations
import json
import random
import re
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
import torch
from torch.utils.data import Dataset

from .model import CHAR_TO_INDEX, IMAGE_HEIGHT, WIDTH_STRIDE

BASE_DIR = Path(__file__).resolve().parents[1]


def allowed_text(value: str) -> str:
    value = str(value or "").replace("\t", " ").replace("\r", " ").replace("\n", " ")
    value = "".join(char if char in CHAR_TO_INDEX else " " for char in value)
    return re.sub(r"\s+", " ", value).strip()


def load_local_text_corpus(project_root: Path = BASE_DIR) -> list[str]:
    texts: list[str] = []
    candidates = [project_root / "data" / "pretrain.txt"]
    candidates.extend((project_root / "knowledge").rglob("*.md"))
    candidates.extend((project_root / "custom_texts").rglob("*.txt"))
    candidates.extend((project_root / "custom_texts").rglob("*.md"))
    for path in candidates:
        if not path.is_file() or path.stat().st_size > 5_000_000:
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in raw.splitlines():
            cleaned = allowed_text(line)
            if 3 <= len(cleaned) <= 120:
                texts.append(cleaned)
    # Add worksheet-specific math lines so the same character recognizer sees
    # algebra notation, fractions, arithmetic signs, and numbered directions.
    math_ocr = project_root / "data" / "worksheet" / "math_ocr_training.jsonl"
    if math_ocr.exists():
        with math_ocr.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                cleaned = allowed_text(row.get("target", row.get("text", "")))
                if 3 <= len(cleaned) <= 120:
                    texts.append(cleaned)

    dataset = project_root / "data" / "dataset.jsonl"
    if dataset.exists():
        with dataset.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for message in row.get("messages", []):
                    cleaned = allowed_text(message.get("content", ""))
                    if 3 <= len(cleaned) <= 120:
                        texts.extend(part.strip() for part in re.split(r"(?<=[.!?;:])\s+", cleaned) if 3 <= len(part.strip()) <= 120)
    unique = list(dict.fromkeys(texts))
    return unique or [
        "Kezlo reads text from pictures using a local OCR model.",
        "This is a synthetic printed text training example.",
        "The quick brown fox jumps over the lazy dog.",
    ]


def find_fonts() -> list[str]:
    roots = [
        Path("/usr/share/fonts/truetype"), Path("/usr/share/fonts/opentype"),
        Path("/Library/Fonts"), Path("/System/Library/Fonts"),
        Path("C:/Windows/Fonts"),
    ]
    fonts = []
    for root in roots:
        if root.exists():
            for path in root.rglob("*"):
                if path.is_file() and path.suffix.lower() in {".ttf", ".otf", ".ttc"}:
                    fonts.append(str(path))
                if len(fonts) >= 40:
                    break
        if len(fonts) >= 40:
            break
    return fonts


class SyntheticTextLineDataset(Dataset):
    """Renders corpus snippets into varied clean/noisy printed line images."""
    def __init__(self, samples: int = 20_000, project_root: Path = BASE_DIR, seed: int = 7):
        self.samples = int(samples)
        self.texts = load_local_text_corpus(project_root)
        self.font_paths = find_fonts()
        self.rng = random.Random(seed)

    def __len__(self):
        return self.samples

    def _sample_text(self) -> str:
        text = allowed_text(random.choice(self.texts))
        if len(text) > 42:
            start = random.randint(0, max(0, len(text) - 42))
            text = text[start:start + 42].strip()
        # Combine short entries sometimes to increase spacing variety.
        if len(text) < 28 and random.random() < 0.35:
            extra = allowed_text(random.choice(self.texts))[:24]
            text = (text + " " + extra).strip()[:42]
        return text or "Kezlo local OCR sample"

    def _font(self, size: int):
        if self.font_paths:
            for _ in range(4):
                try:
                    return ImageFont.truetype(random.choice(self.font_paths), size=size)
                except OSError:
                    continue
        return ImageFont.load_default()

    def __getitem__(self, index: int):
        text = self._sample_text()
        font_size = random.randint(17, 29)
        font = self._font(font_size)
        probe = Image.new("L", (2, 2), 255)
        draw_probe = ImageDraw.Draw(probe)
        bounds = draw_probe.textbbox((0, 0), text, font=font)
        width = max(48, min(512, bounds[2] - bounds[0] + random.randint(18, 38)))
        height = IMAGE_HEIGHT
        background = random.choice([245, 250, 255, 238, 232])
        image = Image.new("L", (width, height), color=background)
        draw = ImageDraw.Draw(image)
        ink = random.choice([0, 8, 20, 35, 55])
        y = max(0, (height - (bounds[3] - bounds[1])) // 2 - bounds[1] + random.randint(-2, 2))
        draw.text((random.randint(7, 16), y), text, fill=ink, font=font)
        if random.random() < 0.20:
            image = image.rotate(random.uniform(-1.8, 1.8), resample=Image.Resampling.BICUBIC, fillcolor=background)
        if random.random() < 0.20:
            image = image.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.15, 0.65)))
        if random.random() < 0.25:
            image = ImageEnhance.Contrast(image).enhance(random.uniform(0.7, 1.5))
        # The recognizer's input has dark ink as positive signal, bright paper as zero.
        import numpy as np
        pixels = 1.0 - (np.asarray(image, dtype="float32") / 255.0)
        width_padded = ((pixels.shape[1] + WIDTH_STRIDE - 1) // WIDTH_STRIDE) * WIDTH_STRIDE
        if width_padded != pixels.shape[1]:
            pixels = np.pad(pixels, ((0, 0), (0, width_padded - pixels.shape[1])), constant_values=0.0)
        image_tensor = torch.from_numpy(pixels.copy()).unsqueeze(0)
        target = torch.tensor([CHAR_TO_INDEX[char] for char in text], dtype=torch.long)
        return image_tensor, target, width_padded, text


def collate_text_lines(batch):
    images, targets, widths, texts = zip(*batch)
    max_width = max(int(image.size(-1)) for image in images)
    padded = torch.zeros((len(images), 1, IMAGE_HEIGHT, max_width), dtype=torch.float32)
    for index, image in enumerate(images):
        padded[index, :, :, :image.size(-1)] = image
    input_lengths = torch.tensor([int(width // WIDTH_STRIDE) for width in widths], dtype=torch.long)
    target_lengths = torch.tensor([int(target.numel()) for target in targets], dtype=torch.long)
    flat_targets = torch.cat(targets, dim=0)
    return padded, flat_targets, input_lengths, target_lengths, list(texts)
