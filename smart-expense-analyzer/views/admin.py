"""Testing shortcut: opening /admin logs in as the local "admin" test account (no password).

Off by default; set BUDGET_ENABLE_ADMIN=1 to turn it on (see README, Configuration).
"""

import secrets
from datetime import datetime, timezone

import streamlit as st

from budget import config, ui
from budget.auth import User, hash_password

ADMIN_USERNAME = "admin"
ADMIN_DISPLAY_NAME = "Admin"


def get_or_create_admin(conn) -> User:
    """Return the admin test account, creating it on first use.

    A new account gets a random, never-shown password, so it can only be entered via /admin.
    """
    row = conn.execute(
        "SELECT id, username, display_name FROM users WHERE username = ?", (ADMIN_USERNAME,)
    ).fetchone()
    if row is None:
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, created_at)"
            " VALUES (?, ?, ?, ?)",
            (
                ADMIN_USERNAME,
                ADMIN_DISPLAY_NAME,
                hash_password(secrets.token_urlsafe(32)),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
        return User(int(cur.lastrowid), ADMIN_USERNAME, ADMIN_DISPLAY_NAME)
    return User(row["id"], row["username"], row["display_name"])


if not config.admin_shortcut_enabled():
    # Second guard: app.py does not register this page unless BUDGET_ENABLE_ADMIN=1.
    st.switch_page(ui.PAGE_OVERVIEW)

ui.log_in(get_or_create_admin(ui.get_conn()))
ui.flash(ui.t("admin_logged_in"))
st.switch_page(ui.PAGE_OVERVIEW)
