"""
Türkçe Harf Onarımı (turkish_fix.py).

RapidOCR'ın varsayılan modeli Çince/İngilizce eğitildiği için Türkçe harflerin nokta ve
çengellerini çoğu zaman kaybeder: "ÜRÜNLERİ" -> "ORONLERI", "FİŞ" -> "FIS",
"İSTANBUL" -> "1STANBUL", "Çay" -> "(ay". Bu modül OCR metnindeki kelimeleri iki adımda onarır:

    1. Sözlük: Fişlerde sık geçen kelimeler ve kategori anahtar kelimeleri, OCR'ın birbirine
       karıştırdığı harfler eşit sayılarak (S/Ş, I/İ/1, C/Ç/"(", G/Ğ, O/Ö/U/Ü) aranır.
       Eşleşme tek bir kelimeye çıkarsa o kelimenin Türkçe yazımı kullanılır.
    2. Ünlü uyumu: Sözlükte olmayan büyük harfli kelimelerde, ince ünlüden (E, İ, Ö, Ü)
       sonra gelen "I" harfi "İ" yapılır ("PEYNIRLI" -> "PEYNİRLİ", "MERKEZI" -> "MERKEZİ").

Yalnız karıştırılan harf grupları içinde değişiklik yapılır; rakamlar, tutarlar ve diğer
harfler olduğu gibi kalır. Kelimenin büyük/küçük harf biçimi korunur.
"""

from __future__ import annotations

import re
from functools import lru_cache

from budget.ocr_ml.text_utils import tr_lower, tr_upper

# OCR'ın birbirine karıştırdığı harfler aynı anahtara iner.
# Ğ hem "G" hem "Ç" okunabildiği için sözlükte iki anahtarla tutulur (bkz. _dictionary).
_CONFUSION_KEY = str.maketrans(
    {
        "Ç": "C", "(": "C",
        "Ş": "S",
        "Ğ": "G",
        "İ": "I", "1": "I",
        "Ö": "O", "Ü": "O", "U": "O",
    }
)
_TURKISH_ONLY = re.compile(r"[çğıöşüÇĞIİÖŞÜ]")

_FRONT_VOWELS = frozenset("EİÖÜ")
_BACK_VOWELS = frozenset("AIOU")

# Fişlerde sık geçen kelimeler (Türkçe büyük harfle). Kategori anahtar kelimeleri ayrıca eklenir.
RECEIPT_WORDS: tuple[str, ...] = (
    # Fiş yapısı
    "TARİH", "FİŞ", "FİŞİ", "FİŞİDİR", "NAKİT", "KREDİ", "KARTI", "BANKA", "İNDİRİM", "İNDİRİMİ",
    "İNDİRİMLER", "İADE", "İŞLEM", "İŞLEMİ", "TUTAR", "TUTARI", "ÖDEME", "ÖDENEN", "ÜSTÜ",
    "MALİ", "DEĞERİ", "BİLGİ", "SİCİL", "EKÜ", "VERGİ", "DAİRESİ", "MÜŞTERİ", "KASİYER",
    "SATIŞ", "MİKTAR", "BİRİM", "FİYAT", "FİYATI", "ÜRÜN", "ÜRÜNLER", "ÜRÜNLERİ", "TEŞEKKÜR",
    "TEŞEKKÜRLER", "EDERİZ", "GÜNLER", "BEKLERİZ", "İKRAM", "TOPLAM", "ÜCRET", "ÜCRETİ",
    # İşletme adları
    "ŞUBE", "ŞUBESİ", "MAĞAZA", "MAĞAZASI", "MAĞAZACILIK", "MARKET", "MARKETİ", "MARKETLERİ",
    "TİCARET", "SANAYİ", "SANAYİİ", "LİMİTED", "ŞİRKETİ", "GIDA", "İÇECEK", "İÇECEKLERİ",
    "HİZMET", "HİZMETLERİ", "TURİZM", "İNŞAAT", "PAZARLAMA", "DAĞITIM", "ÜRETİM", "BİRLEŞİK",
    "MAĞAZALAR", "MAĞAZALARI",
    # Adres
    "CADDESİ", "SOKAĞI", "MAHALLESİ", "BULVARI", "MERKEZİ", "DAİRE", "İSTANBUL", "İZMİR",
    "KOCAELİ", "ESKİŞEHİR", "ŞİŞLİ", "BEŞİKTAŞ", "KADIKÖY", "ÜSKÜDAR", "BEYOĞLU", "BAKIRKÖY",
    "ÇANKAYA", "ATAŞEHİR", "ÜMRANİYE", "BÜYÜKDERE", "MECİDİYEKÖY", "FERİBOTU", "KÖYÜ",
    # Ürünler (kategori listesinde olmayan sık kelimeler)
    "TÜRK", "ÇAYI", "KAHVESİ", "SİMİT", "PEYNİRLİ", "SÜTLÜ", "ÇİKOLATALI", "KÜÇÜK", "BÜYÜK",
    "POŞET", "POŞETİ", "ŞİŞE", "TAVUKLU", "KÖFTELİ", "KAŞARLI", "SUCUKLU", "KARIŞIK", "İÇİ",
    # Kişisel veri etiketleri
    "SAHİBİ",
)

