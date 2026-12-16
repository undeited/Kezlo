#!/usr/bin/env python3
"""Local OCR inference for uploaded images and publicly reachable web images."""
from __future__ import annotations
import io
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.request import Request, HTTPRedirectHandler, build_opener, HTTPSHandler
import ssl

from PIL import Image, ImageOps, ImageFilter

from .model import KezloOCR, IMAGE_HEIGHT, WIDTH_STRIDE, decode_ctc
from .data import find_fonts
from web_search.utils import is_public_http_url

BASE_DIR = Path(__file__).resolve().parents[1]
OCR_CHECKPOINT = BASE_DIR / "data" / "ocr" / "ocr_model.pt"
MAX_IMAGE_BYTES = 7 * 1024 * 1024
MAX_IMAGE_PIXELS = 18_000_000
_MODEL = None
_MODEL_META = None
_MODEL_LOCK = threading.Lock()


def _load_model():
    global _MODEL, _MODEL_META
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL, _MODEL_META
        if not OCR_CHECKPOINT.exists():
            return None, None
        try:
            import torch
            payload = torch.load(OCR_CHECKPOINT, map_location="cpu", weights_only=False)
            model = KezloOCR(
                num_classes=int(payload.get("config", {}).get("num_classes", 96)),
                hidden_size=int(payload.get("config", {}).get("hidden_size", 64)),
            )
            model.load_state_dict(payload["model_state"], strict=True)
            model.eval()
            _MODEL = model
            _MODEL_META = payload.get("training", {})
            return _MODEL, _MODEL_META
        except Exception:
            return None, None


