"""Türkçe harf onarımı testleri (budget/ocr_ml/turkish_fix.py).

Örnekler gerçek bir kafe fişinin RapidOCR çıktısından alındı.
"""

from __future__ import annotations

import pytest

from budget.ocr_ml.turkish_fix import fix_turkish


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Sözlük: OCR'ın karıştırdığı harfler (S/Ş, I/İ/1, C/Ç/"(", O/Ü, G/Ğ)
        ("CAFFE NERO GIDA ORONLERI A.S.", "CAFFE NERO GIDA ÜRÜNLERİ A.Ş."),
        ("BOYÜKDERE CD.NORAMIN IS MERKEZI", "BÜYÜKDERE CD.NORAMIN İŞ MERKEZİ"),
        ("SISLI/1STANBUL", "ŞİŞLİ/İSTANBUL"),
        ("TARIH :11/11/2026", "TARİH :11/11/2026"),
        ("FIS NO 0013", "FİŞ NO 0013"),
        ("NAKIT *225,00", "NAKİT *225,00"),
        ("EKO NO:0004 Z NO:4110", "EKÜ NO:0004 Z NO:4110"),
        ("MALI DEGERI YOKTUR", "MALİ DEĞERİ YOKTUR"),
        ("YOÇURT *45,90", "YOĞURT *45,90"),
        ("SUT 1L *32,75", "SÜT 1L *32,75"),
        # Harf biçimi korunur: küçük harfli kelime küçük kalır
        ("Turk (ayi (Fry) 10 *75,00", "Türk Çayı (Fry) 10 *75,00"),
        # Ünlü uyumu: ince ünlüden sonraki I -> İ
        ("PEYNIRLI TOST 10 *150,00", "PEYNİRLİ TOST 10 *150,00"),
        ("FERIBOTU", "FERİBOTU"),
    ],
)
def test_fix_turkish_repairs_ocr_words(raw: str, expected: str) -> None:
    assert fix_turkish(raw) == expected


@pytest.mark.parametrize(
    "text",
    [
        "TOPLAM *225,00",
        "TOPKDV *20,45",
        "ŞEKER 1KG *8,50",  # "1KG" bir kelime değil, "İKG" olmamalı
        "MASLAK VD. 1960719372",
        "LIPTON ICE TEA 330ML",  # yabancı kelimeler sözlükte yok
        "KARTI",  # kalın ünlüden sonraki I doğru, dokunulmaz
        "KART NO: [KART]",
        "www.caffenero.com.tr",
        "",
    ],
)
def test_fix_turkish_leaves_correct_text_and_numbers(text: str) -> None:
    assert fix_turkish(text) == text
