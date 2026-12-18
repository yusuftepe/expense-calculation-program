import io
import math
from datetime import date

import pytest
from PIL import Image

from budget import reports
from budget import repository as repo
from budget.entry import (
    ITEM_AMOUNT_COL,
    ITEM_NAME_COL,
    clamp_date,
    inspect_image,
    items_from_rows,
    resolve_total,
)
from budget.repository import ExpenseItem

TODAY = date(2026, 12, 2)


def add(conn, user, day, merchant, category, kurus, items=()):
    return repo.add_expense(conn, user.id, day, merchant, category, kurus,
                            [ExpenseItem(n, a) for n, a in items])[0]


# ---------------------------------------------------------------- overview numbers


def test_today_and_month_totals(conn, alice, bob):
    add(conn, alice, TODAY, "A", "Food", 1050)
    add(conn, alice, TODAY, "B", "Home & Living", 2025)
    add(conn, alice, date(2026, 12, 1), "C", "Food", 1000)
    add(conn, alice, date(2026, 11, 30), "Previous month", "Food", 99999)  # excluded
    add(conn, alice, date(2027, 1, 1), "Next month", "Food", 88888)  # excluded
    add(conn, bob, TODAY, "Bob", "Food", 77777)  # other user excluded
    repo.add_income(conn, alice.id, date(2026, 12, 1), 500000, "Salary")
    repo.add_income(conn, alice.id, date(2026, 11, 30), 123400, "Old")  # excluded

    assert reports.today_total(conn, alice.id, TODAY) == 3075
    summary = reports.month_summary(conn, alice.id, TODAY)
    assert summary.income_kurus == 500000
    assert summary.expense_kurus == 4075
    assert summary.balance_kurus == 495925


def test_balance_can_be_negative(conn, alice):
    add(conn, alice, TODAY, "A", "Food", 1000)
    assert reports.month_summary(conn, alice.id, TODAY).balance_kurus == -1000


def test_month_rollover(conn, alice):
    add(conn, alice, date(2026, 12, 31), "Last day", "Food", 500)
    assert reports.month_summary(conn, alice.id, date(2026, 12, 31)).expense_kurus == 500
    assert reports.month_summary(conn, alice.id, date(2027, 1, 1)).expense_kurus == 0
    assert reports.today_total(conn, alice.id, date(2027, 1, 1)) == 0


def test_empty_user_totals(conn, alice):
    assert reports.today_total(conn, alice.id, TODAY) == 0
    s = reports.month_summary(conn, alice.id, TODAY)
    assert (s.income_kurus, s.expense_kurus, s.balance_kurus) == (0, 0, 0)


# ---------------------------------------------------------------- reports page


def test_category_breakdown(conn, alice):
    start, end = date(2026, 12, 1), date(2027, 1, 1)
    add(conn, alice, TODAY, "A", "Food", 3000)
    add(conn, alice, TODAY, "B", "Food", 1000)
    add(conn, alice, TODAY, "C", "Home & Living", 6000)
    add(conn, alice, date(2026, 11, 5), "Old", "Electronics", 9999)
    assert reports.category_breakdown(conn, alice.id, start, end) == [("Home & Living", 6000), ("Food", 4000)]


def test_top_items_sums_same_product_and_limits_to_five(conn, alice):
    start, end = date(2026, 12, 1), date(2027, 1, 1)
    add(conn, alice, TODAY, "M1", "Food", 5000, [("Milk", 2000), ("Bread", 1000), ("Eggs", 2000)])
    add(conn, alice, TODAY, "M2", "Food", 9000, [("milk ", 2500), ("Cheese", 4000), ("Tea", 500),
                                                 ("Coffee", 1500), ("Soap", 500)])
    add(conn, alice, date(2026, 11, 30), "Old", "Food", 99900, [("Caviar", 99900)])  # other month
    add(conn, alice, TODAY, "No items", "Home & Living", 7000)  # no item lines
    top = reports.top_items(conn, alice.id, start, end)
    assert top == [("Milk", 4500), ("Cheese", 4000), ("Eggs", 2000), ("Coffee", 1500),
                   ("Bread", 1000)]


def test_top_merchants_include_expenses_without_items(conn, alice):
    start, end = date(2026, 12, 1), date(2027, 1, 1)
    add(conn, alice, TODAY, "Migros", "Food", 1000, [("Milk", 1000)])
    add(conn, alice, TODAY, "migros", "Food", 2500)
    add(conn, alice, TODAY, "Electric Co", "Home & Living", 3000)
    assert reports.top_merchants(conn, alice.id, start, end) == [("Migros", 3500),
                                                                 ("Electric Co", 3000)]


def test_trend_day_and_month(conn, alice):
    add(conn, alice, date(2026, 12, 2), "A", "Food", 100)
    add(conn, alice, date(2026, 11, 3), "B", "Food", 250)
    add(conn, alice, date(2026, 11, 3), "C", "Food", 50)
    add(conn, alice, date(2026, 10, 31), "D", "Food", 1000)
    days = reports.spending_trend(conn, alice.id, "day")
    assert [(p.label, p.amount_kurus) for p in days] == [
        ("31.10.2026", 1000), ("03.11.2026", 300), ("02.12.2026", 100),
    ]
    months = reports.spending_trend(conn, alice.id, "month")
    assert [(p.label, p.amount_kurus) for p in months] == [
        ("10.2026", 1000), ("11.2026", 300), ("12.2026", 100),
    ]
    with pytest.raises(ValueError):
        reports.spending_trend(conn, alice.id, "week")


