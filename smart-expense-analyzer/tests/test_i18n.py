"""Language and currency selection."""

from __future__ import annotations

import importlib
import string
from datetime import date

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config
from budget import repository as repo
from budget.auth import register_user
from budget.db import connect
from budget.i18n import EN, LANGUAGES, AppError, Msg, translate
from budget.money import CURRENCIES, format_money
from budget.repository import ExpenseItem

APP = str(config.PROJECT_ROOT / "app.py")
OTHER_LANGS = [code for code in LANGUAGES if code != "en"]
_fmt = string.Formatter()


def placeholders(text: str) -> list[str]:
    return sorted(name for _, name, _, _ in _fmt.parse(text) if name)


# ---------------------------------------------------------------- catalogs


def test_selector_offers_exactly_the_requested_languages_and_currencies():
    assert list(LANGUAGES) == ["en", "fr", "de", "ja", "it", "es", "tr"]
    assert set(CURRENCIES) == {"TRY", "EUR", "USD", "GBP", "JPY"}


@pytest.mark.parametrize("lang", OTHER_LANGS)
def test_every_language_has_every_key_with_same_placeholders(lang):
    strings = importlib.import_module(f"budget.locales.{lang}").STRINGS
    assert set(strings) == set(EN)
    for key, english in EN.items():
        assert placeholders(strings[key]) == placeholders(english), key
        assert strings[key].strip(), key


@pytest.mark.parametrize(
    "lang, key, expected",
    [
        ("tr", "nav_overview", "Genel"),
        ("de", "log_out", "Abmelden"),
        ("fr", "log_in", "Se connecter"),
        ("es", "cat_Food", "Alimentación"),
        ("it", "month_12", "Dicembre"),
        ("ja", "greeting_morning", "おはようございます"),
    ],
)
def test_sample_translations(lang, key, expected):
    assert translate(lang, key).casefold() == expected.casefold()


def test_unknown_language_falls_back_to_english():
    assert translate("xx", "nav_reports") == "Reports"


def test_nested_message_and_app_error():
    err = AppError("err_amount_positive", label=Msg("lbl_amount_for", {"name": "Milk"}))
    assert str(err) == "Amount for 'Milk' must be greater than ₺0.00."
    assert "Milk" in translate("de", err.key, zero=format_money(0, "EUR"), **err.params)
    assert "€0.00" in translate("de", err.key, zero=format_money(0, "EUR"), **err.params)


# ---------------------------------------------------------------- currency formatting


@pytest.mark.parametrize(
    "minor, code, text",
    [
        (123456, "TRY", "₺1,234.56"),
        (123456, "EUR", "€1,234.56"),
        (123456, "USD", "$1,234.56"),
        (123456, "GBP", "£1,234.56"),
        (123456, "JPY", "¥1,235"),
        (150000, "JPY", "¥1,500"),
        (-1200, "EUR", "-€12.00"),
        (0, "JPY", "¥0"),
    ],
)
def test_format_money(minor, code, text):
    assert format_money(minor, code) == text


@pytest.mark.parametrize(
    "lang, minor, code, text",
    [
        ("en", 4855000, "TRY", "₺48,550.00"),
        ("ja", 150000, "JPY", "¥1,500"),
        ("tr", 48550, "TRY", "485,50 ₺"),
        ("tr", 845000, "TRY", "8.450,00 ₺"),
        ("de", 123456, "EUR", "1.234,56 €"),
        ("it", -1200, "EUR", "-12,00 €"),
        ("es", 150000, "JPY", "1.500 ¥"),
        ("fr", 123456, "EUR", "1 234,56 €"),
        ("xx", 123456, "USD", "$1,234.56"),  # unknown language -> English style
    ],
)
def test_number_style_follows_language(lang, minor, code, text):
    assert format_money(minor, code, lang) == text


def test_turkish_page_shows_turkish_number_style(user):
    at = run_app(user, lang="tr")
    assert "123,45 ₺" in all_text(at) and "5.000,00 ₺" in all_text(at)


# ---------------------------------------------------------------- in the app


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    st.cache_resource.clear()


