"""The app-facing OCR interface (budget/ocr.py) built on the team's OCR/ML pipeline."""

import datetime

import pytest

from budget import config, ocr
from budget.ocr import (
    TEAM_CATEGORY_TO_KEY,
    OcrError,
    OcrUnavailableError,
    ParsedItem,
    ParsedReceipt,
    ocr_available,
    parse_receipt,
    read_receipt,
    suggest_category,
)
from tests.receipt_factory import SAMPLE_RECEIPT_LINES, make_receipt_image

TR_SAMPLE = "\n".join(SAMPLE_RECEIPT_LINES)


def test_turkish_sample_text():
    r = parse_receipt(TR_SAMPLE)
    assert r.merchant == "ORNEK MARKET A.S."
    assert r.date == datetime.date(2026, 11, 15)
    assert r.total_kurus == 20715
    assert [(i.name, i.amount_kurus) for i in r.items] == [
        ("EKMEK", 850),
        ("SUT 1L", 3275),
        ("DOMATES KG", 4590),
        ("PEYNIR", 12000),
    ]
    assert r.suggested_category == "Food"
    assert r.raw_text == TR_SAMPLE


def test_subtotal_and_vat_are_not_the_total():
    r = parse_receipt("MARKET\nEKMEK *100,00\nARA TOPLAM 100,00\nKDV *18,00\nTOPLAM 118,00\n")
    assert r.total_kurus == 11800
    assert all("KDV" not in i.name.upper() for i in r.items)


def test_unknown_date_is_left_empty():
    r = parse_receipt("MARKET\nTARIH: 31.02.2026\nEKMEK *10,00\nTOPLAM *10,00\n")
    assert r.date is None  # the parser would otherwise put today's date in


@pytest.mark.parametrize("text", ["", "   \n  ", "%%%%\n@@@@ ###", "hello world"])
def test_garbage_text_gives_empty_result(text):
    r = parse_receipt(text)
    assert isinstance(r, ParsedReceipt)
    assert r.total_kurus is None and r.items == [] and r.suggested_category is None


def test_category_mapping_covers_the_13_categories():
    assert set(TEAM_CATEGORY_TO_KEY.values()) == set(config.CATEGORIES)
    assert len(config.CATEGORIES) == 13


def test_suggestion_follows_the_money():
    items = [ParsedItem("EKMEK", 1000), ParsedItem("ŞAMPUAN", 9000), ParsedItem("SÜT", 500)]
    assert suggest_category(items) == "Personal Care"
    assert suggest_category([ParsedItem("XYZ 123", 500)]) is None
    assert suggest_category([]) is None


def test_non_image_bytes_raise_ocr_error():
    with pytest.raises(OcrError):
        read_receipt(b"definitely not an image")


def test_no_engine_raises_unavailable(monkeypatch):
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    with pytest.raises(OcrUnavailableError):
        read_receipt(make_receipt_image(SAMPLE_RECEIPT_LINES))


def test_tesseract_cmd_respects_env(monkeypatch, tmp_path):
    fake = tmp_path / "tesseract.exe"
    fake.write_text("x")
    monkeypatch.setenv("TESSERACT_CMD", str(fake))
    assert ocr.tesseract_cmd() == str(fake)
    monkeypatch.setenv("TESSERACT_CMD", str(tmp_path / "missing.exe"))
    assert ocr.tesseract_cmd() != str(tmp_path / "missing.exe")


@pytest.mark.skipif(not ocr_available(), reason="no OCR engine installed")
def test_end_to_end_synthetic_receipt():
    r = read_receipt(make_receipt_image(SAMPLE_RECEIPT_LINES))
    assert r.date == datetime.date(2026, 11, 15)
    assert r.total_kurus == 20715
    assert "MARKET" in (r.merchant or "")
    found = {(i.name, i.amount_kurus) for i in r.items}
    # OCR çıktısındaki Türkçe harfler onarılır: fişteki "SUT"/"PEYNIR" -> "SÜT"/"PEYNİR"
    expected = {("EKMEK", 850), ("SÜT 1L", 3275), ("DOMATES KG", 4590), ("PEYNİR", 12000)}
    assert len(found & expected) >= 3
    assert r.suggested_category == "Food"


@pytest.mark.skipif(not ocr_available(), reason="no OCR engine installed")
def test_card_number_is_masked_in_recognised_text():
    lines = ["ORNEK MARKET", "TARIH: 15.11.2026", "EKMEK *8,50", "TOPLAM *8,50",
             "KART NO: 5400 6112 3456 7890"]
    r = read_receipt(make_receipt_image(lines))
    assert "5400 6112 3456 7890" not in r.raw_text
    assert "34567890" not in r.raw_text.replace(" ", "")
