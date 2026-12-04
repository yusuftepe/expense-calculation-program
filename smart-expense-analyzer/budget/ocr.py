"""Receipt OCR for the app, built on the team's OCR/ML pipeline (budget/ocr_ml).

Pipeline (all local, nothing leaves the computer):
    image_processor.preprocess_image  -> crop / deskew / filter variants, best reading selected
    receipt_ocr.extract_text          -> RapidOCR (default) or Tesseract, personal data masked
    receipt_parser.parse_receipt      -> merchant, date, total, items (Turkish ÖKC receipts)
    receipt_validator.validate_receipt-> consistency check
    categorizer_ml.predict_category   -> category suggestion from product names

This module keeps the small interface the pages use (ParsedReceipt, read_receipt, ...), so the
Streamlit pages did not need to change. The stored receipt photo is NOT modified: masking of
personal data is applied to the recognised text only.
"""

from __future__ import annotations

import datetime
import os
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from budget.config import tessdata_dir
from budget.money import to_kurus

_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")

# Team categorizer (Turkish names) -> category keys stored in the database.
TEAM_CATEGORY_TO_KEY: dict[str, str] = {
    "Gıda": "Food",
    "İçecek": "Beverages",
    "Temizlik": "Cleaning",
    "Kişisel Bakım": "Personal Care",
    "Sağlık": "Health",
    "Ulaşım": "Transportation",
    "Restoran & Kafe": "Restaurant & Cafe",
    "Giyim": "Clothing",
    "Elektronik": "Electronics",
    "Ev & Yaşam": "Home & Living",
    "Evcil Hayvan": "Pets",
    "Tütün": "Tobacco",
    "Kırtasiye": "Stationery",
}


class OcrUnavailableError(RuntimeError):
    """No OCR engine (RapidOCR or Tesseract) is available."""


class OcrError(RuntimeError):
    """The image is unreadable or the OCR engine failed."""


@dataclass
class ParsedItem:
    name: str
    amount_kurus: int


@dataclass
class ParsedReceipt:
    merchant: str | None = None
    date: datetime.date | None = None
    total_kurus: int | None = None
    items: list[ParsedItem] = field(default_factory=list)
    raw_text: str = ""
    suggested_category: str | None = None  # one of config.CATEGORIES, or None


# --------------------------------------------------------------------------- engines


def tesseract_cmd() -> str | None:
    """Locate the tesseract executable, or None if it is not installed."""
    env = os.environ.get("TESSERACT_CMD")
    if env and Path(env).is_file():
        return env
    found = shutil.which("tesseract")
    if found:
        return found
    if _WINDOWS_TESSERACT.is_file():
        return str(_WINDOWS_TESSERACT)
    return None


def _ascii_path(path: Path) -> str:
    """On Windows, the 8.3 short form of a path with non-ASCII letters (e.g. 'Masaüstü').

    Tesseract echoes the language folder in its output in the console code page, which
    pytesseract then fails to decode as UTF-8; an ASCII-only path avoids that.
    """
    text = str(path)
    if text.isascii() or os.name != "nt":
        return text
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.kernel32.GetShortPathNameW(text, buffer, len(buffer)) and buffer.value.isascii():
        return buffer.value
    return text


def _configure_tesseract_env() -> None:
    """Point the team's Tesseract fallback at our tesseract.exe and the project's language data."""
    cmd = tesseract_cmd()
    if cmd:
        os.environ.setdefault("TESSERACT_CMD", cmd)
    folder = tessdata_dir()
    if (folder / "tur.traineddata").is_file():
        os.environ.setdefault("TESSDATA_PREFIX", _ascii_path(folder))


def ocr_available() -> bool:
    """True if RapidOCR (default engine) or Tesseract (fallback) can be used."""
    from budget.ocr_ml.receipt_ocr import rapidocr_available

    return rapidocr_available() or tesseract_cmd() is not None


def _decode(image_bytes: bytes):
    import cv2
    import numpy as np

    try:
        image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    except Exception as exc:  # noqa: BLE001 - any decode failure is an OcrError
        raise OcrError(f"Could not read the image: {exc}") from exc
    if image is None or image.size == 0:
        raise OcrError("Could not read the image.")
    return image