@pytest.fixture
def user():
    conn = connect(config.db_path())
    u = register_user(conn, "deniz", "Deniz", "password-1", "password-1")
    repo.add_income(conn, u.id, date(2026, 12, 1), 500000, "Salary")
    repo.add_expense(conn, u.id, date(2026, 12, 2), "Migros", "Food", 12345,
                     [ExpenseItem("Milk", 12345)])
    conn.close()
    return u


def run_app(user=None, lang=None, cur=None, page=None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if lang:
        at.query_params["lang"] = lang
    if cur:
        at.query_params["cur"] = cur
    if user is not None:
        at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def all_text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for kind in ("title", "subheader", "info", "success", "warning", "error"):
        parts += [str(e.value) for e in getattr(at, kind)]
    parts += [p.label for p in at.get("page_link")] + [b.label for b in at.button]
    return "\n".join(parts)


def test_defaults_are_english_and_lira_and_are_written_to_the_url(user):
    at = run_app(user)
    assert at.selectbox(key="lang_select").value == "en"
    assert at.selectbox(key="currency_select").value == "TRY"
    assert at.query_params["lang"] == ["en"] or at.query_params["lang"] == "en"
    assert "₺123.45" in all_text(at)


def test_switching_language_translates_the_page(user):
    at = run_app(user)
    at.selectbox(key="lang_select").select("tr").run()
    text = all_text(at)
    assert "Genel" in text and "Kategoriler" in text and "Çıkış Yap" in text
    assert "Günaydın, Deniz!" in text
    assert "Aralık 2026" in text  # month caption
    assert "Overview" not in [p.label for p in at.get("page_link")]


def test_switching_currency_changes_symbols_without_converting(user):
    at = run_app(user)
    at.selectbox(key="currency_select").select("EUR").run()
    text = all_text(at)
    # Exchange-rate cards are always quoted in lira (1 USD = ... ₺); every other amount uses €.
    without_rates = "\n".join(m.value for m in at.markdown if "bt-card rate" not in m.value)
    assert "€123.45" in text and "€5,000.00" in text and "₺" not in without_rates
    at.selectbox(key="currency_select").select("JPY").run()
    assert "¥123" in all_text(at)


def test_choice_survives_page_switch_and_logout(user):
    at = run_app(user)
    at.selectbox(key="lang_select").select("de").run()
    at.selectbox(key="currency_select").select("GBP").run()
    at.switch_page("views/categories.py").run()
    assert at.title[0].value == "Kategorien"
    assert at.dataframe[0].value.iloc[0, 2] == "123,45 £"  # German number style
    at.button(key="logout_btn").click().run()
    assert at.selectbox(key="lang_select").value == "de"
    assert at.selectbox(key="currency_select").value == "GBP"


def test_url_parameters_restore_the_choice_after_a_refresh(user):
    # A browser refresh starts a new session; the URL still carries ?lang=..&cur=..
    at = run_app(user, lang="ja", cur="JPY")
    assert at.selectbox(key="lang_select").value == "ja"
    assert at.selectbox(key="currency_select").value == "JPY"
    assert "おはようございます、Denizさん！" in all_text(at)


def test_invalid_url_parameters_fall_back_to_defaults():
    at = run_app(lang="xx", cur="ABC")
    assert at.selectbox(key="lang_select").value == "en"
    assert at.selectbox(key="currency_select").value == "TRY"


def test_validation_errors_are_translated(user):
    at = run_app(user, lang="fr", cur="EUR")
    at.button(key="btn_manual").click().run()
    [b for b in at.button if b.label == translate("fr", "save_expense")][0].click().run()
    assert translate("fr", "err_category_required") in [e.value for e in at.error]


def test_jpy_amount_inputs_have_no_decimals(user):
    at = run_app(user, cur="JPY")
    at.button(key="btn_income").click().run()
    field = [n for n in at.number_input if n.label == "Amount (¥)"][0]
    assert field.step == 1.0 and field.format == "%.0f"


PAGES = ["views/overview.py", "views/categories.py", "views/reports.py", "views/trend.py",
         "views/history.py", "views/login.py", "views/signup.py"]


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_every_page_renders_in_every_language(user, lang):
    for logged_in in (True, False):
        for page in PAGES:
            run_app(user if logged_in else None, lang=lang, cur="EUR", page=page)
