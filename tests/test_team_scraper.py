"""Exchange rates from the team's TCMB scraper (budget/scraper.py), shown on Overview.

The first test is ported from the team's tests/test_backend.py. No test goes online: the
shared fixture makes urlopen fail, and the tests here hand it a fake TCMB response.
"""

from __future__ import annotations

import io

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config, rates, scraper
from budget.scraper import FALLBACK_EXCHANGE_RATES, ExchangeRateScraper

APP = str(config.PROJECT_ROOT / "app.py")

TCMB_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<Tarih_Date Tarih="04.12.2026" Date="12/04/2026">
    <Currency CrossOrder="0" Kod="USD" CurrencyCode="USD"><Unit>1</Unit>
        <ForexBuying>50.7999</ForexBuying><ForexSelling>50.8999</ForexSelling></Currency>
    <Currency CrossOrder="9" Kod="EUR" CurrencyCode="EUR"><Unit>1</Unit>
        <ForexSelling>54.9838</ForexSelling></Currency>
    <Currency CrossOrder="10" Kod="GBP" CurrencyCode="GBP"><Unit>1</Unit>
        <ForexSelling>65.9496</ForexSelling></Currency>
    <Currency CrossOrder="1" Kod="CHF" CurrencyCode="CHF"><Unit>1</Unit>
        <ForexSelling>57.1</ForexSelling></Currency>
</Tarih_Date>"""


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def online(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append((request.full_url, timeout))
        return _FakeResponse(TCMB_XML)

    monkeypatch.setattr(scraper.urllib.request, "urlopen", fake_urlopen)
    return calls


# ---------------------------------------------------------------- team's scraper


def test_scraper_xml_parsing_and_currency_conversion() -> None:
    """TCMB XML verisi doğru ayrıştırılmalı ve kur dönüşümleri çalışmalı. (team test)"""
    xml_data = """<?xml version="1.0" encoding="UTF-8"?>
    <Tarih_Date>
        <Currency CurrencyCode="USD"><ForexSelling>35.0000</ForexSelling></Currency>
        <Currency CurrencyCode="EUR"><ForexSelling>38.5000</ForexSelling></Currency>
    </Tarih_Date>"""
    parsed = ExchangeRateScraper.parse_tcmb_xml(xml_data)
    assert parsed["USD"] == 35.0
    assert parsed["EUR"] == 38.5


def test_parse_keeps_only_usd_eur_gbp():
    assert ExchangeRateScraper.parse_tcmb_xml(TCMB_XML) == {
        "TRY": 1.0, "USD": 50.8999, "EUR": 54.9838, "GBP": 65.9496,
    }


def test_live_rates_from_tcmb(online):
    result = ExchangeRateScraper(timeout_seconds=10.0).get_latest_rates()
    assert result["source"] == "TCMB"
    assert result["rates"]["USD"] == 50.8999
    assert online == [("https://www.tcmb.gov.tr/kurlar/today.xml", 10.0)]


def test_rates_are_cached_for_an_hour(online):
    s = ExchangeRateScraper()
    s.get_latest_rates()
    s.get_latest_rates()
    assert len(online) == 1
    s.get_latest_rates(force_refresh=True)
    assert len(online) == 2


def test_offline_falls_back_to_builtin_rates():
    result = ExchangeRateScraper().get_latest_rates()  # urlopen fails in tests
    assert result["source"] == "fallback"
    assert result["rates"] == FALLBACK_EXCHANGE_RATES


def test_conversion_helpers(online):
    s = ExchangeRateScraper()
    assert s.convert_to_try(10, "USD") == 509.0
    assert s.convert_from_try(509.0, "USD") == 10.0
    assert s.convert_to_try(10, "TRY") == 10.0


def test_app_uses_a_longer_timeout_than_the_default():
    assert rates.rates_scraper.timeout_seconds == 10.0
    assert rates.format_updated_at("2026-12-04 21:29:57") == "04.12.2026 21:29"


# ---------------------------------------------------------------- Overview page


def run_overview(lang: str = "en") -> AppTest:
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["lang"] = lang
    at.run()
    assert not at.exception, at.exception
    return at


def texts(at: AppTest) -> str:
    return "\n".join([m.value for m in at.markdown] + [c.value for c in at.caption]
                     + [str(s.value) for s in at.subheader])


def test_overview_shows_tcmb_rates_to_visitors(online, monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-04T10:00:00+03:00")
    page = texts(run_overview("tr"))
    assert "Döviz kurları" in page
    assert "Kaynak: Türkiye Cumhuriyet Merkez Bankası (TCMB)" in page
    assert "1 USD" in page and "50,90 ₺" in page
    assert "1 EUR" in page and "54,98 ₺" in page
    assert "1 GBP" in page and "65,95 ₺" in page


def test_overview_says_when_fallback_rates_are_shown():
    page = texts(run_overview("en"))
    assert "Exchange rates" in page
    assert "fallback rates are shown" in page
    assert "₺34.50" in page  # the team's built-in USD rate


def test_display_uses_tcmb_selling_rate(online, conn, alice):
    from datetime import date

    from budget import repository as repo

    repo.add_expense(conn, alice.id, date(2026, 12, 4), "Shop", "Food", 10000)
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["cur"] = "USD"
    at.session_state["user"] = alice
    at.run()
    assert "$1.96" in texts(at)  # 100 TRY / 50.8999


def test_jpy_rates_are_per_single_yen():
    xml = '<Tarih_Date><Currency CurrencyCode="JPY"><Unit>100</Unit><ForexSelling>25.50</ForexSelling></Currency></Tarih_Date>'
    assert ExchangeRateScraper.parse_tcmb_xml(xml)["JPY"] == 0.255
