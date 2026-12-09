"""Money helpers. All amounts are stored and summed as integer kuruş (1 TRY = 100 kuruş)."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from budget.config import CURRENCY_SYMBOL


def to_kurus(value: float | int | str | Decimal) -> int:
    """Convert a lira amount (e.g. 12.5 or "12.50") to integer kuruş, rounding half-up."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid amount: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Invalid amount: {value!r}")
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_lira(kurus: int) -> Decimal:
    return (Decimal(kurus) / 100).quantize(Decimal("0.01"))


# code -> (symbol, decimals, axis unit). Display only: amounts are never converted.
CURRENCIES: dict[str, tuple[str, int, str]] = {
    "TRY": (CURRENCY_SYMBOL, 2, "TL"),
    "EUR": ("€", 2, "EUR"),
    "USD": ("$", 2, "USD"),
    "GBP": ("£", 2, "GBP"),
    "JPY": ("¥", 0, "JPY"),
}
DEFAULT_CURRENCY = "TRY"


def currency_symbol(code: str) -> str:
    return CURRENCIES.get(code, CURRENCIES[DEFAULT_CURRENCY])[0]


def currency_decimals(code: str) -> int:
    return CURRENCIES.get(code, CURRENCIES[DEFAULT_CURRENCY])[1]


def currency_unit(code: str) -> str:
    return CURRENCIES.get(code, CURRENCIES[DEFAULT_CURRENCY])[2]


def round_to_currency(minor: int, code: str = DEFAULT_CURRENCY) -> int:
    """Round stored minor units (1/100) to what the currency can show: whole yen for JPY.

    Amounts are never converted, so ₺10.25 is still 1025 minor units in yen; this is only used
    to show it (``format_money``) and to pre-fill yen input fields with a whole number.
    """
    if currency_decimals(code) != 0:
        return int(minor)
    whole = (Decimal(int(minor)) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(whole) * 100


# lang -> (thousands separator, decimal separator, symbol after the number?)
NUMBER_STYLES: dict[str, tuple[str, str, bool]] = {
    "en": (",", ".", False),
    "ja": (",", ".", False),
    "tr": (".", ",", True),
    "de": (".", ",", True),
    "it": (".", ",", True),
    "es": (".", ",", True),
    "fr": (" ", ",", True),  # non-breaking space as thousands separator
}


def format_money(minor: int, code: str = DEFAULT_CURRENCY, lang: str = "en") -> str:
    """Format stored minor units (1/100) for a currency and language.

    en/ja: '₺1,234.56'  ·  tr/de/it/es: '1.234,56 ₺'  ·  fr: '1 234,56 €'  ·  JPY has no decimals.
    """
    symbol, decimals = currency_symbol(code), currency_decimals(code)
    thousands, decimal_mark, symbol_after = NUMBER_STYLES.get(lang, NUMBER_STYLES["en"])
    sign = "-" if minor < 0 else ""
    if decimals == 0:
        whole = abs(round_to_currency(minor, code)) // 100
        number = f"{whole:,}".replace(",", thousands)
    else:
        major, rest = divmod(abs(int(minor)), 100)
        number = f"{major:,}".replace(",", thousands) + f"{decimal_mark}{rest:02d}"
    if symbol_after:
        return f"{sign}{number} {symbol}"
    return f"{sign}{symbol}{number}"


def number_separators(lang: str) -> str:
    """Plotly ``separators`` value (decimal mark, then thousands separator) for ``lang``."""
    thousands, decimal_mark, _ = NUMBER_STYLES.get(lang, NUMBER_STYLES["en"])
    return decimal_mark + thousands


def symbol_after_number(lang: str) -> bool:
    return NUMBER_STYLES.get(lang, NUMBER_STYLES["en"])[2]


def format_try(kurus: int) -> str:
    """Format kuruş as e.g. '₺1,234.56' (negative: '-₺12.00')."""
    return format_money(kurus, "TRY")


_AMOUNT_RE = re.compile(r"^\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d{1,2})?$|^\d+(?:[.,]\d{1,2})?$")


def parse_amount_text(text: str) -> int | None:
    """Parse a human/receipt amount string into kuruş.

    Accepts Turkish ('1.234,56', '12,50') and English ('1,234.56', '12.50') styles,
    optional currency marks ('₺', 'TL', '*'). Returns None if it is not an amount.
    """
    if text is None:
        return None
    cleaned = text.strip().upper()
    for token in (CURRENCY_SYMBOL, "TL", "TRY", "*", "#"):
        cleaned = cleaned.replace(token, "")
    cleaned = cleaned.strip()
    if not cleaned or not _AMOUNT_RE.match(cleaned):
        return None
    cleaned = cleaned.replace(" ", "")
    last_sep = max(cleaned.rfind(","), cleaned.rfind("."))
    if last_sep != -1 and len(cleaned) - last_sep - 1 in (1, 2):
        integer_part = re.sub(r"[.,]", "", cleaned[:last_sep])
        fraction = cleaned[last_sep + 1 :].ljust(2, "0")
    else:
        integer_part = re.sub(r"[.,]", "", cleaned)
        fraction = "00"
    if not integer_part:
        integer_part = "0"
    return int(integer_part) * 100 + int(fraction)
