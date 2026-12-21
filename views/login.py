import streamlit as st

from budget import ui
from budget.auth import AuthError, authenticate

if ui.current_user() is not None:
    st.info(ui.t("already_logged_in", name=ui.md(ui.current_user().display_name)))
    st.page_link(ui.PAGE_OVERVIEW, label=ui.t("go_to_overview"), icon=":material/home:")
    st.stop()

_, center, _ = st.columns([1, 1.4, 1])
with center:
    st.markdown(f"## {ui.t('welcome_back')}")
    st.caption(ui.t("login_intro"))
    with st.form("login_form", border=True):
        username = st.text_input(ui.t("username"), key="login_username")
        password = st.text_input(ui.t("password"), type="password", key="login_password")
        submitted = st.form_submit_button(ui.t("log_in"), type="primary", width="stretch")
    if submitted:
        try:
            user = authenticate(ui.get_conn(), username, password)
        except AuthError as exc:
            st.error(ui.err(exc))
        else:
            ui.log_in(user)
            ui.flash(ui.t("logged_in_as", name=ui.md(user.display_name)))
            st.switch_page(ui.PAGE_OVERVIEW)
    st.markdown(ui.t("no_account"))
    st.page_link(ui.PAGE_SIGNUP, label=ui.t("create_account_link"), icon=":material/person_add:")
