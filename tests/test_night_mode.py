"""Day / night mode toggle (eye icon in the top bar)."""

from __future__ import annotations

import json
from datetime import date

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from budget import config
from budget import repository as repo
from budget.auth import register_user
from budget.db import connect
from budget.i18n import LANGUAGES, translate

APP = str(config.PROJECT_ROOT / "app.py")


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setenv("BUDGET_NOW", "2026-12-02T10:00:00+03:00")
    st.cache_resource.clear()


@pytest.fixture
def user():
    conn = connect(config.db_path())
    u = register_user(conn, "deniz", "Deniz", "password-1", "password-1")
    repo.add_expense(conn, u.id, date(2026, 12, 2), "Migros", "Food", 12345)
    conn.close()
    return u


def run_app(user=None, mode=None, lang=None, page=None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    if mode:
        at.query_params["mode"] = mode
    if lang:
        at.query_params["lang"] = lang
    if user is not None:
        at.session_state["user"] = user
    at.run()
    if page:
        at.switch_page(page).run()
    assert not at.exception, at.exception
    return at


def toggle(at: AppTest):
    return at.button(key="mode_toggle")


def night_css_present(at: AppTest) -> bool:
    return any("/* bt-night */" in m.value for m in at.markdown)


def query_mode(at: AppTest) -> str:
    value = at.query_params["mode"]
    return value[0] if isinstance(value, list) else value


def test_starts_in_day_mode_with_open_eye():
    at = run_app()
    assert at.session_state["_mode"] == "day"
    assert query_mode(at) == "day"
    assert toggle(at).proto.icon == ":material/visibility:"
    assert toggle(at).help == "Night mode"
    assert not night_css_present(at)


def test_click_switches_to_night_and_back():
    at = run_app()
    toggle(at).click().run()
    assert at.session_state["_mode"] == "night"
    assert query_mode(at) == "night"
    assert toggle(at).proto.icon == ":material/visibility_off:"
    assert toggle(at).help == "Day mode"
    assert night_css_present(at)
    toggle(at).click().run()
    assert at.session_state["_mode"] == "day"
    assert toggle(at).proto.icon == ":material/visibility:"
    assert not night_css_present(at)


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_tooltip_follows_the_page_language(lang):
    at = run_app(lang=lang)
    assert toggle(at).help == translate(lang, "night_mode")
    toggle(at).click().run()
    assert toggle(at).help == translate(lang, "day_mode")


def test_night_mode_survives_page_switch_and_logout(user):
    at = run_app(user)
    toggle(at).click().run()
    at.switch_page("views/reports.py").run()
    assert night_css_present(at)
    at.button(key="logout_btn").click().run()
    assert at.session_state["_mode"] == "night"
    assert night_css_present(at)


def test_url_restores_night_mode_after_refresh():
    at = run_app(mode="night")
    assert at.session_state["_mode"] == "night"
    assert night_css_present(at)


def test_invalid_mode_parameter_falls_back_to_day():
    at = run_app(mode="purple")
    assert at.session_state["_mode"] == "day"
    assert query_mode(at) == "day"


def test_texts_do_not_change_in_night_mode(user):
    day = run_app(user)
    night = run_app(user, mode="night")
    def texts(at):
        return [m.value for m in at.markdown if "<style>" not in m.value]
    assert texts(day) == texts(night)


def test_charts_use_light_text_at_night(user):
    at = run_app(user, mode="night", page="views/reports.py")
    pie = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert pie["layout"]["font"]["color"] == "#e6edf6"
    day = run_app(user, page="views/reports.py")
    assert json.loads(day.get("plotly_chart")[0].proto.spec)["layout"]["font"]["color"] == "#141b2d"


@pytest.mark.parametrize(
    "page",
    ["views/overview.py", "views/categories.py", "views/reports.py", "views/trend.py",
     "views/history.py", "views/login.py", "views/signup.py"],
)
def test_every_page_renders_at_night(user, page):
    run_app(user, mode="night", page=page)
    run_app(None, mode="night", page=page)
