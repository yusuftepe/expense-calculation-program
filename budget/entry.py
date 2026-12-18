"""Harcama formundaki ürün ve tutar kontrolleri."""

from __future__ import annotations

import io
import math
from datetime import date

from PIL import Image, UnidentifiedImageError

from budget.i18n import AppError
from budget.money import to_kurus
from budget.repository import ExpenseItem

ITEM_NAME_COL = "Product"
ITEM_AMOUNT_COL = "Amount (₺)"

MAX_PIXELS = 40_000_000
_FORMAT_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def _is_blank(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def items_from_rows(rows: list[dict]) -> list[ExpenseItem]:
    items = []
    for index, row in enumerate(rows, start=1):
        name = row.get(ITEM_NAME_COL)
        amount = row.get(ITEM_AMOUNT_COL)
        if _is_blank(name):
            # Formun sonundaki boş satırı atla.
            if _is_blank(amount) or amount == 0:
                continue
            raise AppError("err_line_name", index=index)

        name = str(name).strip()
        if _is_blank(amount):
            raise AppError("err_line_amount", index=index, name=name)
        try:
            kurus = to_kurus(amount)
        except ValueError as exc:
            raise AppError("err_line_invalid", index=index) from exc
        if kurus <= 0:
            raise AppError("err_line_positive", index=index, name=name)
        items.append(ExpenseItem(name, kurus))
    return items


def resolve_total(total_lira: float | None, items: list[ExpenseItem]) -> int:
    """Toplam girilmediyse ürün tutarlarını topla."""
    total = to_kurus(total_lira or 0)
    if total == 0 and items:
        for item in items:
            total += item.amount_kurus
        return total
    if total <= 0:
        raise AppError("err_total_positive")
    return total


def clamp_date(value: date | None, today: date) -> tuple[date, bool]:
    """Use ``value`` if it is a plausible past date, else today. Returns (date, was_adjusted)."""
    if value is None:
        return today, False
    if value > today or value.year < 2000:
        return today, True
    return value, False


def inspect_image(data: bytes) -> str:
    """Validate image bytes and return the file extension to store them with."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError,
            Image.DecompressionBombError) as exc:
        raise AppError("err_not_image") from exc
    if img.width * img.height > MAX_PIXELS:
        raise AppError("err_image_pixels")
    if fmt not in _FORMAT_EXTENSIONS:
        raise AppError("err_image_format")
    return _FORMAT_EXTENSIONS[fmt]
