"""Application-wide settings. Paths can be overridden with environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent

TIMEZONE = ZoneInfo("Europe/Istanbul")
DATE_FORMAT = "%d.%m.%Y"  # DD.MM.YYYY
CURRENCY_SYMBOL = "₺"

# The team's 13 expense categories (keys stored in the database; shown translated).
CATEGORIES: tuple[str, ...] = (
    "Food",               # Gıda
    "Beverages",          # İçecek
    "Cleaning",           # Temizlik
    "Personal Care",      # Kişisel Bakım
    "Health",             # Sağlık
    "Transportation",     # Ulaşım
    "Restaurant & Cafe",  # Restoran & Kafe
    "Clothing",           # Giyim
    "Electronics",        # Elektronik
    "Home & Living",      # Ev & Yaşam
    "Pets",               # Evcil Hayvan
    "Tobacco",            # Tütün
    "Stationery",         # Kırtasiye
)

# Earlier 7-category keys -> new keys (used once to migrate existing databases).
LEGACY_CATEGORY_MAP: dict[str, str] = {
    "Food": "Food",
    "Cosmetics": "Personal Care",
    "Transportation": "Transportation",
    "Clothing": "Clothing",
    "Technology": "Electronics",
    "Bills": "Home & Living",
    "Other": "Home & Living",
}

MAX_AMOUNT_KURUS = 100_000_000_00  # ₺100,000,000.00 upper sanity limit
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def data_dir() -> Path:
    """Folder holding the SQLite database and receipt photos."""
    path = Path(os.environ.get("BUDGET_DATA_DIR", PROJECT_ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "budget.sqlite3"


def receipts_dir() -> Path:
    path = data_dir() / "receipts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def tessdata_dir() -> Path:
    return Path(os.environ.get("BUDGET_TESSDATA_DIR", PROJECT_ROOT / "tessdata"))


def admin_shortcut_enabled() -> bool:
    """The passwordless /admin testing shortcut is off unless BUDGET_ENABLE_ADMIN=1."""
    return os.environ.get("BUDGET_ENABLE_ADMIN") == "1"
