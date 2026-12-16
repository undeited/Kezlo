#!/usr/bin/env python3
"""Local worksheet analysis: enhance, deskew, zoom, OCR, parse, and solve.

No hosted vision model or AI API is used. Optional web research uses the
project's public Google-page scraper only when explicitly enabled.
"""
from __future__ import annotations

import difflib
import os
import re
from typing import Any, Callable

from PIL import Image

from .image_tools import load_and_enhance, make_zoom_tiles, preview_data_url
from .layout import detect_text_regions, crop_regions
from .annotation import create_answer_notes_preview, image_to_data_url
from .math_solver import solve_math_question
from .question_parser import split_questions
from .router import classify_question


def _ocr_with_tesseract(image: Image.Image, psm: int = 6) -> str | None:
    from ocr.reader import _decode_with_tesseract
    return _decode_with_tesseract(image, psm=psm)


def _ocr_with_crnn(image: Image.Image) -> tuple[str, float] | None:
    try:
        import torch
        from ocr.reader import _load_model, _segment_lines, _line_tensor
        from ocr.model import decode_ctc
        model, meta = _load_model()
        if model is None or int((meta or {}).get("steps", 0)) < 100:
            return None
        parts, confidences = [], []
        with torch.inference_mode():
            for line in _segment_lines(image)[:60]:
                tensor, _ = _line_tensor(line)
                text, confidence = decode_ctc(model(tensor)[0])
                if text.strip():
                    parts.append(text.strip())
                    confidences.append(confidence)
        return "\n".join(parts), (sum(confidences) / len(confidences) if confidences else 0.0)
    except Exception:
        return None


def _ocr(image: Image.Image, psm: int = 6) -> tuple[str, str, float]:
    text = ""
    use_tesseract = os.environ.get("KEZLO_OCR_USE_TESSERACT", "1").lower() not in {"0", "false", "no"}
    if use_tesseract:
        try:
            text = _ocr_with_tesseract(image, psm=psm) or ""
        except Exception:
            text = ""
    if text.strip():
        return text.strip(), "local-tesseract", 0.82
    neural = _ocr_with_crnn(image)
    if neural and neural[0].strip() and neural[1] >= 0.52:
        return neural[0].strip(), "kezlo-crnn-ctc", neural[1]
    return "", "unavailable", 0.0


def _text_quality(text: str) -> float:
    if not text or not text.strip():
        return 0.0
    chars = [char for char in text if not char.isspace()]
    if not chars:
        return 0.0
    useful = sum(char.isalnum() or char in "=+-*/().,%?$:'\"[]{}<>^√π" for char in chars)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    words = re.findall(r"[A-Za-z0-9]+", text)
    # Reward math notation and structured line breaks, penalize symbol soup.
    quality = len(chars) * 0.7 + len(lines) * 12 + len(words) * 4 + (useful / len(chars)) * 35
    if re.search(r"\d\s*[=+*/^%-]\s*\d", text):
        quality += 35
    return quality


def _ocr_candidate_quality(text: str) -> float:
    """Prefer OCR passes that preserve question boundaries and clean symbols."""
    if not text or not text.strip():
        return 0.0
    numbered = len(re.findall(r"(?m)^\s*(?:question\s*)?\d{1,2}[.)]", text, re.I))
    starts = len(re.findall(
        r"(?im)^\s*(?:solve|what is|find|evaluate|simplify|factor|expand|calculate|compute|determine|graph|which|how many|how much)\b",
        text,
    ))
    suspicious = len(re.findall(r"[^A-Za-z0-9\s][^A-Za-z0-9\s]+", text))
    return _text_quality(text) + numbered * 14 + starts * 7 - suspicious * 10


def _merge_tile_texts(base: str, tile_results: list[tuple[str, str]]) -> str:
    output = [line.strip() for line in (base or "").splitlines() if line.strip()]
    normalized = [re.sub(r"\W+", "", line.casefold()) for line in output]
    for _label, text in tile_results:
        for line in (text or "").splitlines():
            candidate = line.strip()
            key = re.sub(r"\W+", "", candidate.casefold())
            if len(key) < 6 or len(candidate.split()) < 2:
                continue
            if any(key in old or old in key or difflib.SequenceMatcher(None, key, old).ratio() > 0.72 for old in normalized if old):
                continue
            output.append(candidate)
            normalized.append(key)
    return "\n".join(output)


def _choice_match(answer: str, choices: list[dict]) -> str | None:
    answer_key = re.sub(r"[^a-z0-9.-]", "", answer.casefold())
    for option in choices:
        candidate_key = re.sub(r"[^a-z0-9.-]", "", option["text"].casefold())
        if answer_key and (answer_key == candidate_key or answer_key in candidate_key or candidate_key in answer_key):
            return option["label"]
    return None


