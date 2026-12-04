"""Features taken over from the team's project: 13 categories, monthly budgets, login limit,
category suggestion from the receipt."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import auth, config, ocr, reports
from budget import repository as repo
from budget.auth import AuthError, authenticate, register_user
from budget.db import connect
from budget.i18n import AppError
from tests.receipt_factory import SAMPLE_RECEIPT_LINES, make_receipt_image

APP = str(config.PROJECT_ROOT / "app.py")
TODAY = date(2026, 12, 2)


# ---------------------------------------------------------------- 13 categories + migration


def test_the_13_team_categories():
    assert config.CATEGORIES == (
        "Food", "Beverages", "Cleaning", "Personal Care", "Health", "Transportation",
        "Restaurant & Cafe", "Clothing", "Electronics", "Home & Living", "Pets", "Tobacco",
        "Stationery",
    )


def test_turkish_names_match_the_team(conn):
    from budget.i18n import translate

    assert [translate("tr", f"cat_{c}") for c in config.CATEGORIES] == [
        "Gıda", "İçecek", "Temizlik", "Kişisel Bakım", "Sağlık", "Ulaşım", "Restoran & Kafe",
        "Giyim", "Elektronik", "Ev & Yaşam", "Evcil Hayvan", "Tütün", "Kırtasiye",
    ]


def test_old_category_is_rejected(conn, alice):
    with pytest.raises(AppError, match="category"):
        repo.add_expense(conn, alice.id, TODAY, "Shop", "Bills", 100)


def test_old_database_is_migrated_without_losing_items(tmp_path):
    path = tmp_path / "old.sqlite3"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE expenses (id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expense_date TEXT NOT NULL, merchant TEXT NOT NULL,
            category TEXT NOT NULL CHECK (category IN ('Food', 'Cosmetics', 'Transportation', 'Bills',
                'Clothing', 'Technology', 'Other')),
            amount_kurus INTEGER NOT NULL CHECK (amount_kurus > 0), idempotency_key TEXT UNIQUE,
            created_at TEXT NOT NULL);
        CREATE TABLE expense_items (id INTEGER PRIMARY KEY AUTOINCREMENT,
            expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL, amount_kurus INTEGER NOT NULL CHECK (amount_kurus > 0));
        INSERT INTO users VALUES (1, 'u', 'U', 'x', 'now');
    """)
    old_rows = [("Food", 1), ("Cosmetics", 2), ("Transportation", 3), ("Bills", 4),
                ("Clothing", 5), ("Technology", 6), ("Other", 7)]
    for category, n in old_rows:
        old.execute("INSERT INTO expenses (id, user_id, expense_date, merchant, category, amount_kurus,"
                    " created_at) VALUES (?, 1, '2026-12-01', 'M', ?, 100, 'now')", (n, category))
        old.execute("INSERT INTO expense_items (expense_id, user_id, name, amount_kurus) VALUES (?, 1, 'i', 100)",
                    (n,))
    old.commit()
    old.close()

    conn = connect(path)
    got = dict(conn.execute("SELECT id, category FROM expenses").fetchall())
    assert got == {1: "Food", 2: "Personal Care", 3: "Transportation", 4: "Home & Living",
                   5: "Clothing", 6: "Electronics", 7: "Home & Living"}
    assert conn.execute("SELECT COUNT(*) FROM expense_items").fetchone()[0] == 7
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.execute("DELETE FROM expenses WHERE id = 1")  # cascade still works after the rebuild
    assert conn.execute("SELECT COUNT(*) FROM expense_items").fetchone()[0] == 6
    conn.close()
    connect(path).close()  # second open: nothing to migrate, no error


# ---------------------------------------------------------------- monthly budgets


def test_budget_set_update_remove(conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 50000)
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 60000)  # update, not a second row
    repo.set_budget(conn, alice.id, "Health", 2026, 12, 10000)
    assert repo.list_budgets(conn, alice.id, 2026, 12) == {"Food": 60000, "Health": 10000}
    repo.set_budget(conn, alice.id, "Health", 2026, 12, 0)  # 0 removes the limit
    assert repo.list_budgets(conn, alice.id, 2026, 12) == {"Food": 60000}
    assert repo.list_budgets(conn, alice.id, 2026, 11) == {}


def test_budgets_are_per_user(conn, alice, bob):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 50000)
    assert repo.list_budgets(conn, bob.id, 2026, 12) == {}


