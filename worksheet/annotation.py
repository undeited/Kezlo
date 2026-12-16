                      
"""Create a non-destructive worksheet preview with a side panel of solutions."""
from __future__ import annotations

import io
import textwrap
from PIL import Image, ImageDraw, ImageFont


def _font(size: int, bold: bool = False):
    options = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/Library/Fonts/Arial Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ] if bold else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/Library/Fonts/Arial.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    )
    for path in options:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(text: str, width: int = 46) -> list[str]:
    return textwrap.wrap(str(text or ""), width=width, break_long_words=True, break_on_hyphens=False) or [""]


def create_answer_notes_preview(page: Image.Image, questions: list[dict], max_page_height: int = 1500) -> Image.Image:
    """Place an enhanced worksheet image beside a readable answer/steps panel.

    The source page is never drawn over or modified. The output is a separate
    preview for inspection, not a claim that answers were physically written
    into the original worksheet answer blanks.
    """
    source = page.convert("RGB")
    if source.height > max_page_height:
        scale = max_page_height / source.height
        source = source.resize((max(1, round(source.width * scale)), max_page_height), Image.Resampling.LANCZOS)
    if source.width > 1500:
        scale = 1500 / source.width
        source = source.resize((1500, max(1, round(source.height * scale))), Image.Resampling.LANCZOS)

    panel_width = 650
    pad = 28
    title_font = _font(28, bold=True)
    section_font = _font(21, bold=True)
    body_font = _font(17)
    small_font = _font(14)

    blocks: list[tuple[str, list[str]]] = []
    for item in questions or []:
        label = f"Question {item.get('number', '?')}"
        lines = [f"Prompt: {item.get('question', '')}"]
        if item.get("status") == "solved":
            lines.append(f"Answer: {item.get('answer', '—')}")
            for step in item.get("steps", []):
                lines.append(f"• {step}")
        elif item.get("status") == "web_evidence":
            lines.append("Research notes are in the chat response; verify the linked sources.")
        elif item.get("status") == "reference_found":
            lines.append(f"Local reference: {(item.get('reference') or {}).get('title', 'reference')}")
        else:
            lines.append("Needs review — the text or math was not clear enough to solve safely.")
        wrapped = []
        for line in lines:
            wrapped.extend(_wrap(line, 50))
        blocks.append((label, wrapped))

    line_height = 25
    estimated_height = 150 + sum(38 + (len(lines) + 1) * line_height + 18 for _label, lines in blocks)
    panel_height = max(source.height, min(3000, estimated_height))
    panel = Image.new("RGB", (panel_width, panel_height), (250, 251, 253))
    draw = ImageDraw.Draw(panel)
    y = pad
    draw.text((pad, y), "Kezlo worksheet notes", font=title_font, fill=(25, 33, 46))
    y += 44
    draw.text((pad, y), "Compare every answer with the original page.", font=small_font, fill=(88, 98, 112))
    y += 36

    if not blocks:
        draw.text((pad, y), "No questions were confidently extracted.", font=body_font, fill=(45, 52, 64))
    for label, lines in blocks:
        if y > panel_height - 80:
            break
        draw.line((pad, y, panel_width - pad, y), fill=(208, 215, 224), width=2)
        y += 12
        draw.text((pad, y), label, font=section_font, fill=(28, 48, 76))
        y += 32
        for line in lines:
            if y > panel_height - 32:
                break
            draw.text((pad + 4, y), line, font=body_font, fill=(40, 47, 58))
            y += line_height
        y += 10

    canvas = Image.new("RGB", (source.width + panel_width, max(source.height, panel.height)), (235, 238, 243))
    canvas.paste(source, (0, 0))
    canvas.paste(panel, (source.width, 0))
    return canvas


def image_to_data_url(image: Image.Image, max_width: int = 1800) -> str:
    preview = image.convert("RGB")
    if preview.width > max_width:
        scale = max_width / preview.width
        preview = preview.resize((max_width, max(1, round(preview.height * scale))), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    preview.save(buffer, format="JPEG", quality=82, optimize=True)
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
