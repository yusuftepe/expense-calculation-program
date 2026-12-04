"""Categories page: expenses of one selected category, newest first."""

import pandas as pd
import streamlit as st

from budget import repository as repo
from budget import ui
from budget.config import CATEGORIES
from budget.timeutil import format_date

CATEGORY_ICONS = {
    "Food": "🛒",
    "Beverages": "🥤",
    "Cleaning": "🧽",
    "Personal Care": "🧴",
    "Health": "💊",
    "Transportation": "🚌",
    "Restaurant & Cafe": "🍽️",
    "Clothing": "👕",
    "Electronics": "💻",
    "Home & Living": "🏠",
    "Pets": "🐾",
    "Tobacco": "🚬",
    "Stationery": "✏️",
}

st.title(ui.t("nav_categories"))
category = st.segmented_control(
    ui.t("category"),
    CATEGORIES,
    default=CATEGORIES[0],
    required=True,
    format_func=lambda c: f"{CATEGORY_ICONS[c]} {ui.category_name(c)}",
    key="category_choice",
    label_visibility="collapsed",
)

user = ui.current_user()
st.subheader(f"{CATEGORY_ICONS[category]} {ui.category_name(category)}")
if user is None:
    ui.login_required(ui.t("login_for_categories"))
    st.stop()

expenses = repo.list_expenses(ui.get_conn(), user.id, category=category)
if not expenses:
    st.info(ui.t("no_expenses_in_category", category=ui.category_name(category)))
    st.stop()

table = pd.DataFrame(
    {
        ui.t("col_expense_date"): [format_date(e.expense_date) for e in expenses],
        ui.t("col_store"): [e.merchant for e in expenses],
        ui.t("col_amount"): [ui.money(e.amount_kurus) for e in expenses],
    }
)
st.dataframe(table, hide_index=True, width="stretch")
total = sum(e.amount_kurus for e in expenses)
st.caption(ui.t("count_total", count=len(expenses), amount=ui.money(total)))
