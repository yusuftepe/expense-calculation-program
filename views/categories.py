import pandas as pd
import streamlit as st

from budget import repository as repo
from budget import ui
from budget.config import CATEGORIES
from budget.timeutil import format_date

CATEGORY_ICONS = {  # Her kategorinin yanında görünen simge.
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

st.title(ui.t("nav_categories"))  # Sayfa başlığı.
category = st.segmented_control(  # Kategoriler yan yana düğmeler olarak gösteriliyor; her zaman biri seçili.
    ui.t("category"),
    CATEGORIES,
    default=CATEGORIES[0],
    required=True,
    # Düğmede simge ve kategorinin seçili dildeki adı yazıyor.
    format_func=lambda c: f"{CATEGORY_ICONS[c]} {ui.category_name(c)}",
    key="category_choice",
    label_visibility="collapsed",
)

user = ui.current_user()
st.subheader(f"{CATEGORY_ICONS[category]} {ui.category_name(category)}")  # Seçilen kategorinin başlığı.
if user is None:  # Ziyaretçiye harcamalar yerine giriş yapması gerektiği söyleniyor.
    ui.login_required(ui.t("login_for_categories"))
    st.stop()

# Seçilen kategorideki harcamalar, en yenisi üstte.
expenses = repo.list_expenses(ui.get_conn(), user.id, category=category)
if not expenses:  # Bu kategoride harcama yoksa bilgi mesajı gösterilip sayfa bitiyor.
    st.info(ui.t("no_expenses_in_category", category=ui.category_name(category)))
    st.stop()

table = pd.DataFrame(  # Tablo: tarih, market ve tutar sütunları.
    {
        ui.t("col_expense_date"): [format_date(e.expense_date) for e in expenses],
        ui.t("col_store"): [e.merchant for e in expenses],
        ui.t("col_amount"): [ui.money(e.amount_kurus) for e in expenses],
    }
)
st.dataframe(table, hide_index=True, width="stretch")  # Tablo sayfa genişliğinde, satır numaraları gizli.
total = sum(e.amount_kurus for e in expenses)  # Tablonun altında harcama sayısı ve toplam tutar yazıyor.
st.caption(ui.t("count_total", count=len(expenses), amount=ui.money(total)))
