"""Past Months page: expenses of one chosen day (DD.MM.YYYY)."""

from datetime import date

import pandas as pd
import streamlit as st

from budget import reports, ui
from budget.timeutil import format_date, parse_date, today_istanbul

st.title(ui.t("nav_history"))
st.caption(ui.t("history_intro"))
today = today_istanbul()

c1, c2 = st.columns(2)
picked = c1.date_input(
    ui.t("choose_date"),
    value=today,
    min_value=date(2000, 1, 1),
    max_value=date(2100, 12, 31),
    format="DD.MM.YYYY",
    key="history_date",
)
typed = c2.text_input(
    ui.t("type_date"),
    placeholder=ui.t("type_date_placeholder"),
    max_chars=10,
    key="history_typed",
)

user = ui.current_user()
if user is None:
    ui.login_required(ui.t("login_for_history"))
    st.stop()

if typed.strip():
    day = parse_date(typed)
    if day is None:
        st.error(ui.t("invalid_date"))
        st.stop()
else:
    day = picked
    if day is None:
        st.warning(ui.t("please_choose_date"))
        st.stop()

expenses = reports.expenses_on_day(ui.get_conn(), user.id, day)
st.subheader(ui.t("expenses_on", date=format_date(day)))
if not expenses:
    st.info(ui.t("no_expenses_on", date=format_date(day)))
    st.stop()

st.dataframe(
    pd.DataFrame(
        {
            ui.t("col_expense_date"): [format_date(e.expense_date) for e in expenses],
            ui.t("col_store"): [e.merchant for e in expenses],
            ui.t("col_category"): [ui.category_name(e.category) for e in expenses],
            ui.t("col_amount"): [ui.money(e.amount_kurus) for e in expenses],
        }
    ),
    hide_index=True,
    width="stretch",
)
st.caption(
    ui.t("count_total", count=len(expenses),
         amount=ui.money(sum(e.amount_kurus for e in expenses)))
)
