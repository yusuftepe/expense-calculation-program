"""Date/time helpers, all evaluated in Europe/Istanbul."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta

from budget.config import DATE_FORMAT, TIMEZONE


def now_istanbul() -> datetime:
    """Current Istanbul time. BUDGET_NOW (ISO datetime) overrides it for testing."""
    override = os.environ.get("BUDGET_NOW")
    if override:
        dt = datetime.fromisoformat(override)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=TIMEZONE)
        return dt.astimezone(TIMEZONE)
    return datetime.now(TIMEZONE)


def today_istanbul() -> date:
    return now_istanbul().date()


def greeting_key(dt: datetime) -> str:
    """Translation key of the greeting for the Istanbul local hour of ``dt``."""
    if dt.tzinfo:
        dt = dt.astimezone(TIMEZONE)
    hour = dt.hour
    if 6 <= hour < 12:
        return "greeting_morning"
    if 12 <= hour < 18:
        return "greeting_afternoon"
    if 18 <= hour < 23:
        return "greeting_evening"
    return "greeting_night"


def greeting(dt: datetime) -> str:
    """English greeting for the Istanbul local hour of ``dt``."""
    from budget.i18n import translate

    return translate("en", greeting_key(dt))


def format_date(value: date) -> str:
    return value.strftime(DATE_FORMAT)


def parse_date(text: str) -> date | None:
    """Parse DD.MM.YYYY strictly; returns None for anything invalid."""
    if not text:
        return None
    text = text.strip()
    parts = text.split(".")
    if len(parts) != 3 or len(parts[0]) != 2 or len(parts[1]) != 2 or len(parts[2]) != 4:
        return None
    try:
        return datetime.strptime(text, DATE_FORMAT).date()
    except ValueError:
        return None


def month_bounds(day: date) -> tuple[date, date]:
    """First day of ``day``'s month and first day of the next month (exclusive end)."""
    start = day.replace(day=1)
    # Ayın ilk gününden 32 gün ilerleyince sonraki aya geçilir.
    next_month = start + timedelta(days=32)
    end = next_month.replace(day=1)
    return start, end


def format_month(value: date) -> str:
    """Month label, e.g. '12.2026' (MM.YYYY, consistent with DD.MM.YYYY)."""
    return value.strftime("%m.%Y")
