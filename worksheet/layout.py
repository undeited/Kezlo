#!/usr/bin/env python3
"""Dependency-light worksheet layout analysis using image projections.

This is deterministic image processing, not a hosted vision model. It groups
ink into likely horizontal lines and larger problem regions for zoom OCR.
"""
from __future__ import annotations

from typing import Iterable
import numpy as np
from PIL import Image, ImageOps


def _runs(mask: Iterable[bool], min_gap: int = 7, min_size: int = 6):
    spans = []
    start = None
    last_on = None
    for index, active in enumerate(mask):
        if active:
            if start is None:
                start = index
            last_on = index
        elif start is not None and index - last_on > min_gap:
            if last_on - start + 1 >= min_size:
                spans.append((start, last_on + 1))
            start = None
            last_on = None
    if start is not None and last_on - start + 1 >= min_size:
        spans.append((start, last_on + 1))
    return spans


def detect_text_regions(image: Image.Image, max_regions: int = 24) -> list[dict]:
    """Return likely text/problem regions as normalized pixel bounding boxes."""
    gray = ImageOps.grayscale(image)
    if gray.width > 1800:
        scale = 1800 / gray.width
        gray = gray.resize((1800, max(1, round(gray.height * scale))), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.uint8)
    if arr.size == 0:
        return []
    threshold = int(min(220, max(75, np.percentile(arr, 35))))
    ink = arr < threshold
    row_strength = ink.sum(axis=1)
    active_rows = row_strength > max(1, int(gray.width * 0.0025))
    row_spans = _runs(active_rows.tolist(), min_gap=max(5, gray.height // 180), min_size=5)

    # Group nearby lines together into worksheet question blocks.
    blocks = []
    if row_spans:
        start, end = row_spans[0]
        typical_gap = max(14, int(gray.height * 0.018))
        for top, bottom in row_spans[1:]:
            if top - end <= typical_gap:
                end = bottom
            else:
                blocks.append((start, end))
                start, end = top, bottom
        blocks.append((start, end))
    else:
        return [{"left": 0, "top": 0, "right": image.width, "bottom": image.height, "kind": "full-page"}]

    # If the page uses two columns, use column projections inside each block.
    regions = []
    scale_x = image.width / gray.width
    scale_y = image.height / gray.height
    for top, bottom in blocks:
        crop_ink = ink[top:bottom, :]
        col_strength = crop_ink.sum(axis=0)
        active_cols = col_strength > max(1, int((bottom - top) * 0.002))
        col_spans = _runs(active_cols.tolist(), min_gap=max(8, gray.width // 90), min_size=max(16, gray.width // 30))
        if len(col_spans) >= 2:
            # Treat far-separated clusters as columns; merge nearby clusters.
            for left, right in col_spans:
                regions.append((left, top, right, bottom))
        else:
            regions.append((0, top, gray.width, bottom))

    # Prefer readable, larger regions; deduplicate close/overlapping detections.
    cleaned = []
    for left, top, right, bottom in regions:
        box = [
            max(0, int(left * scale_x)), max(0, int(top * scale_y)),
            min(image.width, int(right * scale_x)), min(image.height, int(bottom * scale_y)),
        ]
        if box[2] - box[0] < 24 or box[3] - box[1] < 12:
            continue
        if any(abs(box[1] - prior["top"]) < 5 and abs(box[0] - prior["left"]) < 5 for prior in cleaned):
            continue
        cleaned.append({"left": box[0], "top": box[1], "right": box[2], "bottom": box[3], "kind": "text-region"})
    cleaned.sort(key=lambda item: (item["top"], item["left"]))
    return cleaned[:max_regions] or [{"left": 0, "top": 0, "right": image.width, "bottom": image.height, "kind": "full-page"}]


def crop_regions(image: Image.Image, regions: list[dict], padding: float = 0.025) -> list[tuple[str, Image.Image, dict]]:
    output = []
    for index, region in enumerate(regions, 1):
        width, height = image.size
        px, py = int(width * padding), int(height * padding)
        box = (
            max(0, region["left"] - px), max(0, region["top"] - py),
            min(width, region["right"] + px), min(height, region["bottom"] + py),
        )
        crop = image.crop(box)
        # Enlarge small writing rather than shrinking it to match page preview.
        if crop.width < 900:
            scale = min(2.5, 900 / max(1, crop.width))
            crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.Resampling.LANCZOS)
        output.append((f"Detected region {index}", crop, region))
    return output
