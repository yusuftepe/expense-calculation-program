"""End-to-end UI tests with Streamlit's AppTest (runs the real pages, temp database)."""

from __future__ import annotations

import io
import json
from datetime import date

from PIL import Image

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config, ocr
from budget import repository as repo
from budget.auth import register_user
from budget.db import connect
from budget.repository import ExpenseItem
from tests.receipt_factory import SAMPLE_RECEIPT_LINES, make_receipt_image

APP = str(config.PROJECT_ROOT / "app.py")
NOW = "2026-12-02T10:00:00+03:00"
TODAY = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def fresh_app_state(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", NOW)
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


@pytest.fixture
def db():
    conn = connect(config.db_path())
    yield conn
    conn.close()


def make_app(user=None, page: str | None = None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if user is not None:
        at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [m.value for m in at.caption]
    for kind in ("info", "success", "warning", "error", "subheader", "title"):
        parts += [str(e.value) for e in getattr(at, kind)]
    return "\n".join(parts)


def cards_html(at: AppTest) -> str:
    return " | ".join(m.value for m in at.markdown if "bt-card" in m.value and "<style>" not in m.value)


def to_jpeg(png: bytes) -> bytes:
    buf = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def button(at: AppTest, label: str):
    matches = [b for b in at.button if b.label == label]
    assert matches, f"no button {label!r}; have {[b.label for b in at.button]}"
    return matches[0]


def by_label(elements, label: str):
    matches = [e for e in elements if e.label == label]
    assert matches, f"no element {label!r}; have {[e.label for e in elements]}"
    return matches[0]


def frame(at: AppTest, index: int = 0):
    return at.dataframe[index].value


def segmented(at: AppTest, key: str):
    return at.button_group(key=key) if hasattr(at, "button_group") else at.get("button_group")


# ---------------------------------------------------------------- navigation & visitors


PAGES = [
    ("views/overview.py", "Add a new record"),
    ("views/categories.py", "Log in to see the expenses"),
    ("views/reports.py", "Log in to see your reports"),
    ("views/trend.py", "Log in to see how your spending"),
    ("views/history.py", "Log in to look up"),
    ("views/login.py", "Welcome back"),
    ("views/signup.py", "Create your account"),
]


@pytest.mark.parametrize("page, expected", PAGES)
def test_every_page_renders_for_visitors(page, expected):
    at = make_app(page=page)
    assert expected in texts(at)


def test_top_bar_links_and_auth_buttons_for_visitor():
    at = make_app()
    labels = [p.label for p in at.get("page_link")]
    for label in ["Overview", "Categories", "Reports", "Spending Trend", "Past Months",
                  "Sign Up", "Log In"]:
        assert label in labels
    assert "Log Out" not in [b.label for b in at.button]


def test_overview_is_default_and_shows_greeting():
    at = make_app()
    assert "Good morning!" in texts(at)
    assert "02.12.2026" in texts(at)
    assert "Log in to see today's spending." in texts(at)


@pytest.mark.parametrize(
    "now, greeting",
    [
        ("2026-12-02T08:59:00+00:00", "Good morning"),  # 11:59 Istanbul
        ("2026-12-02T09:00:00+00:00", "Good afternoon"),  # 12:00
        ("2026-12-02T15:00:00+00:00", "Good evening"),  # 18:00
        ("2026-12-02T20:00:00+00:00", "Good night"),  # 23:00
        ("2026-12-02T02:59:00+00:00", "Good night"),  # 05:59
    ],
)
def test_greeting_uses_istanbul_time(monkeypatch, now, greeting):
    monkeypatch.setenv("BUDGET_NOW", now)
    assert greeting in texts(make_app())


def test_visitor_clicking_scan_gets_login_prompt():
    at = make_app()
    at.button(key="btn_scan").click().run()
    assert "Log in or sign up to add records." in texts(at)
    assert not at.camera_input


# ---------------------------------------------------------------- auth flow


def test_signup_then_logout_then_login(db):
    at = make_app(page="views/signup.py")
    at.text_input(key="signup_name").input("Deniz")
    at.text_input(key="signup_username").input("deniz")
    at.text_input(key="signup_password").input("secret-pass1")
    at.text_input(key="signup_confirm").input("secret-pass1")
    button(at, "Sign Up").click().run()
    assert not at.exception
    assert at.session_state["user"].username == "deniz"
    assert "Deniz" in texts(at)
    assert "Log Out" in [b.label for b in at.button]

    at.button(key="logout_btn").click().run()
    assert "user" not in at.session_state
    assert "Log Out" not in [b.label for b in at.button]

    at.switch_page("views/login.py").run()
    at.text_input(key="login_username").input("deniz")
    at.text_input(key="login_password").input("wrong-pass")
    button(at, "Log In").click().run()
    assert "Incorrect username or password." in texts(at)
    at.text_input(key="login_password").input("secret-pass1")
    button(at, "Log In").click().run()
    assert at.session_state["user"].username == "deniz"


def test_signup_validation_errors():
    at = make_app(page="views/signup.py")
    at.text_input(key="signup_name").input("X")
    at.text_input(key="signup_username").input("xy")
    at.text_input(key="signup_password").input("12345678")
    at.text_input(key="signup_confirm").input("12345678")
    button(at, "Sign Up").click().run()
    assert "Username must be" in texts(at)
    assert "user" not in at.session_state


# ---------------------------------------------------------------- incomes & manual expenses


def test_add_income_and_manual_expense_update_totals(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = make_app(user)
    at.button(key="btn_income").click().run()
    by_label(at.number_input, "Amount (₺)").set_value(1500.10)
    by_label(at.text_input, "Description").input("Scholarship")
    button(at, "Save income").click().run()
    assert not at.exception
    assert "Income saved: ₺1,500.10" in texts(at)

    at.button(key="btn_manual").click().run()
    by_label(at.selectbox, "Category").select("Transportation")
    by_label(at.text_input, "Store / business name").input("Metro Istanbul")
    by_label(at.number_input, "Total amount (₺)").set_value(20.40)
    button(at, "Save expense").click().run()
    assert not at.exception
    page = texts(at)
    assert "Expense saved: Metro Istanbul · ₺20.40" in page
    assert "₺20.40" in page  # today + month expense
    assert "₺1,479.70" in page  # remaining balance = 1500.10 - 20.40

    assert [e.merchant for e in repo.list_expenses(db, user.id)] == ["Metro Istanbul"]
    assert repo.list_incomes(db, user.id)[0].amount_kurus == 150010


def test_manual_expense_validation_messages(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = make_app(user)
    at.button(key="btn_manual").click().run()
    button(at, "Save expense").click().run()
    assert "Please choose a category." in texts(at)
    by_label(at.selectbox, "Category").select("Food")
    button(at, "Save expense").click().run()
    assert "Please enter the store or business name." in texts(at)
    by_label(at.text_input, "Store / business name").input("Bakkal")
    button(at, "Save expense").click().run()
    assert "total amount greater than ₺0.00" in texts(at)
    assert repo.list_expenses(db, user.id) == []


def test_resubmitting_same_form_token_does_not_duplicate(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = make_app(user)
    at.button(key="btn_income").click().run()
    old_token = at.session_state["_token_income"]
    by_label(at.number_input, "Amount (₺)").set_value(100.0)
    button(at, "Save income").click().run()
    # Simulate the same submission arriving again (e.g. a double click / replayed rerun)
    at.session_state["_token_income"] = old_token
    at.button(key="btn_income").click().run()
    by_label(at.number_input, "Amount (₺)").set_value(100.0)
    button(at, "Save income").click().run()
    assert "This income was already saved." in texts(at)
    assert len(repo.list_incomes(db, user.id)) == 1


def test_month_and_day_change_on_overview(db, monkeypatch):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    repo.add_expense(db, user.id, date(2026, 12, 31), "New Year Shop", "Stationery", 12345)
    # 20:59 UTC on 31.12 = 23:59 Istanbul -> still December
    monkeypatch.setenv("BUDGET_NOW", "2026-12-31T20:59:00+00:00")
    cards = cards_html(make_app(user))
    assert "Spent today · 31.12.2026" in cards and cards.count("₺123.45") == 3  # today, month, balance (-₺123.45)
    # 21:00 UTC = 00:00 on 01.01.2027 Istanbul -> new day and new month
    monkeypatch.setenv("BUDGET_NOW", "2026-12-31T21:00:00+00:00")
    cards = cards_html(make_app(user))
    assert "Spent today · 01.01.2027" in cards
    assert "₺123.45" not in cards and cards.count("₺0.00") == 4
    at = make_app(user)
    at.selectbox(key="overview_month").select(date(2026, 12, 1)).run()
    assert cards_html(at).count("₺123.45") == 2


def test_delete_expense_from_recent_records(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    exp_id, _ = repo.add_expense(db, user.id, TODAY, "Wrong Entry", "Stationery", 999)
    at = make_app(user)
    at.button(key=f"del_exp_{exp_id}").click().run()
    assert "Expense deleted." in texts(at)
    assert repo.list_expenses(db, user.id) == []


# ---------------------------------------------------------------- receipt scanning


def open_scan_upload(at: AppTest) -> AppTest:
    at.button(key="btn_scan").click().run()
    token = at.session_state["_token_scan"]
    at.button_group(key=f"scan_{token}_source").set_value("Upload photo").run()
    return at


@pytest.mark.skipif(not ocr.ocr_available(), reason="Tesseract not installed")
def test_receipt_upload_ocr_correct_and_confirm(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = open_scan_upload(make_app(user))
    image = make_receipt_image(SAMPLE_RECEIPT_LINES)
    at.file_uploader[0].upload("receipt.png", image, "image/png").run()
    assert not at.exception
    assert "Read from the receipt" in texts(at)
    assert at.image  # preview shown

    merchant = by_label(at.text_input, "Store / business name")
    assert "MARKET" in merchant.value
    assert by_label(at.date_input, "Expense date").value == date(2026, 11, 15)
    assert by_label(at.number_input, "Total amount (₺)").value == pytest.approx(207.15)

    merchant.input("Örnek Market")  # user corrects the OCR result
    by_label(at.selectbox, "Category").select("Food")
    button(at, "Save expense").click().run()
    assert not at.exception
    assert "Expense saved: Örnek Market · ₺207.15" in texts(at)

    [expense] = repo.list_expenses(db, user.id)
    assert (expense.merchant, expense.category, expense.amount_kurus, expense.expense_date) == (
        "Örnek Market", "Food", 20715, date(2026, 11, 15),
    )
    assert not expense.has_receipt
    items = repo.get_expense_items(db, user.id, expense.id)
    assert ExpenseItem("PEYNİR", 12000) in items and len(items) >= 3  # Türkçe harf onarımı
    assert repo.get_receipt(db, user.id, expense.id) is None
    assert not any(p.is_file() for p in config.receipts_dir().rglob("*"))
    assert "scan_ocr" not in at.session_state
    # The scan panel is closed and its state cleared, so a rerun cannot save it again
    at.run()
    assert len(repo.list_expenses(db, user.id)) == 1


def test_receipt_saved_by_hand_when_ocr_unavailable(db, monkeypatch):
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = open_scan_upload(make_app(user))
    image = make_receipt_image(["SOME SHOP", "TOTAL 10.00"])
    at.file_uploader[0].upload("r.png", image, "image/png").run()
    assert "Tesseract) is not installed" in texts(at)
    by_label(at.text_input, "Store / business name").input("Some Shop")
    by_label(at.selectbox, "Category").select("Stationery")
    by_label(at.number_input, "Total amount (₺)").set_value(10.0)
    button(at, "Save expense").click().run()
    [expense] = repo.list_expenses(db, user.id)
    assert not expense.has_receipt and expense.amount_kurus == 1000


def test_camera_capture_flow(db, monkeypatch):
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)  # keep it fast
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = make_app(user)
    at.button(key="btn_scan").click().run()
    assert at.camera_input, "camera should be the default source"
    image = to_jpeg(make_receipt_image(["CAFE", "TOTAL 55,00"]))
    at.camera_input[0].upload("photo.jpg", image, "image/jpeg").run()
    assert at.image
    by_label(at.text_input, "Store / business name").input("Cafe")
    by_label(at.selectbox, "Category").select("Food")
    by_label(at.number_input, "Total amount (₺)").set_value(55.0)
    button(at, "Save expense").click().run()
    [expense] = repo.list_expenses(db, user.id)
    assert not expense.has_receipt
    assert repo.get_receipt(db, user.id, expense.id) is None
    assert not any(p.is_file() for p in config.receipts_dir().rglob("*"))


def test_non_image_upload_is_rejected(db):
    user = register_user(db, "ayse", "Ayşe", "password-1", "password-1")
    at = open_scan_upload(make_app(user))
    at.file_uploader[0].upload("fake.png", b"not an image at all", "image/png").run()
    assert not at.exception
    assert "not a readable image" in texts(at)
    assert not [b for b in at.button if b.label == "Save expense"]


# ---------------------------------------------------------------- categories, reports, trend, history


def seed(db):
    alice = register_user(db, "alice", "Alice", "password-a1", "password-a1")
    bob = register_user(db, "bob", "Bob", "password-b2", "password-b2")
    add = repo.add_expense
    add(db, alice.id, date(2026, 12, 1), "Migros", "Food", 30000,
        [ExpenseItem("Cheese", 15000), ExpenseItem("Milk", 5000), ExpenseItem("Bread", 1000)])
    add(db, alice.id, date(2026, 12, 2), "Migros", "Food", 10000, [ExpenseItem("Milk", 6000)])
    add(db, alice.id, date(2026, 12, 2), "Enerjisa", "Home & Living", 60000)
    add(db, alice.id, date(2026, 11, 15), "Teknosa", "Electronics", 250000,
        [ExpenseItem("Headphones", 250000)])
    add(db, bob.id, date(2026, 12, 2), "Bob Secret Store", "Food", 99900)
    return alice, bob


def test_categories_show_only_own_expenses_newest_first(db):
    alice, bob = seed(db)
    at = make_app(alice, "views/categories.py")
    df = frame(at)
    assert list(df.columns) == ["Expense date", "Store / business", "Amount"]
    assert df.values.tolist() == [["02.12.2026", "Migros", "₺100.00"], ["01.12.2026", "Migros", "₺300.00"]]
    at.button_group(key="category_choice").set_value("Clothing").run()
    assert "No expenses in **Clothing** yet." in texts(at)

    at_bob = make_app(bob, "views/categories.py")
    assert frame(at_bob).values.tolist() == [["02.12.2026", "Bob Secret Store", "₺999.00"]]


def test_reports_page(db):
    alice, _ = seed(db)
    at = make_app(alice, "views/reports.py")
    chart = json.loads(at.get("plotly_chart")[0].proto.spec)
    pie = chart["data"][0]
    assert pie["type"] == "pie"
    assert pie["labels"] == ["Home & Living", "Food"]  # this month only, Bob excluded
    assert pie["values"] == [600.0, 400.0]
    assert "percent" in pie["textinfo"] and "label" in pie["textinfo"]

    products, merchants = frame(at, 0), frame(at, 1)
    assert products[["Product", "Total spent"]].values.tolist() == [
        ["Cheese", "₺150.00"], ["Milk", "₺110.00"], ["Bread", "₺10.00"],
    ]
    assert merchants[["Store / business", "Total spent"]].values.tolist() == [
        ["Enerjisa", "₺600.00"], ["Migros", "₺400.00"],
    ]


def test_reports_empty_state(db):
    user = register_user(db, "empty", "Empty", "password-1", "password-1")
    page = texts(make_app(user, "views/reports.py"))
    assert "No expenses recorded this month yet, so there is nothing to chart." in page
    assert "No item lines recorded this month." in page


def test_trend_day_and_month(db):
    alice, _ = seed(db)
    at = make_app(alice, "views/trend.py")
    current = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert current["data"][0]["y"] == ["01.12.2026", "02.12.2026"]
    at.selectbox(key="trend_month").select("all").run()
    bar = json.loads(at.get("plotly_chart")[0].proto.spec)
    trace, layout = bar["data"][0], bar["layout"]
    assert trace["orientation"] == "h"
    assert trace["y"] == ["15.11.2026", "01.12.2026", "02.12.2026"]
    assert trace["x"] == [2500.0, 300.0, 700.0]
    assert trace["customdata"] == ["₺2,500.00", "₺300.00", "₺700.00"]
    assert set(at.dataframe[0].value["Store / business"]) == {
        expense.merchant for expense in repo.list_expenses(db, alice.id)
    }
    assert layout["xaxis"]["title"]["text"] == "Money spent (TL)"
    assert layout["yaxis"]["title"]["text"] == "Date"

    at.button_group(key="trend_granularity").set_value("Month").run()
    bar = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert bar["data"][0]["y"] == ["11.2026", "12.2026"]
    assert bar["data"][0]["x"] == [2500.0, 1000.0]
    assert bar["layout"]["yaxis"]["title"]["text"] == "Month"


def test_trend_empty_state(db):
    user = register_user(db, "empty", "Empty", "password-1", "password-1")
    assert "No expenses recorded yet." in texts(make_app(user, "views/trend.py"))


def test_history_filters_single_day(db):
    alice, _ = seed(db)
    at = make_app(alice, "views/history.py")
    df = frame(at)  # default: today 02.12.2026
    assert list(df.columns) == ["Expense date", "Store / business", "Category", "Amount"]
    assert sorted(df["Store / business"]) == ["Enerjisa", "Migros"]

    at.date_input(key="history_date").set_value(date(2026, 12, 1)).run()
    assert frame(at).values.tolist() == [["01.12.2026", "Migros", "Food", "₺300.00"]]

    at.text_input(key="history_typed").input("15.11.2026").run()
    assert frame(at).values.tolist() == [["15.11.2026", "Teknosa", "Electronics", "₺2,500.00"]]

    at.text_input(key="history_typed").input("16.11.2026").run()
    assert "No expenses recorded on 16.11.2026." in texts(at)
    assert not at.dataframe

    at.text_input(key="history_typed").input("31.02.2026").run()
    assert "Invalid date" in texts(at)


# ---------------------------------------------------------------- restart persistence


def test_data_survives_app_restart(db):
    alice, _ = seed(db)
    first = make_app(alice, "views/categories.py")
    assert len(frame(first)) == 2
    db.close()
    st.cache_resource.clear()  # drop the cached connection, like a server restart

    restarted = make_app(page="views/login.py")
    restarted.text_input(key="login_username").input("alice")
    restarted.text_input(key="login_password").input("password-a1")
    button(restarted, "Log In").click().run()
    restarted.switch_page("views/categories.py").run()
    assert len(frame(restarted)) == 2


def test_edit_transactions_and_confirm_item_difference(db):
    user = register_user(db, "demo", "Demo", "password-1", "password-1")
    income, _ = repo.add_income(db, user.id, TODAY, 10000, "Salary")
    expense, _ = repo.add_expense(db, user.id, TODAY, "Market", "Food", 2000,
                                  [ExpenseItem("Milk", 2000)])
    at = make_app(user)
    at.button(key=f"edit_inc_{income}").click().run()
    by_label(at.number_input, "Amount (₺)").set_value(150.0)
    button(at, "Save income").click().run()
    assert [row.amount_kurus for row in repo.list_incomes(db, user.id)] == [15000]
    at.button(key=f"edit_exp_{expense}").click().run()
    by_label(at.number_input, "Total amount (₺)").set_value(19.0)
    button(at, "Save expense").click().run()
    assert "Save again" in texts(at)
    assert repo.get_expense(db, user.id, expense).amount_kurus == 2000
    button(at, "Save expense").click().run()
    assert [row.amount_kurus for row in repo.list_expenses(db, user.id)] == [1900]
    assert "₺131.00" in cards_html(at)


def test_inactive_session_cannot_submit(db):
    user = register_user(db, "demo", "Demo", "password-1", "password-1")
    at = make_app(user)
    at.button(key="btn_income").click().run()
    by_label(at.number_input, "Amount (₺)").set_value(150.0)
    at.session_state["_active"] -= 1801
    button(at, "Save income").click().run()
    assert not at.exception
    assert "user" not in at.session_state
    assert not repo.list_incomes(db, user.id)