def analyze_worksheet_bytes(
    image_bytes: bytes,
    filename: str = "worksheet image",
    knowledge_base=None,
    use_web_search: bool = False,
    search_fn: Callable[[str], dict] | None = None,
    max_web_questions: int = 3,
) -> dict:
    """Run the local worksheet pipeline and return answers plus review images."""
    if not image_bytes or len(image_bytes) > 7 * 1024 * 1024:
        raise ValueError("Image is empty or larger than the 7 MB upload limit.")
    enhanced, variants, image_meta = load_and_enhance(image_bytes)

    # First pass: multiple enhancement modes on the complete page.
    variants_to_read = [
        ("enhanced full page", enhanced, 6),
        ("contrast full page", variants["contrast"], 11),
        ("adaptive threshold", variants["adaptive_threshold"], 11),
        ("black-and-white page", variants["black_white"], 6),
    ]
    full_candidates: list[tuple[str, str, str, float]] = []
    for label, image, psm in variants_to_read:
        text, engine, confidence = _ocr(image, psm=psm)
        full_candidates.append((label, text, engine, confidence))

    # Second pass: layout-based question blocks plus overlapping grid zooms.
    regions = detect_text_regions(enhanced, max_regions=18)
    region_crops = crop_regions(enhanced, regions[:10])
    grid_tiles = make_zoom_tiles(enhanced, max_tiles=6)
    tile_candidates: list[tuple[str, str]] = []
    tile_previews: list[tuple[str, Image.Image]] = []
    for label, tile, _region in region_crops:
        text, _engine, _confidence = _ocr(tile, psm=6)
        tile_candidates.append((label, text))
        tile_previews.append((label, tile))
    for label, tile in grid_tiles:
        text, _engine, _confidence = _ocr(tile, psm=6)
        tile_candidates.append((label, text))
        tile_previews.append((label, tile))

    full_best = max(full_candidates, key=lambda item: _ocr_candidate_quality(item[1]), default=("none", "", "unavailable", 0.0))
    merged_tiles = _merge_tile_texts("", tile_candidates)
    full_line_count = len([line for line in full_best[1].splitlines() if line.strip()])
    full_question_count = len(re.findall(r"(?m)^\s*(?:question\s*)?\d{1,2}[.)]", full_best[1], re.I))
    full_is_readable = bool(full_best[1].strip()) and (
        _text_quality(full_best[1]) >= 145 or full_line_count >= 3 or full_question_count >= 2
    )
    if full_is_readable:
        # Full-page OCR preserves reading order and question boundaries. Zoom
        # crops remain visible to the user but are not blindly concatenated.
        recognized_text = full_best[1].strip()
        engine = full_best[2]
    elif _text_quality(merged_tiles) > _text_quality(full_best[1]) * 1.08:
        recognized_text = _merge_tile_texts(merged_tiles, [(full_best[0], full_best[1])])
        engine = "multi-pass-zoom-regions"
    else:
        recognized_text = full_best[1].strip()
        engine = full_best[2] if full_best[1] else "unavailable"

    # A final custom-CRNN pass makes the model useful even if the local
    # Tesseract executable is not installed. It is accepted only at threshold.
    neural_full = _ocr_with_crnn(enhanced)
    if neural_full and neural_full[0].strip():
        if not recognized_text.strip() and neural_full[1] >= 0.52:
            recognized_text, engine = neural_full[0], "kezlo-crnn-ctc"
        elif neural_full[1] >= 0.72 and _text_quality(neural_full[0]) > _text_quality(recognized_text) * 1.15:
            recognized_text, engine = neural_full[0], "kezlo-crnn-ctc"

    # Tesseract sometimes renders a superscript 2 as an asterisk in printed
    # algebra. Repair only the recognizable quadratic pattern x*2 +/- bx.
    recognized_text = re.sub(
        r"\b([A-Za-z])\*2(?=\s*[+-]\s*\d+\1\b)",
        r"\1^2", recognized_text, flags=re.I,
    )
    questions = split_questions(recognized_text)
    question_results = []
    all_sources: dict[str, dict] = {}
    web_count = 0
    for question in questions:
        text = question["text"]
        router = classify_question(text)
        result: dict[str, Any] = {
            "number": question["number"], "question": text,
            "kind": question["kind"], "router": router,
            "choices": question["choices"], "status": "needs_review",
        }
        math_result = solve_math_question(text) if question["kind"] in {"math", "multiple_choice_math"} else None
        if math_result and math_result.get("ok"):
            result.update({
                "status": "solved", "answer": math_result["answer"],
                "steps": math_result["steps"], "method": math_result.get("method"),
                "confidence": math_result.get("confidence", 0.8),
            })
            matched_choice = _choice_match(math_result["answer"], question["choices"])
            if matched_choice:
                matched = next((choice["text"] for choice in question["choices"] if choice["label"] == matched_choice), "")
                result["answer"] = f"{matched_choice}) {matched}"
        else:
            if math_result and math_result.get("reason"):
                result["reason"] = math_result["reason"]
            hits = knowledge_base.search(text, top_k=3) if knowledge_base is not None else []
            useful_hits = [hit for hit in hits if float(hit.get("score", 0)) >= 0.08]
            if useful_hits:
                hit = useful_hits[0]
                result["status"] = "reference_found"
                result["reference"] = {
                    "title": hit.get("title", "Local reference"),
                    "source": hit.get("source", "knowledge library"),
                    "excerpt": hit.get("excerpt", "")[:1400],
                }
            elif use_web_search and search_fn and web_count < max_web_questions:
                try:
                    search_result = search_fn(text[:260])
                    web_count += 1
                    content = str(search_result.get("content", ""))[:3200]
                    if content:
                        result["status"] = "web_evidence"
                        result["web_evidence"] = content
                        for source in search_result.get("sources", [])[:6]:
                            url = source.get("url")
                            if url:
                                all_sources[url] = source
                except Exception as exc:
                    result["web_error"] = str(exc)[:180]
        question_results.append(result)

    # The original upload is never overwritten. Enhanced variants, solved
    # answer panel, and zoom crops are separate previews for inspection.
    completed_preview = create_answer_notes_preview(enhanced, question_results)
    previews = [
        {"label": "Worksheet + answers and steps", "data_url": image_to_data_url(completed_preview)},
        {"label": "Auto-enhanced", "data_url": preview_data_url(enhanced)},
        {"label": "High contrast", "data_url": preview_data_url(variants["contrast"])},
        {"label": "Adaptive lighting", "data_url": preview_data_url(variants["adaptive_threshold"])},
        {"label": "Black and white", "data_url": preview_data_url(variants["black_white"])},
    ]
    seen_labels = set()
    for label, tile in tile_previews:
        if label in seen_labels:
            continue
        seen_labels.add(label)
        previews.append({"label": label, "data_url": preview_data_url(tile, max_width=640)})
        if len(previews) >= 10:
            break

    lines = ["## Worksheet analysis", ""]
    lines.append(
        f"**Image preparation:** brightness and contrast normalized, adaptive thresholding and sharpening applied, "
        f"estimated deskew {image_meta['deskew_degrees']}°, {len(regions)} layout regions detected, "
        f"and {len(tile_previews)} zoom crops inspected."
    )
    lines.append(f"**Text recognition:** {engine}. Review the transcription because OCR can confuse 1/l, 0/O, plus/minus signs, and decimal points.")
    lines.append("")
    if not recognized_text.strip():
        lines.append("I couldn't read enough text to solve this image. The enhanced and zoomed previews are included below. Try a sharp, straight-on image with good lighting.")
    elif not question_results:
        lines.append("I extracted text, but couldn't confidently separate it into questions. Check the recognized text below and send a closer crop if needed.")
        lines.extend(["", "```text", recognized_text[:10000], "```"])
    else:
        for item in question_results:
            lines.append(f"### {item['number']}. {item['question']}")
            if item["status"] == "solved":
                lines.append(f"**Answer:** {item['answer']}")
                for step in item.get("steps", []):
                    lines.append(f"- {step}")
                lines.append(f"*Local symbolic solver · parse confidence {item.get('confidence', 0):.0%}. Check that the OCR copied the equation correctly.*")
            elif item["status"] == "reference_found":
                ref = item["reference"]
                lines.append(f"**Relevant local reference:** {ref['title']} ({ref['source']})")
                lines.append(ref["excerpt"])
                lines.append("This reference is supporting material, not a guaranteed completed answer; verify it against the worksheet wording.")
            elif item["status"] == "web_evidence":
                lines.append("**Web research evidence:**")
                lines.append(item["web_evidence"][:2000])
                lines.append("Use the linked source chips to verify the answer; retrieved pages can be incomplete or disagree with your class materials.")
            else:
                lines.append("**Needs review:** " + item.get("reason", "I couldn't find enough reliable information to answer this question."))
                if item.get("choices"):
                    lines.append("Choices: " + " · ".join(f"{choice['label']}) {choice['text']}" for choice in item["choices"]))
            lines.append("")
    if use_web_search:
        lines.append("Web search was enabled for non-math questions where local references were insufficient. Math is solved locally where the symbolic solver supports the problem.")
    else:
        lines.append("Web search was not used. Enable Kezlo web search to retrieve public source pages for non-math questions while online.")

    return {
        "ok": bool(recognized_text.strip()), "filename": str(filename)[:180],
        "text": recognized_text[:24000], "ocr_engine": engine,
        "ocr_quality_score": round(_text_quality(recognized_text), 2),
        "image_preparation": image_meta, "layout_regions": regions,
        "zoom_regions": len(tile_previews), "previews": previews,
        "questions": question_results, "sources": list(all_sources.values()),
        "markdown": "\n".join(lines), "no_hosted_ai_or_ocr_api": True,
        "capabilities": {
            "image_preprocessing": True, "deskew": True, "adaptive_threshold": True,
            "multi_crop_ocr": True, "symbolic_math": True,
            "web_research": bool(use_web_search),
        },
        "note": "Image processing, OCR inference, question routing, and symbolic mathematics run locally. OCR mistakes can change the problem; review recognized text and answers before using them.",
    }
