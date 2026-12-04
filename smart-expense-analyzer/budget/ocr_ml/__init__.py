"""OCR/ML package written by the project team (originally in expense-calculation-program/ocr_ml).

Ported into Smart Expense Analyzer with only import changes: ``backend.schemas`` -> ``budget.ocr_ml.errors``
and ``ocr_ml`` -> ``budget.ocr_ml``. The pipeline: image_processor -> receipt_reader / receipt_ocr
-> pii_redactor -> receipt_parser -> receipt_validator -> categorizer_ml.
"""
