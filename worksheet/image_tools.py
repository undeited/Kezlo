#!/usr/bin/env python3
"""Offline page enhancement, deskewing, layout tiling, and preview generation.

Uses Pillow and NumPy only. OpenCV is optional and is not required for the
core image preparation pipeline.
"""
from __future__ import annotations

import base64
import io
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

MAX_PIXELS = 18_000_000
MAX_DIMENSION = 2600


def _otsu_threshold(gray: Image.Image) -> int:
    hist = gray.histogram()[:256]
    total = sum(hist)
    if not total:
        return 150
    weighted_total = sum(i * count for i, count in enumerate(hist))
    background_weight = 0
    background_sum = 0
    best_variance = -1.0
    threshold = 150
    for value, count in enumerate(hist):
        background_weight += count
        if not background_weight:
            continue
        foreground_weight = total - background_weight
        if not foreground_weight:
            break
        background_sum += value * count
        mean_background = background_sum / background_weight
        mean_foreground = (weighted_total - background_sum) / foreground_weight
        between = background_weight * foreground_weight * (mean_background - mean_foreground) ** 2
        if between > best_variance:
            best_variance = between
            threshold = value
    return int(threshold)


def _projection_score(image: Image.Image) -> float:
    small = image.copy()
    if small.width > 900:
        h = max(1, round(small.height * 900 / small.width))
        small = small.resize((900, h), Image.Resampling.BILINEAR)
    arr = np.asarray(ImageOps.grayscale(small), dtype=np.uint8)
    # Cap the threshold below medium-gray paper backgrounds; otherwise a
    # dim photo's entire page is misclassified as ink and deskew chooses a
    # bogus large rotation from the page borders.
    ink = arr < min(175, max(70, _otsu_threshold(small) + 8))
    projection = ink.sum(axis=1).astype(np.float64)
    # Horizontal text lines produce strong row-wise projection peaks.
    return float(np.var(projection))


def _estimate_and_correct_skew(gray: Image.Image) -> tuple[Image.Image, float]:
    best_score = _projection_score(gray)
    best_angle = 0.0
    # A small deterministic angle sweep corrects common phone-photo tilt.
    for angle in (-4, -3, -2, -1, -0.5, 0.5, 1, 2, 3, 4):
        candidate = gray.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        score = _projection_score(candidate)
        if score > best_score * 1.015:
            best_score = score
            best_angle = angle
    if abs(best_angle) < 0.25:
        return gray, 0.0
    return gray.rotate(best_angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255), best_angle



def _adaptive_threshold(gray: Image.Image) -> Image.Image:
    """Local mean thresholding for unevenly lit phone photos."""
    arr = np.asarray(gray, dtype=np.float32)
    height, width = arr.shape
    radius = max(9, min(35, int(min(height, width) * 0.025)))
    # Integral-image box mean keeps this implementation fast without OpenCV.
    padded = np.pad(arr, ((radius, radius), (radius, radius)), mode="edge")
    integral = np.pad(padded, ((1, 0), (1, 0)), mode="constant").cumsum(0).cumsum(1)
    size = 2 * radius + 1
    local = (integral[size:size + height, size:size + width]
             - integral[:height, size:size + width]
             - integral[size:size + height, :width]
             + integral[:height, :width]) / (size * size)
    # Offset preserves faint pencil strokes while rejecting broad shadows.
    binary = np.where(arr > (local - 10.0), 255, 0).astype(np.uint8)
    return Image.fromarray(binary, mode="L")

def load_and_enhance(image_bytes: bytes) -> tuple[Image.Image, dict[str, Image.Image], dict[str, Any]]:
    with Image.open(io.BytesIO(image_bytes)) as opened:
        if opened.format not in {"PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF"}:
            raise ValueError("Use a PNG, JPEG, WebP, BMP, TIFF, or GIF worksheet image.")
        image = ImageOps.exif_transpose(opened.convert("RGB"))
    if image.width * image.height > MAX_PIXELS:
        scale = (MAX_PIXELS / (image.width * image.height)) ** 0.5
        image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.Resampling.LANCZOS)
    scale = min(1.0, MAX_DIMENSION / max(image.width, image.height))
    if scale < 1:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS)

    gray = ImageOps.grayscale(image)
    gray, angle = _estimate_and_correct_skew(gray)
    # Normalize uneven/low lighting toward a readable paper background.
    mean_brightness = float(np.asarray(gray, dtype=np.uint8).mean())
    brightness_factor = max(0.78, min(1.55, 184.0 / max(1.0, mean_brightness)))
    normalized = ImageOps.autocontrast(gray, cutoff=0.5)
    normalized = ImageEnhance.Brightness(normalized).enhance(brightness_factor)
    normalized = ImageEnhance.Contrast(normalized).enhance(1.35)
    sharpened = normalized.filter(ImageFilter.UnsharpMask(radius=1.8, percent=150, threshold=3))

    threshold = _otsu_threshold(sharpened)
    binary = sharpened.point(lambda p: 255 if p > threshold else 0, mode="1").convert("L")
    adaptive = _adaptive_threshold(sharpened)
    # Median filtering suppresses isolated sensor noise without external CV libraries.
    denoised = sharpened.filter(ImageFilter.MedianFilter(size=3))

    variants = {
        "enhanced": sharpened,
        "contrast": denoised,
        "black_white": binary,
        "adaptive_threshold": adaptive,
    }
    meta = {
        "deskew_degrees": round(float(angle), 2),
        "brightness_adjustment": round(float(brightness_factor), 3),
        "threshold": int(threshold),
        "original_size": [int(image.width), int(image.height)],
        "enhanced_size": [int(sharpened.width), int(sharpened.height)],
    }
    return sharpened, variants, meta


def make_zoom_tiles(image: Image.Image, max_tiles: int = 6) -> list[tuple[str, Image.Image]]:
    """Make overlapping high-resolution regions so small worksheet print is enlarged."""
    width, height = image.size
    if width < 80 or height < 80:
        return [("Full page", image.copy())]
    columns = 2 if width >= height * 0.72 else 1
    rows = 3 if height > width * 1.05 else 2
    tiles: list[tuple[str, Image.Image]] = []
    overlap_x = int(width * 0.045)
    overlap_y = int(height * 0.035)
    for row in range(rows):
        for col in range(columns):
            left = round(col * width / columns) - (overlap_x if col else 0)
            right = round((col + 1) * width / columns) + (overlap_x if col < columns - 1 else 0)
            top = round(row * height / rows) - (overlap_y if row else 0)
            bottom = round((row + 1) * height / rows) + (overlap_y if row < rows - 1 else 0)
            crop = image.crop((max(0, left), max(0, top), min(width, right), min(height, bottom)))
            tiles.append((f"Zoom {len(tiles) + 1}", crop))
            if len(tiles) >= max_tiles:
                return tiles
    return tiles


def preview_data_url(image: Image.Image, max_width: int = 560) -> str:
    preview = image.convert("RGB")
    if preview.width > max_width:
        height = max(1, round(preview.height * max_width / preview.width))
        preview = preview.resize((max_width, height), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    preview.save(buffer, format="JPEG", quality=78, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
