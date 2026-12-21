import streamlit as st

from budget import ui
from budget.auth import MIN_PASSWORD_LENGTH, AuthError, register_user

if ui.current_user() is not None:
    st.info(ui.t("already_logged_in", name=ui.md(ui.current_user().display_name)))
    st.page_link(ui.PAGE_OVERVIEW, label=ui.t("go_to_overview"), icon=":material/home:")
    st.stop()

_, center, _ = st.columns([1, 1.4, 1])
with center:
    st.markdown(f"## {ui.t('create_account')}")
    st.caption(ui.t("signup_intro"))
    with st.form("signup_form", border=True):
        display_name = st.text_input(ui.t("your_name"), max_chars=50, key="signup_name")
        username = st.text_input(
            ui.t("username"),
            max_chars=30,
            help=ui.t("username_help"),
            key="signup_username",
        )
        password = st.text_input(
            ui.t("password"),
            type="password",
            help=ui.t("password_help", count=MIN_PASSWORD_LENGTH),
            key="signup_password",
        )
        confirm = st.text_input(ui.t("confirm_password"), type="password", key="signup_confirm")
        submitted = st.form_submit_button(ui.t("sign_up"), type="primary", width="stretch")
    if submitted:
        try:
            user = register_user(ui.get_conn(), username, display_name, password, confirm)
        except AuthError as exc:
            st.error(ui.err(exc))
        else:
            ui.log_in(user)
            ui.flash(ui.t("welcome_new", name=ui.md(user.display_name)))
            st.switch_page(ui.PAGE_OVERVIEW)
    st.markdown(ui.t("have_account"))
    st.page_link(ui.PAGE_LOGIN, label=ui.t("log_in_link"), icon=":material/login:")
