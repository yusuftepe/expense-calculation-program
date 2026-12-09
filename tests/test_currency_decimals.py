"""Regression tests: kuruş/cent amounts in every currency, whole numbers in yen.

Bug: after JPY was added, amount handling only changed the input step/format and rounded yen in
the display. A fractional yen amount (125.6) was stored as 125.60 and shown as ¥126, and a value
typed before switching TRY -> JPY stayed in the same field with its kuruş hidden. The selected
currency (not the interface language) now decides the decimals, and the stored amounts (integer
minor units, 1/100, never converted) are unchanged.
"""

from __future__ import annotations

from datetime import date

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config, ocr
from budget import repository as repo
from budget.auth import register_user
from budget.db import connect
from budget.entry import ITEM_AMOUNT_COL, ITEM_NAME_COL, items_from_rows, resolve_total, to_minor
from budget.i18n import AppError, translate
from budget.money import format_money, round_to_currency
from budget.repository import ExpenseItem
from tests.receipt_factory import SAMPLE_RECEIPT_LINES, make_receipt_image

APP = str(config.PROJECT_ROOT / "app.py")
TODAY = date(2026, 12, 2)


# ---------------------------------------------------------------- helpers (no Streamlit)


@pytest.mark.parametrize("code", ["TRY", "EUR", "USD", "GBP"])
@pytest.mark.parametrize("value, minor", [(125.75, 12575), (0.01, 1), (10.25, 1025), (125, 12500)])
def test_two_decimal_currencies_keep_kurus(code, value, minor):
    assert to_minor(value, code) == minor


def test_yen_accepts_whole_numbers():
    assert to_minor(125, "JPY") == 12500
    assert to_minor(125.0, "JPY") == 12500


@pytest.mark.parametrize("value", [125.6, 0.5, 10.25, "125.01"])
def test_fractional_yen_is_refused_not_rounded(value):
    with pytest.raises(AppError) as info:
        to_minor(value, "JPY")
    assert info.value.key == "err_whole_amount"


def test_item_lines_and_total_follow_the_currency():
    rows = [{ITEM_NAME_COL: "Milk", ITEM_AMOUNT_COL: 10.25},
            {ITEM_NAME_COL: "Bread", ITEM_AMOUNT_COL: 5.50}]
    items = items_from_rows(rows, "TRY")
    assert items == [ExpenseItem("Milk", 1025), ExpenseItem("Bread", 550)]
    assert resolve_total(0.0, items, "TRY") == 1575  # 10,25 + 5,50 = 15,75
    assert format_money(1575, "TRY", "tr") == "15,75 ₺"

    with pytest.raises(AppError) as info:
        items_from_rows(rows, "JPY")
    assert info.value.key == "err_line_whole" and info.value.params["index"] == 1
    assert items_from_rows([{ITEM_NAME_COL: "Tea", ITEM_AMOUNT_COL: 125.0}], "JPY") == [
        ExpenseItem("Tea", 12500)]
    with pytest.raises(AppError):
        resolve_total(125.6, [], "JPY")


def test_round_to_currency_is_display_only_for_yen():
    assert round_to_currency(12560, "JPY") == 12600
    assert round_to_currency(12549, "JPY") == 12500
    assert round_to_currency(12575, "TRY") == 12575
    assert round_to_currency(-1250, "JPY") == -1300
    assert format_money(12500, "JPY") == "¥125"


def test_whole_number_message_is_translated():
    assert translate("tr", "err_whole_amount", currency="JPY") == (
        "JPY tutarları kuruşsuz, tam sayı olmalı (örneğin 125).")
    assert "JPY" in translate("ja", "err_whole_amount", currency="JPY")


# ---------------------------------------------------------------- in the app


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    st.cache_resource.clear()


@pytest.fixture
def db():
    conn = connect(config.db_path())
    yield conn
    conn.close()


@pytest.fixture
def user(db):
    return register_user(db, "deniz", "Deniz", "password-1", "password-1")


