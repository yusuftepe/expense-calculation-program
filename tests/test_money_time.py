from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from budget.config import TIMEZONE
from budget.money import format_try, parse_amount_text, to_kurus, to_lira
from budget.timeutil import (
    format_date,
    format_month,
    greeting,
    month_bounds,
    now_istanbul,
    parse_date,
    today_istanbul,
)


# ---------------------------------------------------------------- money


@pytest.mark.parametrize(
    "value, expected",
    [(12.5, 1250), ("0.1", 10), (0.29, 29), (1.005, 101), (0, 0), (Decimal("99.99"), 9999)],
)
def test_to_kurus(value, expected):
    assert to_kurus(value) == expected


def test_kurus_sums_are_exact():
    assert to_kurus(0.1) + to_kurus(0.2) == 30
    assert format_try(to_kurus(0.1) + to_kurus(0.2)) == "₺0.30"


@pytest.mark.parametrize("bad", ["abc", "", "nan", "inf"])
def test_to_kurus_rejects_invalid(bad):
    with pytest.raises(ValueError):
        to_kurus(bad)


@pytest.mark.parametrize(
    "kurus, text",
    [(0, "₺0.00"), (5, "₺0.05"), (123456, "₺1,234.56"), (-1200, "-₺12.00"), (100000000, "₺1,000,000.00")],
)
def test_format_try(kurus, text):
    assert format_try(kurus) == text


def test_to_lira():
    assert to_lira(1234) == Decimal("12.34")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1.234,56", 123456),
        ("1,234.56", 123456),
        ("12,50", 1250),
        ("*12,50", 1250),
        ("12.50 TL", 1250),
        ("₺7", 700),
        ("207,15", 20715),
        ("0,5", 50),
        ("hello", None),
        ("", None),
        ("12:30", None),
    ],
)
def test_parse_amount_text(text, expected):
    assert parse_amount_text(text) == expected


# ---------------------------------------------------------------- time


@pytest.mark.parametrize(
    "hour, minute, text",
    [
        (6, 0, "Good morning"),
        (11, 59, "Good morning"),
        (12, 0, "Good afternoon"),
        (17, 59, "Good afternoon"),
        (18, 0, "Good evening"),
        (22, 59, "Good evening"),
        (23, 0, "Good night"),
        (0, 0, "Good night"),
        (5, 59, "Good night"),
    ],
)
def test_greeting_boundaries(hour, minute, text):
    assert greeting(datetime(2026, 12, 2, hour, minute, tzinfo=TIMEZONE)) == text


def test_greeting_converts_utc_to_istanbul():
    # 03:30 UTC == 06:30 Istanbul (UTC+3)
    assert greeting(datetime(2026, 12, 2, 3, 30, tzinfo=timezone.utc)) == "Good morning"


def test_now_override_and_istanbul_day_change(monkeypatch):
    # 21:30 UTC on 31 Dec is already 00:30 on 1 Jan in Istanbul
    monkeypatch.setenv("BUDGET_NOW", "2026-12-31T21:30:00+00:00")
    assert now_istanbul().hour == 0
    assert today_istanbul() == date(2027, 1, 1)
    monkeypatch.setenv("BUDGET_NOW", "2026-12-31T20:59:00+00:00")
    assert today_istanbul() == date(2026, 12, 31)


def test_now_default_is_istanbul():
    assert now_istanbul().utcoffset().total_seconds() == 3 * 3600


@pytest.mark.parametrize(
    "text, expected",
    [
        ("15.11.2026", date(2026, 11, 15)),
        ("29.02.2028", date(2028, 2, 29)),
        (" 01.01.2027 ", date(2027, 1, 1)),
        ("31.02.2026", None),
        ("2026-11-15", None),
        ("5.11.2026", None),
        ("15/11/2026", None),
        ("", None),
        ("abc", None),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text) == expected


def test_format_date_and_month():
    assert format_date(date(2026, 3, 7)) == "07.03.2026"
    assert format_month(date(2026, 3, 1)) == "03.2026"


@pytest.mark.parametrize(
    "day, start, end",
    [
        (date(2026, 12, 31), date(2026, 12, 1), date(2027, 1, 1)),
        (date(2026, 2, 1), date(2026, 2, 1), date(2026, 3, 1)),
        (date(2028, 2, 29), date(2028, 2, 1), date(2028, 3, 1)),
    ],
)
def test_month_bounds(day, start, end):
    assert month_bounds(day) == (start, end)
