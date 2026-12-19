"""Smart Expense Analyzer – entry point. Run with:  streamlit run app.py"""

import logging
import sqlite3

import streamlit as st

from budget import rates
from budget.i18n import AppError

from budget import ui

ui.init_locale()

st.set_page_config(
    page_title=ui.t("app_name"),
    page_icon="static/favicon.png",
    layout="wide",
    initial_sidebar_state="collapsed",
)

pages = [
    st.Page(ui.PAGE_OVERVIEW, title=ui.t("nav_overview"), url_path="overview", default=True),
    st.Page(ui.PAGE_CATEGORIES, title=ui.t("nav_categories"), url_path="categories"),
    st.Page(ui.PAGE_REPORTS, title=ui.t("nav_reports"), url_path="reports"),
    st.Page(ui.PAGE_TREND, title=ui.t("nav_trend"), url_path="trend"),
    st.Page(ui.PAGE_HISTORY, title=ui.t("nav_history"), url_path="past-months"),
    st.Page(ui.PAGE_LOGIN, title=ui.t("log_in"), url_path="login", visibility="hidden"),
    st.Page(ui.PAGE_SIGNUP, title=ui.t("sign_up"), url_path="signup", visibility="hidden"),
]

navigation = st.navigation(pages, position="hidden")
ui.inject_css()
ui.check_session()
try:
    ui.render_top_bar()
    if ui.currency() != "TRY":
        snapshot = rates.exchange_rates()
        if not snapshot["rates"].get(ui.currency()):
            st.warning(ui.t("missing_rate"))
            st.stop()
        if snapshot["source"] == "fallback":
            st.warning(ui.t("rates_fallback"))
    navigation.run()
except AppError as exc:
    st.error(ui.err(exc))
except (sqlite3.Error, OSError) as exc:
    cached = st.session_state.pop("_db", None)
    if cached:
        cached[1].close()  # Roll back unfinished writes before the next request.
    logging.getLogger(__name__).error("Storage failure: %s", type(exc).__name__)
    st.error(ui.t("storage_error"))
