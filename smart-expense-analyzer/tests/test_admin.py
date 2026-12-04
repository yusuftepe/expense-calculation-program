"""The /admin testing shortcut logs in as the admin test account without a password.

It is off unless BUDGET_ENABLE_ADMIN=1, so most tests here turn it on first.
"""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config
from budget import repository as repo
from budget.auth import AuthError, authenticate
from budget.db import connect

APP = str(config.PROJECT_ROOT / "app.py")
ADMIN_PAGE = str(config.PROJECT_ROOT / "views" / "admin.py")


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    monkeypatch.setenv("BUDGET_ENABLE_ADMIN", "1")
    st.cache_resource.clear()


def admin_rows() -> int:
    if not config.db_path().exists():
        return 0
    conn = connect(config.db_path())
    try:
        return conn.execute("SELECT COUNT(*) FROM users WHERE username = 'admin'").fetchone()[0]
    finally:
        conn.close()


def test_admin_page_is_not_registered_by_default(monkeypatch):
    monkeypatch.delenv("BUDGET_ENABLE_ADMIN")
    assert not config.admin_shortcut_enabled()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page("views/admin.py")
    assert "user" not in at.session_state
    assert admin_rows() == 0


def test_admin_page_itself_refuses_when_disabled(monkeypatch):
    monkeypatch.setenv("BUDGET_ENABLE_ADMIN", "0")
    at = AppTest.from_file(ADMIN_PAGE, default_timeout=60)
    at.run()  # run alone, without app.py: it must stop before logging anyone in
    assert "user" not in at.session_state
    assert admin_rows() == 0


def open_admin() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.switch_page("views/admin.py").run()
    assert not at.exception, at.exception
    return at


def test_admin_page_logs_in_without_password():
    at = open_admin()
    user = at.session_state["user"]
    assert (user.username, user.display_name) == ("admin", "Admin")
    page = "\n".join(m.value for m in at.markdown) + "\n".join(s.value for s in at.success)
    assert "Logged in as Admin (test account)." in page
    assert "Good morning, Admin!" in page
    assert "Log Out" in [b.label for b in at.button]


def test_admin_account_is_reused_and_keeps_its_data():
    first = open_admin().session_state["user"]
    conn = connect(config.db_path())
    from datetime import date
    repo.add_income(conn, first.id, date(2026, 12, 1), 1000, "Test")
    second = open_admin().session_state["user"]
    assert second.id == first.id
    assert len(repo.list_incomes(conn, second.id)) == 1
    assert conn.execute("SELECT COUNT(*) FROM users WHERE username = 'admin'").fetchone()[0] == 1
    # The random password is never shown, so the login form cannot be used for this account
    with pytest.raises(AuthError):
        authenticate(conn, "admin", "admin")
    conn.close()
