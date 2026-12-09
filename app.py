"""Smart Expense Analyzer – entry point. Run with:  streamlit run app.py"""

import streamlit as st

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
    # Testing shortcut: http://localhost:8501/admin logs in as the local "admin" test account.
    st.Page("views/admin.py", title="Admin", url_path="admin", visibility="hidden"),
]

navigation = st.navigation(pages, position="hidden")
# Day/night colours for Streamlit itself, incl. the tables. After st.navigation, so the extra
# rerun it may need stays on the page the URL asked for (e.g. /categories?mode=night).
ui.apply_theme()
ui.inject_css()
ui.render_top_bar()
navigation.run()
