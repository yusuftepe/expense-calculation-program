"""Render synthetic receipt images for OCR tests."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

SAMPLE_RECEIPT_LINES: list[str] = [
    "ORNEK MARKET A.S.",
    "TARIH: 15.11.2026  SAAT: 14:32",
    "",
    "EKMEK *8,50",
    "SUT 1L *32,75",
    "DOMATES KG *45,90",
    "PEYNIR *120,00",
    "",
    "TOPKDV *20,72",
    "TOPLAM *207,15",
]

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\cour.ttf",
    r"C:\Windows\Fonts\arial.ttf",
)


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_receipt_image(lines: list[str], width: int = 900) -> bytes:
    """Draw lines as black text on white and return PNG bytes."""
    font = _load_font(36)
    margin = 50
    spacing = 62
    height = margin * 2 + spacing * max(len(lines), 1)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((margin, margin + row * spacing), line, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