# Kendi başına iki harfli olduğundan yalnız bu bağlamda düzeltilir: "IS MERKEZI" -> "İŞ MERKEZİ"
_IS_MERKEZ = re.compile(r"(?<![^\W\d_])[I1İ][SŞ](?=\s+MERKEZ)")
# Şirket türü: "A.S." -> "A.Ş."
_ANONIM_SIRKET = re.compile(r"(?<![^\W\d_])A\.\s?[SŞ]\.?(?![^\W\d_])")

# Aday kelime: harflerden oluşur; başta "(" (Ç) ve harflerin arasında "1" (İ) olabilir
_TOKEN = re.compile(r"(?<![^\W\d_])\(?(?:[^\W\d_]|1(?=[^\W\d_]))+(?![\d])")


def _key(word: str) -> str:
    return tr_upper(word).translate(_CONFUSION_KEY)


@lru_cache(maxsize=1)
def _dictionary() -> dict[str, str]:
    """Anahtar -> Türkçe yazım. Aynı anahtara birden çok kelime düşerse o anahtar kullanılmaz."""
    from budget.ocr_ml.categorizer_ml import CATEGORY_KEYWORDS

    words = set(RECEIPT_WORDS)
    for keywords in CATEGORY_KEYWORDS.values():
        for phrase in keywords:
            # Yalnız Türkçe harf içerenler: "ice tea", "sprite" gibi yabancı kelimeler "İCE" olmasın.
            # Türkçe harfsiz kelimelerdeki I/İ ayrımını ünlü uyumu kuralı yapar.
            words.update(tr_upper(part) for part in phrase.split() if _TURKISH_ONLY.search(part))
    table: dict[str, set[str]] = {}
    for word in words:
        if len(word) >= 3 and word.isalpha():
            for variant in _g_variants(word):
                table.setdefault(_key(variant), set()).add(word)
    return {key: next(iter(found)) for key, found in table.items() if len(found) == 1}


def _g_variants(word: str) -> list[str]:
    """Ğ'nin OCR'da "G" ya da "Ç" okunduğu yazımlar: "YOĞURT" -> ["YOĞURT", "YOÇURT"]."""
    variants = [""]
    for ch in word:
        variants = [v + alt for v in variants for alt in (("Ğ", "Ç") if ch == "Ğ" else (ch,))]
    return variants


def _apply_case(source: str, target: str) -> str:
    """target'ı source'un harf biçimine uydurur ("Turk" + "TÜRK" -> "Türk")."""
    out = []
    for src, tgt in zip(source, target):
        out.append(tr_lower(tgt) if src.isalpha() and src == tr_lower(src) and src != tr_upper(src) else tgt)
    return "".join(out)


def _harmonize(word: str) -> str:
    """Büyük harfli kelimede ince ünlüden sonra gelen I'yı İ yapar."""
    out = []
    front: bool | None = None
    for ch in word:
        if ch == "I" and front:
            ch = "İ"
        if ch in _FRONT_VOWELS:
            front = True
        elif ch in _BACK_VOWELS:
            front = False
        out.append(ch)
    return "".join(out)


def _fix_token(token: str) -> str:
    letters = sum(ch.isalpha() for ch in token)
    if letters < 3:
        return token
    found = _dictionary().get(_key(token))
    if found is not None and len(found) == len(token):
        return _apply_case(token, found)
    if token.isalpha() and token == tr_upper(token) and "I" in token:
        return _harmonize(token)
    return token


def fix_turkish(text: str) -> str:
    """OCR metnindeki kelimelerin Türkçe harflerini onarır; rakam ve tutarlara dokunmaz."""
    if not text:
        return text
    text = _IS_MERKEZ.sub("İŞ", text)
    text = _ANONIM_SIRKET.sub("A.Ş.", text)
    return _TOKEN.sub(lambda match: _fix_token(match.group(0)), text)
