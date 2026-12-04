"""Exchange rates shown on the Overview page, from the team's TCMB scraper (budget/scraper.py).

As in the team's project, the rates are only displayed; amounts in the app are not converted.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from budget.scraper import ExchangeRateScraper

# TCMB answers in about 3.5 s from here, so the team's 3 s default timeout would always fall
# back to the built-in rates; the class's own timeout parameter is raised instead.
# One shared instance keeps the team's 1-hour cache for every visitor.
rates_scraper = ExchangeRateScraper(timeout_seconds=10.0)

SHOWN_CURRENCIES: tuple[str, ...] = ("USD", "EUR", "GBP")


def exchange_rates() -> dict[str, Any]:
    """{'base_currency', 'rates', 'source': 'TCMB' | 'fallback', 'updated_at'} (cached 1 hour)."""
    return rates_scraper.get_latest_rates()


def format_updated_at(value: str) -> str:
    """'2026-12-04 21:29:57' -> '04.12.2026 21:29'."""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return str(value or "")