def _ocr_lines(image_bytes: bytes) -> list[dict]:
    """Run the team pipeline up to masked OCR lines: [{"line_no", "text", "confidence"}]."""
    if not ocr_available():
        raise OcrUnavailableError("No OCR engine is installed.")
    _configure_tesseract_env()
    from budget.ocr_ml import image_processor, receipt_ocr
    from budget.ocr_ml.errors import AppBaseError

    image = _decode(image_bytes)
    try:
        prepared = image_processor.preprocess_image(image)  # array input: file is not rewritten
        return receipt_ocr.extract_text(prepared)
    except AppBaseError as exc:
        raise OcrError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - engine/runtime failures
        raise OcrError(f"OCR failed: {exc}") from exc


def run_ocr(image_bytes: bytes) -> str:
    """Recognised receipt text (personal data masked), one line per receipt line."""
    return "\n".join(line["text"] for line in _ocr_lines(image_bytes))


# --------------------------------------------------------------------------- parsing


def _kurus(value) -> int | None:
    try:
        amount = to_kurus(Decimal(str(value)))
    except (ValueError, TypeError):
        return None
    return amount if amount > 0 else None


def suggest_category(items: list[ParsedItem]) -> str | None:
    """Category of the products the most money went on (team categorizer), as a category key."""
    from budget.ocr_ml.categorizer_ml import predict_category

    totals: dict[str, int] = defaultdict(int)
    for item in items:
        key = TEAM_CATEGORY_TO_KEY.get(predict_category(item.name))
        if key:
            totals[key] += item.amount_kurus
    if not totals:
        return None
    return max(totals.items(), key=lambda kv: kv[1])[0]


def _from_team_result(data: dict, raw_text: str) -> ParsedReceipt:
    from budget.ocr_ml.receipt_parser import UNKNOWN_MERCHANT

    receipt = ParsedReceipt(raw_text=raw_text)
    merchant = str(data.get("merchant") or "").strip()
    if merchant and merchant != UNKNOWN_MERCHANT:
        receipt.merchant = merchant
    if data.get("date_found", True) and data.get("date"):
        try:
            receipt.date = datetime.date.fromisoformat(str(data["date"]))
        except ValueError:
            receipt.date = None
    receipt.total_kurus = _kurus(data.get("total"))
    for item in data.get("items") or []:
        name = str(item.get("name") or item.get("product_name") or "").strip()
        amount = _kurus(item.get("total_price"))
        if name and amount:
            receipt.items.append(ParsedItem(name=name, amount_kurus=amount))
    receipt.suggested_category = suggest_category(receipt.items)
    return receipt


def _parse_lines(lines, raw_text: str) -> ParsedReceipt:
    from budget.ocr_ml.errors import AppBaseError
    from budget.ocr_ml.receipt_parser import parse_receipt as team_parse
    from budget.ocr_ml.receipt_validator import validate_receipt

    try:
        data = team_parse(lines)
        checked = validate_receipt(data)
        if isinstance(checked, dict) and isinstance(checked.get("data"), dict):
            data = {**data, **checked["data"]}
    except AppBaseError:
        return ParsedReceipt(raw_text=raw_text)
    except Exception:  # noqa: BLE001 - garbage in, empty-ish result out
        return ParsedReceipt(raw_text=raw_text)
    return _from_team_result(data, raw_text)


def parse_receipt(text: str) -> ParsedReceipt:
    """Extract merchant, date, total, items and a category suggestion from receipt text."""
    raw = text if isinstance(text, str) else ""
    if not raw.strip():
        return ParsedReceipt(raw_text=raw)
    return _parse_lines(raw, raw)


def read_receipt(image_bytes: bytes) -> ParsedReceipt:
    """OCR + parse one receipt photo. Raises OcrUnavailableError / OcrError."""
    lines = _ocr_lines(image_bytes)
    raw_text = "\n".join(line["text"] for line in lines)
    return _parse_lines(lines, raw_text)
