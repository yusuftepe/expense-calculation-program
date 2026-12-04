"""Error classes and constants the OCR/ML modules expect (from the team's backend/schemas.py)."""

from __future__ import annotations

from typing import Optional

# Fallback category returned by the categorizer/validator when nothing matches.
DEFAULT_CATEGORY: str = "Diğer"


class AppBaseError(Exception):
    """Uygulama genelindeki tüm özel hatalar için temel sınıf."""

    def __init__(self, message: str, details: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class ImageProcessingError(AppBaseError):
    """Fiş fotoğrafı okunamadığında, bozuk olduğunda veya işlenemediğinde fırlatılır."""


class OCRProcessingError(AppBaseError):
    """OCR motoru görselden metin çıkaramadığında fırlatılır."""
