# Kayıt sayfası: yeni hesap oluşturma ekranı.
import streamlit as st

from budget import ui
from budget.auth import MIN_PASSWORD_LENGTH, AuthError, register_user

if ui.current_user() is not None:  # Zaten giriş yapılmışsa formu göstermek yerine Genel sayfasına bağlantı veriliyor.
    st.info(ui.t("already_logged_in", name=ui.md(ui.current_user().display_name)))
    st.page_link(ui.PAGE_OVERVIEW, label=ui.t("go_to_overview"), icon=":material/home:")
    st.stop()

_, center, _ = st.columns([1, 1.4, 1])  # Formu ortalamak için sayfa üç sütuna bölünüyor, ortadaki kullanılıyor.
with center:
    st.markdown(f"## {ui.t('create_account')}")
    st.caption(ui.t("signup_intro"))
    with st.form("signup_form", border=True):  # Kayıt formu: ad, kullanıcı adı, parola ve parola tekrarı.
        display_name = st.text_input(ui.t("your_name"), max_chars=50, key="signup_name")
        username = st.text_input(  # Alanın yanındaki soru işaretinde kullanıcı adı kuralları yazıyor.
            ui.t("username"),
            max_chars=30,
            help=ui.t("username_help"),
            key="signup_username",
        )
        password = st.text_input(  # Parola gizli yazılıyor; en az kaç karakter olması gerektiği ipucunda gösteriliyor.
            ui.t("password"),
            type="password",
            help=ui.t("password_help", count=MIN_PASSWORD_LENGTH),
            key="signup_password",
        )
        confirm = st.text_input(ui.t("confirm_password"), type="password", key="signup_confirm")
        submitted = st.form_submit_button(ui.t("sign_up"), type="primary", width="stretch")
    if submitted:  # Düğmeye basıldıysa hesap oluşturulmaya çalışılıyor.
        try:
            user = register_user(ui.get_conn(), username, display_name, password, confirm)
        except AuthError as exc:  # Bir sorun varsa (ör. parolalar uyuşmuyor) hata mesajı gösteriliyor.
            st.error(ui.err(exc))
        else:  # Kayıt başarılıysa kullanıcı doğrudan giriş yapmış oluyor ve Genel sayfasına gidiyor.
            ui.log_in(user)
            ui.flash(ui.t("welcome_new", name=ui.md(user.display_name)))
            st.switch_page(ui.PAGE_OVERVIEW)
    st.markdown(ui.t("have_account"))  # Hesabı olanlar için giriş sayfasına bağlantı.
    st.page_link(ui.PAGE_LOGIN, label=ui.t("log_in_link"), icon=":material/login:")
