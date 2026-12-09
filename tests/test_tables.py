"""Shared table look: theme colours per day/night mode, alignment and row height."""

from __future__ import annotations

import json
import tomllib
from datetime import date

import pytest
import streamlit as st
from streamlit import config as st_config
from streamlit.testing.v1 import AppTest

from budget import config, ui
from budget import repository as repo
from budget.auth import register_user
from budget.db import connect

APP = str(config.PROJECT_ROOT / "app.py")


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    st.cache_resource.clear()
    yield
    for name, value in ui.DAY_THEME.items():  # leave the process-wide theme as it was
        st_config.set_option(f"theme.{name}", value)


@pytest.fixture
def user():
    conn = connect(config.db_path())
    u = register_user(conn, "deniz", "Deniz", "password-1", "password-1")
    repo.add_expense(conn, u.id, date(2026, 12, 2), "Migros", "Food", 12345)
    repo.add_expense(conn, u.id, date(2026, 12, 1), "Getir", "Food", 16600)
    conn.close()
    return u


def run_app(user=None, mode=None, page=None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if mode:
        at.query_params["mode"] = mode
    if user is not None:
        at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def current_theme() -> dict:
    return {name: st_config.get_option(f"theme.{name}") for name in ui.DAY_THEME}


def column_config(frame) -> dict:
    return json.loads(frame.proto.columns)


def test_day_theme_matches_config_toml():
    with open(config.PROJECT_ROOT / ".streamlit" / "config.toml", "rb") as fh:
        theme = tomllib.load(fh)["theme"]
    assert {name: theme[name] for name in ui.DAY_THEME} == ui.DAY_THEME


def test_night_theme_has_the_same_keys_and_darker_table_body():
    assert ui.NIGHT_THEME.keys() == ui.DAY_THEME.keys()
    assert ui.NIGHT_THEME["base"] == "dark"
    # table body one tone lighter than the night page, headers lighter again
    assert ui.NIGHT_THEME["backgroundColor"] == "#182333"
    assert ui.NIGHT_THEME["dataframeHeaderBackgroundColor"] > ui.NIGHT_THEME["backgroundColor"]


def test_night_mode_switches_streamlit_theme_and_back():
    at = run_app(mode="night")
    assert current_theme() == ui.NIGHT_THEME
    at.button(key="mode_toggle").click().run()
    assert not at.exception, at.exception
    assert at.session_state["_mode"] == "day"
    assert current_theme() == ui.DAY_THEME
    at.button(key="mode_toggle").click().run()
    assert current_theme() == ui.NIGHT_THEME


def test_no_rerun_flag_is_left_behind():
    at = run_app(mode="night")
    assert "_theme_rerun" not in at.session_state
    at.button(key="mode_toggle").click().run()
    assert "_theme_rerun" not in at.session_state


def test_theme_rerun_keeps_the_page_the_url_asked_for(user):
    """Opening Categories in night mode while the theme is still "day" stays on Categories.

    (AppTest picks pages differently from a browser URL, so the real /categories?mode=night
    refresh was also checked by hand; apply_theme runs after st.navigation in app.py for it.)"""
    assert current_theme() == ui.DAY_THEME  # so this first run has to switch the theme
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "night"
    at.session_state["user"] = user
    at.switch_page("views/categories.py").run()
    assert not at.exception, at.exception
    assert current_theme() == ui.NIGHT_THEME
    assert list(at.dataframe[0].value["Store / business"]) == ["Migros", "Getir"]


@pytest.mark.parametrize("mode", ["day", "night"])
def test_categories_table_aligns_amounts_right_in_both_modes(user, mode):
    at = run_app(user, mode=mode, page="views/categories.py")
    frame = at.dataframe[0]
    assert list(frame.value["Store / business"]) == ["Migros", "Getir"]
    assert list(frame.value["Amount"]) == ["₺123.45", "₺166.00"]  # format unchanged
    cols = column_config(frame)
    assert cols["Amount"]["alignment"] == "right"
    assert cols["Store / business"]["alignment"] == "left"
    assert cols["Expense date"]["alignment"] == "left"
    assert frame.proto.row_height == ui.TABLE_ROW_HEIGHT


def test_report_tables_align_rank_and_totals_right(user):
    at = run_app(user, page="views/reports.py")
    stores = column_config(at.dataframe[0])
    assert stores["#"]["alignment"] == "right"
    assert stores["Total spent"]["alignment"] == "right"
    assert stores["Store / business"]["alignment"] == "left"


def test_turkish_amounts_keep_their_format_when_right_aligned(user):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["lang"] = "tr"
    at.session_state["user"] = user
    at.run()
    at.switch_page("views/categories.py").run()
    assert not at.exception, at.exception
    frame = at.dataframe[0]
    amount_col = [c for c in frame.value.columns if c not in ("Harcama tarihi",)][-1]
    assert list(frame.value[amount_col]) == ["123,45 ₺", "166,00 ₺"]
    assert column_config(frame)[amount_col]["alignment"] == "right"
