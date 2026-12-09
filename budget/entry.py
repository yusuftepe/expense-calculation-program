"""Pure helpers behind the entry forms (no Streamlit), so they can be unit-tested."""

from __future__ import annotations

import io
import math
from datetime import date
from decimal import Decimal, InvalidOperation

from PIL import Image, UnidentifiedImageError

from budget.i18n import AppError
from budget.money import DEFAULT_CURRENCY, currency_decimals, to_kurus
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


def has_fraction(value) -> bool:
    """True if a typed amount is not a whole number (e.g. 125.6)."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return False  # to_kurus reports invalid amounts
    return dec.is_finite() and dec != dec.to_integral_value()


def to_minor(value, currency: str = DEFAULT_CURRENCY) -> int:
    """A typed amount -> stored minor units (1/100), as for every currency.

    The selected currency decides the decimals: TRY/EUR/USD/GBP keep kuruş/cents (125.75 ->
    12575), while a currency without decimals (JPY) refuses a fractional amount instead of
    storing it and showing it rounded.
    """
    if currency_decimals(currency) == 0 and has_fraction(value):
        raise AppError("err_whole_amount", currency=currency)
    return to_kurus(value)


def items_from_rows(rows: list[dict], currency: str = DEFAULT_CURRENCY) -> list[ExpenseItem]:
    """Turn data-editor rows into item lines. Fully empty rows are ignored."""
    items: list[ExpenseItem] = []
    for index, row in enumerate(rows, start=1):
        name, amount = row.get(ITEM_NAME_COL), row.get(ITEM_AMOUNT_COL)
        if _is_blank(name) and (_is_blank(amount) or amount == 0):
            continue
        if _is_blank(name):
            raise AppError("err_line_name", index=index)
        if _is_blank(amount):
            raise AppError("err_line_amount", index=index, name=str(name).strip())
        if currency_decimals(currency) == 0 and has_fraction(amount):
            raise AppError("err_line_whole", index=index, name=str(name).strip(),
                           currency=currency)
        try:
            kurus = to_kurus(amount)
        except ValueError as exc:
            raise AppError("err_line_invalid", index=index) from exc
        if kurus <= 0:
            raise AppError("err_line_positive", index=index, name=str(name).strip())
        items.append(ExpenseItem(str(name).strip(), kurus))
    return items


def resolve_total(total_lira: float | None, items: list[ExpenseItem],
                  currency: str = DEFAULT_CURRENCY) -> int:
    """Total in kuruş; if the total was left at 0, use the sum of the item lines."""
    total = to_minor(total_lira or 0, currency)
    if total == 0 and items:
        return sum(i.amount_kurus for i in items)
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