class _SafeImageRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_http_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_public_image(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    if not is_public_http_url(url):
        raise ValueError("Only publicly reachable HTTP/HTTPS image URLs are allowed.")
    request = Request(url, headers={"User-Agent": "Kezlo-Local-OCR/1.0", "Accept": "image/*"})
    opener = build_opener(_SafeImageRedirectHandler(), HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(request, timeout=timeout) as response:
        final_url = response.geturl()
        if not is_public_http_url(final_url):
            raise ValueError("The image URL redirected to a non-public address.")
        content_type = (response.headers.get("Content-Type") or "").lower()
        if not content_type.startswith("image/"):
            raise ValueError("The selected URL did not return an image.")
        data = response.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image is larger than the 7 MB OCR limit.")
    return data, final_url


def _prepare_image(image: Image.Image, max_width: int = 1280):
    image = ImageOps.exif_transpose(image).convert("RGB")
    if image.width * image.height > MAX_IMAGE_PIXELS:
        scale = (MAX_IMAGE_PIXELS / (image.width * image.height)) ** 0.5
        image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.Resampling.LANCZOS)
    # Keep aspect ratio; page segmentation happens before line normalization.
    gray = ImageOps.grayscale(image)
    if gray.width > max_width:
        scale = max_width / gray.width
        gray = gray.resize((max_width, max(1, int(gray.height * scale))), Image.Resampling.LANCZOS)
    return gray


def _otsu_threshold(image: Image.Image) -> int:
    histogram = image.histogram()[:256]
    total = sum(histogram)
    sum_total = sum(index * count for index, count in enumerate(histogram))
    sum_background = weight_background = 0
    max_variance = -1.0
    threshold = 150
    for value, count in enumerate(histogram):
        weight_background += count
        if weight_background == 0:
            continue
        weight_foreground = total - weight_background
        if weight_foreground == 0:
            break
        sum_background += value * count
        mean_background = sum_background / weight_background
        mean_foreground = (sum_total - sum_background) / weight_foreground
        variance = weight_background * weight_foreground * (mean_background - mean_foreground) ** 2
        if variance > max_variance:
            max_variance = variance
            threshold = value
    return threshold


def _segment_lines(gray: Image.Image) -> list[Image.Image]:
    import numpy as np
    # Use horizontal ink projection to locate paragraph lines in ordinary scans/screenshots.
    threshold = _otsu_threshold(gray)
    pixels = np.asarray(gray, dtype="uint8")
    # Avoid treating dim/gray paper backgrounds as foreground strokes.
    ink = pixels < min(180, max(70, threshold + 8))
    row_counts = ink.sum(axis=1)
    active = row_counts > max(1, int(gray.width * 0.003))
    spans = []
    start = None
    gap = 0
    for y, is_active in enumerate(active.tolist()):
        if is_active and start is None:
            start = y
            gap = 0
        elif start is not None and is_active:
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 5:
                end = y - gap + 1
                if end - start >= 5:
                    spans.append((start, end))
                start = None
                gap = 0
    if start is not None and gray.height - start >= 5:
        spans.append((start, gray.height))
    if not spans:
        return [gray]
    lines = []
    for top, bottom in spans[:100]:
        crop = gray.crop((0, max(0, top - 3), gray.width, min(gray.height, bottom + 3)))
        if crop.height >= 5 and crop.width >= 5:
            lines.append(crop)
    return lines or [gray]


def _line_tensor(line: Image.Image):
    import numpy as np
    import torch
    line = ImageOps.grayscale(line)
    width = max(4, int(round(line.width * (IMAGE_HEIGHT / max(1, line.height)))))
    width = min(1024, width)
    resized = line.resize((width, IMAGE_HEIGHT), Image.Resampling.LANCZOS)
    pixels = 1.0 - (np.asarray(resized, dtype="float32") / 255.0)
    padded_width = ((pixels.shape[1] + WIDTH_STRIDE - 1) // WIDTH_STRIDE) * WIDTH_STRIDE
    if padded_width != pixels.shape[1]:
        pixels = np.pad(pixels, ((0, 0), (0, padded_width - pixels.shape[1])), constant_values=0.0)
    return torch.from_numpy(pixels.copy()).unsqueeze(0).unsqueeze(0), padded_width // WIDTH_STRIDE


def _decode_with_tesseract(image: Image.Image, psm: int = 6) -> str | None:
    executable = os.environ.get("KEZLO_TESSERACT_PATH") or "tesseract"
    import shutil
    if not shutil.which(executable):
        return None
    with tempfile.TemporaryDirectory(prefix="kezlo-ocr-") as temp_dir:
        input_path = Path(temp_dir) / "input.png"
        image.save(input_path, format="PNG")
        try:
            result = subprocess.run(
                [executable, str(input_path), "stdout", "--psm", str(max(3, min(13, int(psm))))],
                capture_output=True, text=True, timeout=15, check=False,
                env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"},
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return None
    return None


def read_image_bytes(image_bytes: bytes, filename: str = "uploaded image") -> dict:
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image is empty or larger than the 7 MB OCR limit.")
    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            if opened.format not in {"PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF"}:
                raise ValueError("This image format is not supported. Use PNG, JPEG, WebP, BMP, TIFF, or GIF.")
            gray = _prepare_image(opened.convert("RGB"))
    except Image.DecompressionBombError as exc:
        raise ValueError("This image is too large to process safely.") from exc
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"Could not decode the uploaded image: {exc}") from exc

    model, meta = _load_model()
    custom_text = ""
    custom_confidence = 0.0
    if model is not None and int((meta or {}).get("steps", 0)) >= 100:
        import torch
        line_texts = []
        confidence_values = []
        with torch.inference_mode():
            for line in _segment_lines(gray):
                tensor, _input_len = _line_tensor(line)
                logits = model(tensor)
                text, confidence = decode_ctc(logits[0])
                if text:
                    line_texts.append(text)
                    confidence_values.append(confidence)
        custom_text = "\n".join(line_texts)
        custom_confidence = sum(confidence_values) / len(confidence_values) if confidence_values else 0.0

    # Optional local Tesseract fallback/companion. This invokes a computer-local
    # executable, not a hosted OCR service or AI API. It is never downloaded.
    use_tesseract = os.environ.get("KEZLO_OCR_USE_TESSERACT", "1").lower() not in {"0", "false", "no"}
    tesseract_text = _decode_with_tesseract(gray) if use_tesseract else None
    if custom_text and custom_confidence >= 0.65:
        chosen_text, engine = custom_text, "kezlo-crnn-ctc"
        if tesseract_text and len(tesseract_text) > len(custom_text) * 1.2:
            chosen_text, engine = tesseract_text, "local-tesseract-fallback"
    elif tesseract_text:
        chosen_text, engine = tesseract_text, "local-tesseract-fallback"
    else:
        # Suppress low-confidence guesses instead of presenting random characters
        # as a successful transcription.
        chosen_text, engine = ("", "unavailable")

    return {
        "ok": bool(chosen_text.strip()),
        "filename": str(filename)[:180],
        "text": chosen_text,
        "engine": engine,
        "custom_model_available": model is not None,
        "custom_model_training_steps": int((meta or {}).get("steps", 0)),
        "custom_model_confidence": round(custom_confidence, 4),
        "tesseract_available": bool(tesseract_text),
        "note": "Local OCR extraction only. Accuracy depends on image quality, language, fonts, and model training; review the recognized text.",
    }