@pytest.mark.parametrize(
    "category, year, month, limit, msg",
    [("Bills", 2026, 12, 100, "category"), ("Food", 2026, 13, 100, "between"),
     ("Food", 2026, 12, -5, "valid limit")],
)
def test_budget_validation(conn, alice, category, year, month, limit, msg):
    with pytest.raises(AppError, match=msg):
        repo.set_budget(conn, alice.id, category, year, month, limit)


def test_budget_status(conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 10000)
    repo.set_budget(conn, alice.id, "Pets", 2026, 12, 20000)
    repo.add_expense(conn, alice.id, date(2026, 12, 1), "Migros", "Food", 12550)
    repo.add_expense(conn, alice.id, date(2026, 11, 30), "Old", "Food", 99900)  # other month
    statuses = reports.budget_status(conn, alice.id, TODAY)
    assert [(s.category, s.spent_kurus, s.remaining_kurus, s.exceeded, s.usage_percent)
            for s in statuses] == [("Food", 12550, -2550, True, 125.5), ("Pets", 0, 20000, False, 0.0)]


# ---------------------------------------------------------------- login attempt limit


def test_five_wrong_passwords_lock_the_username(conn, alice, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(auth.time, "time", lambda: clock[0])
    for _ in range(auth.MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError, match="Incorrect"):
            authenticate(conn, "alice", "wrong")
    with pytest.raises(AuthError, match="Too many") as info:
        authenticate(conn, "ALICE", "password-a1")  # even the right password waits
    assert info.value.params["seconds"] == auth.LOCKOUT_DURATION_SECONDS
    clock[0] += auth.LOCKOUT_DURATION_SECONDS + 1
    assert authenticate(conn, "alice", "password-a1").id == alice.id


def test_success_resets_and_other_users_are_unaffected(conn, alice, bob):
    for _ in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(AuthError):
            authenticate(conn, "alice", "wrong")
    authenticate(conn, "alice", "password-a1")  # resets the counter
    for _ in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(AuthError, match="Incorrect"):
            authenticate(conn, "alice", "wrong")
    for _ in range(auth.MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError):
            authenticate(conn, "bob", "wrong")
    assert authenticate(conn, "alice", "password-a1").id == alice.id


# ---------------------------------------------------------------- in the app


@pytest.fixture
def app_env(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    st.cache_resource.clear()


def run_app(user=None, page=None, lang=None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if lang:
        at.query_params["lang"] = lang
    if user is not None:
        at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def page_text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for kind in ("subheader", "warning", "error", "info", "success"):
        parts += [str(e.value) for e in getattr(at, kind)]
    return "\n".join(parts)


def test_reports_page_shows_budget_section(app_env, conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 10000)
    at = run_app(alice, "views/reports.py")
    assert "Monthly budget limits" in page_text(at)
    assert any(b.label == "Save limits" for b in at.button)


def test_overview_warns_when_a_budget_is_exceeded(app_env, conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 10000)
    repo.add_expense(conn, alice.id, TODAY, "Migros", "Food", 12550)
    text = page_text(run_app(alice))
    assert "Budget exceeded for Food: ₺125.50 spent of ₺100.00." in text
    tr = page_text(run_app(alice, lang="tr"))
    assert "Gıda bütçesi aşıldı: 125,50 ₺ harcandı (limit 100,00 ₺)." in tr


def test_no_warning_within_budget(app_env, conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 12, 50000)
    repo.add_expense(conn, alice.id, TODAY, "Migros", "Food", 12550)
    assert "Budget exceeded" not in page_text(run_app(alice))


def test_login_page_shows_lockout_message(app_env, conn, alice):
    at = run_app(page="views/login.py")
    for _ in range(auth.MAX_FAILED_ATTEMPTS + 1):
        at.text_input(key="login_username").input("alice")
        at.text_input(key="login_password").input("wrong-password")
        [b for b in at.button if b.label == "Log In"][0].click().run()
    assert "Too many failed login attempts" in page_text(at)


@pytest.mark.skipif(not ocr.ocr_available(), reason="no OCR engine installed")
def test_scanned_receipt_preselects_the_suggested_category(app_env, conn, alice):
    at = run_app(alice)
    at.button(key="btn_scan").click().run()
    token = at.session_state["_token_scan"]
    at.button_group(key=f"scan_{token}_source").set_value("Upload photo").run()
    at.file_uploader[0].upload("receipt.png", make_receipt_image(SAMPLE_RECEIPT_LINES), "image/png").run()
    assert not at.exception
    category = [s for s in at.selectbox if s.label == "Category"][0]
    assert category.value == "Food"  # team categorizer: bread, milk, tomatoes, cheese -> Gıda
