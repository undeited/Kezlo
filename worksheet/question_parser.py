#!/usr/bin/env python3
"""Split OCR output into likely worksheet questions and their answer choices."""
from __future__ import annotations
import re

NUMBERED = re.compile(r"^\s*(?:(?:question|problem|q)\s*)?\(?\d{1,3}[.)]\s*(.*)$", re.I)
OPTION = re.compile(r"(?:^|\s)([A-D])\s*[).:]\s*(.+?)(?=(?:\s+[A-D]\s*[).:]\s)|$)", re.I)
QUESTION_START = re.compile(
    r"^\s*(?:solve|what is|find|evaluate|simplify|factor|expand|calculate|compute|determine|graph|write|define|explain|describe|how many|how much|which|name the|state the)\b",
    re.I,
)


def clean_ocr_text(text: str) -> str:
    value = (text or "").replace("\r", "\n").replace("\x0c", "\n")
    value = value.replace("−", "-").replace("–", "-").replace("×", "*")
    value = value.replace("÷", "/").replace("＝", "=").replace("≤", "<=").replace("≥", ">=")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def extract_choices(text: str) -> list[dict]:
    choices = []
    for match in OPTION.finditer(text.replace("\n", " ")):
        label = match.group(1).upper()
        content = match.group(2).strip(" ;,")
        if content:
            choices.append({"label": label, "text": content})
    # Handle each choice appearing on a separate line.
    if not choices:
        for line in text.splitlines():
            match = re.match(r"^\s*([A-D])\s*[).:]\s*(.+)$", line, re.I)
            if match:
                choices.append({"label": match.group(1).upper(), "text": match.group(2).strip()})
    unique = {}
    for item in choices:
        unique[item["label"]] = item
    return list(unique.values())


def split_questions(text: str, max_questions: int = 30) -> list[dict]:
    cleaned = clean_ocr_text(text)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    groups: list[str] = []
    current: list[str] = []
    for line in lines:
        match = NUMBERED.match(line)
        if match:
            if current:
                groups.append(" ".join(current))
            current = [match.group(1).strip()]
        elif current and QUESTION_START.match(line) and len(" ".join(current)) >= 10:
            # Some phone OCR drops question numbers and blank lines. Recognize
            # common new-question stems so the entire page does not become one item.
            groups.append(" ".join(current))
            current = [line]
        elif current:
            current.append(line)
        elif len(line) >= 12:
            # Before the first numbered problem, preserve directions/questions
            # but discard common worksheet titles and course headers.
            is_direction = re.search(r"\b(show|round|use the|read the|answer the|complete|write|match|graph|simplify|solve|evaluate|find|calculate|explain|describe|define|what|why|how)\b", line, re.I)
            is_admin = re.match(r"^(name|date|class|period|student|teacher|directions|instructions)\s*[:.]?", line, re.I)
            if is_direction and not is_admin:
                current = [line]
    if current:
        groups.append(" ".join(current))

    if not groups:
        # OCR often misses question numbers; use paragraph/line chunks as a fallback.
        paragraphs = [p.strip().replace("\n", " ") for p in re.split(r"\n\s*\n", cleaned) if len(p.strip()) >= 12]
        groups = paragraphs or [line for line in lines if len(line) >= 12]

    results = []
    for index, value in enumerate(groups[:max_questions], 1):
        value = re.sub(r"\s+", " ", value).strip()
        choices = extract_choices(value)
        stem = value
        if choices:
            for option in choices:
                stem = re.sub(rf"\b{option['label']}\s*[).:]\s*{re.escape(option['text'])}", " ", stem, flags=re.I)
            stem = re.sub(r"\s+", " ", stem).strip()
        lower = value.casefold()
        math_signal = bool(re.search(r"(?:\d\s*[+*/=^%<>\-]\s*\d|\b(?:solve|simplify|factor|expand|evaluate|equation|quadratic|linear|slope|area|perimeter|percent|fraction|mean|average|ratio|proportion|volume|radius|diameter|inequality|system|circle|circumference|triangle|rectangle|evaluate|calculate)\b|[xy]\s*=|\d\s*%|√|π|×|÷)", lower))
        if choices:
            kind = "multiple_choice_math" if math_signal else "multiple_choice"
        elif math_signal:
            kind = "math"
        elif re.search(r"\b(explain|describe|define|why|what|how|who|when|where)\b", lower):
            kind = "short_answer"
        else:
            kind = "instruction_or_other"
        results.append({"number": index, "text": value, "stem": stem, "choices": choices, "kind": kind})
    return results
