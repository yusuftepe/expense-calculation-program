"""Ana sayfadaki döviz kurları."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from budget.scraper import ExchangeRateScraper

# Tüm oturumlar aynı kur önbelleğini kullanır.
rates_scraper = ExchangeRateScraper(timeout_seconds=10.0)

SHOWN_CURRENCIES: tuple[str, ...] = ("USD", "EUR", "GBP")


def exchange_rates() -> dict[str, Any]:
    return rates_scraper.get_latest_rates()


def format_updated_at(value: str) -> str:
    try:
        updated_at = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        return updated_at.strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return str(value or "")