def test_trend_months_chronological_across_years(conn, alice):
    add(conn, alice, date(2027, 1, 5), "A", "Food", 100)
    add(conn, alice, date(2026, 12, 5), "B", "Food", 100)
    assert [p.label for p in reports.spending_trend(conn, alice.id, "month")] == ["12.2026", "01.2027"]


def test_expenses_on_day_only_that_day(conn, alice, bob):
    add(conn, alice, date(2026, 11, 14), "Before", "Food", 100)
    add(conn, alice, date(2026, 11, 15), "Target", "Food", 200)
    add(conn, alice, date(2026, 11, 16), "After", "Food", 300)
    add(conn, bob, date(2026, 11, 15), "Bob's", "Food", 400)
    assert [e.merchant for e in reports.expenses_on_day(conn, alice.id, date(2026, 11, 15))] == ["Target"]
    assert reports.expenses_on_day(conn, alice.id, date(2026, 11, 17)) == []


# ---------------------------------------------------------------- entry helpers


def test_items_from_rows():
    rows = [
        {ITEM_NAME_COL: "Milk", ITEM_AMOUNT_COL: 12.5},
        {ITEM_NAME_COL: None, ITEM_AMOUNT_COL: math.nan},  # blank row ignored
        {ITEM_NAME_COL: "  Bread ", ITEM_AMOUNT_COL: 0.1},
    ]
    assert items_from_rows(rows) == [ExpenseItem("Milk", 1250), ExpenseItem("Bread", 10)]


@pytest.mark.parametrize(
    "row, msg",
    [
        ({ITEM_NAME_COL: "", ITEM_AMOUNT_COL: 5.0}, "product name"),
        ({ITEM_NAME_COL: "Milk", ITEM_AMOUNT_COL: None}, "enter an amount"),
        ({ITEM_NAME_COL: "Milk", ITEM_AMOUNT_COL: 0.0}, "above"),
    ],
)
def test_items_from_rows_errors(row, msg):
    with pytest.raises(ValueError, match=msg):
        items_from_rows([row])


def test_resolve_total():
    items = [ExpenseItem("A", 150), ExpenseItem("B", 250)]
    assert resolve_total(0.0, items) == 400
    assert resolve_total(12.34, items) == 1234
    with pytest.raises(ValueError):
        resolve_total(0.0, [])


def test_clamp_date():
    assert clamp_date(None, TODAY) == (TODAY, False)
    assert clamp_date(date(2026, 11, 15), TODAY) == (date(2026, 11, 15), False)
    assert clamp_date(date(2030, 1, 1), TODAY) == (TODAY, True)
    assert clamp_date(date(1990, 1, 1), TODAY) == (TODAY, True)


def _image_bytes(fmt):
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buf, format=fmt)
    return buf.getvalue()


def test_inspect_image():
    assert inspect_image(_image_bytes("JPEG")) == ".jpg"
    assert inspect_image(_image_bytes("PNG")) == ".png"
    with pytest.raises(ValueError, match="not a readable image"):
        inspect_image(b"definitely not an image")
    with pytest.raises(ValueError, match="Unsupported"):
        inspect_image(_image_bytes("GIF"))


def test_inspect_image_rejects_huge_dimensions():
    buf = io.BytesIO()
    Image.new("1", (8000, 6000)).save(buf, format="PNG")  # 48 MP, tiny file
    with pytest.raises(ValueError, match="too large"):
        inspect_image(buf.getvalue())


def test_markdown_escape():
    from budget.ui import md
    assert md("![x](http://h/p.png)") == r"\!\[x\]\(http\://h/p\.png\)"
    assert md("Migros") == "Migros"


def test_budget_batch_rolls_back_invalid_last_row(conn, alice):
    from budget.config import MAX_AMOUNT_KURUS

    with pytest.raises(ValueError):
        repo.save_budgets(conn, alice.id, 2026, 12, {"Food": 25000, "Cleaning": MAX_AMOUNT_KURUS + 1})
    assert repo.list_budgets(conn, alice.id, 2026, 12) == {}


def test_monthly_export_is_scoped_and_formula_safe(conn, alice, bob):
    from io import BytesIO
    from openpyxl import load_workbook
    from budget.exports import monthly_files

    repo.add_income(conn, alice.id, date(2026, 12, 1), 12050, "=1+1")
    repo.add_income(conn, bob.id, date(2026, 12, 1), 12050, "Other")
    repo.add_income(conn, alice.id, date(2026, 11, 1), 12050, "November")
    csv_data, xlsx = monthly_files(conn, alice.id, date(2026, 12, 1), date(2027, 1, 1),
                                   ["Date", "Type", "Name", "Category", "TRY"], "In", "Out", str)
    assert b"'=1+1" in csv_data and b"Other" not in csv_data
    sheet = load_workbook(BytesIO(xlsx)).active
    assert sheet.max_row == 2
    assert sheet["C2"].data_type == "s" and sheet["E2"].value == 120.5