def run_app(user, lang=None, cur=None, page=None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if lang:
        at.query_params["lang"] = lang
    if cur:
        at.query_params["cur"] = cur
    at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for kind in ("success", "warning", "error", "info"):
        parts += [str(e.value) for e in getattr(at, kind)]
    return "\n".join(parts)


def field(at: AppTest, label: str):
    matches = [n for n in at.number_input if n.label == label]
    assert len(matches) == 1, [n.label for n in at.number_input]
    return matches[0]


def click(at: AppTest, label: str) -> AppTest:
    [b for b in at.button if b.label == label][0].click().run()
    assert not at.exception, at.exception
    return at


def add_income(at: AppTest, label: str, value: float, save: str = "Save income") -> AppTest:
    at.button(key="btn_income").click().run()
    field(at, label).set_value(value)
    return click(at, save)


def test_try_income_with_kurus_survives_a_refresh(db, user):
    at = add_income(run_app(user), "Amount (₺)", 125.75)
    assert "Income saved: ₺125.75" in texts(at)
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 12575
    # A browser refresh is a new session; the stored amount is still 125,75.
    assert "125,75 ₺" in texts(run_app(user, lang="tr"))  # "Total income" card


def test_smallest_kurus_amount_is_accepted(db, user):
    at = add_income(run_app(user), "Amount (₺)", 0.01)
    assert "Income saved: ₺0.01" in texts(at)
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 1


@pytest.mark.parametrize("code, symbol, shown", [("USD", "$", "$125.75"), ("EUR", "€", "€125.75")])
def test_usd_and_eur_keep_cents(db, user, code, symbol, shown):
    at = run_app(user, cur=code)
    at.button(key="btn_income").click().run()
    amount = field(at, f"Amount ({symbol})")
    assert amount.step == 0.01 and amount.format == "%.2f"
    amount.set_value(125.75)
    assert f"Income saved: {shown}" in texts(click(at, "Save income"))
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 12575


def test_two_kurus_expenses_add_up(db, user):
    at = run_app(user)
    for store, amount in (("Simit", 10.25), ("Su", 5.50)):
        at.button(key="btn_manual").click().run()
        [s for s in at.selectbox if s.label == "Category"][0].select("Food")
        [t for t in at.text_input if t.label == "Store / business name"][0].input(store)
        field(at, "Total amount (₺)").set_value(amount)
        click(at, "Save expense")
    assert sorted(e.amount_kurus for e in repo.list_expenses(db, user.id)) == [550, 1025]
    cards = " ".join(m.value for m in at.markdown if "bt-card" in m.value)
    assert "₺15.75" in cards  # today's and this month's spending


def test_yen_is_saved_and_shown_as_a_whole_number(db, user):
    at = add_income(run_app(user, cur="JPY"), "Amount (¥)", 125)
    assert "Income saved: ¥125" in texts(at)
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 12500


def test_fractional_yen_is_not_silently_rounded(db, user):
    at = add_income(run_app(user, cur="JPY"), "Amount (¥)", 125.6)
    assert "Amounts in JPY must be whole numbers" in texts(at)
    assert repo.list_incomes(db, user.id) == []

    at.button(key="btn_manual").click().run()
    [s for s in at.selectbox if s.label == "Category"][0].select("Food")
    [t for t in at.text_input if t.label == "Store / business name"][0].input("Konbini")
    field(at, "Total amount (¥)").set_value(99.5)
    assert "Amounts in JPY must be whole numbers" in texts(click(at, "Save expense"))
    assert repo.list_expenses(db, user.id) == []


def test_switching_jpy_to_try_brings_kurus_back(db, user):
    repo.add_expense(db, user.id, TODAY, "Old Shop", "Food", 1025)  # saved earlier in TL
    at = run_app(user, cur="JPY")
    at.button(key="btn_income").click().run()
    yen = field(at, "Amount (¥)")
    assert yen.step == 1.0 and yen.format == "%.0f"

    at.selectbox(key="currency_select").select("TRY").run()  # form stays open
    lira = field(at, "Amount (₺)")
    assert lira.step == 0.01 and lira.format == "%.2f"
    assert "₺10.25" in texts(at)  # the earlier TL record still has its kuruş
    lira.set_value(125.75)
    assert "Income saved: ₺125.75" in texts(click(at, "Save income"))
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 12575
    assert repo.list_expenses(db, user.id)[0].amount_kurus == 1025  # unchanged


def test_value_typed_in_try_does_not_hide_in_a_yen_field(db, user):
    at = run_app(user)
    at.button(key="btn_income").click().run()
    field(at, "Amount (₺)").set_value(125.75)
    at.selectbox(key="currency_select").select("JPY").run()
    assert field(at, "Amount (¥)").value == 0.0  # a fresh yen field, no hidden 125.75
    assert repo.list_incomes(db, user.id) == []


def test_decimals_follow_the_currency_not_the_language(db, user):
    at = run_app(user, lang="ja", cur="TRY")
    at.button(key="btn_income").click().run()
    amount = field(at, "金額（₺）")
    assert amount.step == 0.01 and amount.format == "%.2f"
    amount.set_value(125.75)
    click(at, "収入を保存")
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 12575

    at = run_app(user, lang="tr", cur="JPY")
    at.button(key="btn_income").click().run()
    amount = field(at, "Tutar (¥)")
    assert amount.step == 1.0 and amount.format == "%.0f"


def test_saving_untouched_budgets_in_yen_keeps_their_kurus(db, user):
    repo.set_budget(db, user.id, "Food", 2026, 12, 50050)  # ₺500.50, shown as ¥501 in yen
    at = run_app(user, cur="JPY", page="views/reports.py")
    click(at, "Save limits")
    assert "Budget limits saved." in texts(at)
    assert repo.list_budgets(db, user.id, 2026, 12) == {"Food": 50050}


@pytest.mark.skipif(not ocr.ocr_available(), reason="no OCR engine installed")
def test_ocr_total_is_prefilled_as_whole_yen(db, user):
    at = run_app(user, cur="JPY")
    at.button(key="btn_scan").click().run()
    token = at.session_state["_token_scan"]
    at.button_group(key=f"scan_{token}_source").set_value("Upload photo").run()
    at.file_uploader[0].upload("receipt.png", make_receipt_image(SAMPLE_RECEIPT_LINES),
                               "image/png").run()
    assert not at.exception, at.exception
    assert field(at, "Total amount (¥)").value == 207.0  # receipt says 207,15; field shows 207
    [s for s in at.selectbox if s.label == "Category"][0].select("Food")
    click(at, "Save expense")
    assert repo.list_expenses(db, user.id)[0].amount_kurus == 20700  # what was shown is saved
