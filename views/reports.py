"""Reports page: the selected month's category split, top products and top stores."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from budget import exports, reports, ui
from budget import repository as repo
from budget.config import CATEGORIES
from budget.i18n import AppError
from budget.money import to_kurus, to_lira
from budget.timeutil import month_bounds, today_istanbul

# Halka grafikte her kategoriye ayrı bir renk.
PALETTE = ["#3b5a7f", "#7fa7cf", "#e07a7a", "#5fb98a", "#f0b45f", "#a68bc9", "#94a3b8",
           "#2f7f8a", "#d9a5b3", "#8fb996", "#c9a66b", "#5d6d8a", "#b5838d"]

st.title(ui.t("nav_reports"))  # Sayfa başlığı.
user = ui.current_user()

st.subheader(ui.t("reports_breakdown"))  # Kategorilere göre harcama dağılımı bölümü.

if user is None:  # Ziyaretçiye giriş yapması gerektiği söyleniyor.
    ui.login_required(ui.t("login_for_reports"))
    st.stop()

conn = ui.get_conn()
period = ui.report_month(conn, user.id, today_istanbul(), "reports_month")
start, end = month_bounds(period)
breakdown = reports.category_breakdown(conn, user.id, start, end)
if not breakdown:  # Bu ay harcama yoksa grafik yerine bilgi mesajı gösteriliyor.
    st.info(ui.t("no_chart_data"))
else:
    labels = [ui.category_name(c) for c, _ in breakdown]  # Grafikteki kategori adları seçili dilde.
    values = [float(ui.display_amount(v)) for _, v in breakdown]
    fig = go.Figure(  # Ortası boş halka grafik (donut).
        go.Pie(
            labels=labels,
            values=values,
            hole=0.45,  # Ortadaki boşluğun büyüklüğü.
            sort=False,
            # Dilimler arasında beyaz çizgi var.
            marker=dict(colors=PALETTE[: len(labels)], line=dict(color="#ffffff", width=2)),
            textinfo="label+percent",  # Dilimlerin dışında kategori adı ve yüzdesi yazıyor.
            textposition="outside",
            customdata=[ui.money(v) for _, v in breakdown],
            # Fareyle üzerine gelince kategori, tutar ve yüzde gösteriliyor.
            hovertemplate="<b>%{label}</b><br>%{customdata}<br>%{percent}<extra></extra>",
        )
    )
    total = sum(v for _, v in breakdown)
    fig.update_layout(  # Grafik ölçüleri ve alttaki renk açıklaması.
        margin=dict(t=30, b=30, l=10, r=10),
        height=420,
        showlegend=True,
        legend=dict(orientation="h", y=-0.1),
        # Halkanın ortasında toplam harcama yazıyor.
        annotations=[dict(text=f"<b>{ui.money(total)}</b><br>{ui.t('chart_total')}",
                          showarrow=False, font=dict(size=15))],
    )
    ui.style_chart(fig)  # Ortak grafik stili uygulanıyor (yazı tipi, gündüz/gece renkleri).
    st.plotly_chart(fig, width="stretch", key="category_pie")

st.subheader(ui.t("top_products"))  # En çok harcama yapılan 5 ürün tablosu.
items = reports.top_items(conn, user.id, start, end, limit=5)
if not items:  # Ürün bilgisi yoksa bilgi mesajı gösteriliyor.
    st.info(ui.t("no_item_lines"))
else:
    st.dataframe(
        pd.DataFrame(
            {
                ui.t("col_rank"): range(1, len(items) + 1),
                ui.t("col_product"): [n for n, _ in items],
                ui.t("col_total_spent"): [ui.money(v) for _, v in items],
            }
        ),
        hide_index=True,
        width="stretch",
    )

st.subheader(ui.t("top_stores"))  # En çok harcama yapılan marketler tablosu.
merchants = reports.top_merchants(conn, user.id, start, end)
if not merchants:
    st.info(ui.t("no_expenses_month"))
else:
    st.dataframe(
        pd.DataFrame(
            {
                ui.t("col_rank"): range(1, len(merchants) + 1),
                ui.t("col_store"): [n for n, _ in merchants],
                ui.t("col_total_spent"): [ui.money(v) for _, v in merchants],
            }
        ),
        hide_index=True,
        width="stretch",
    )

# Team feature (budgets table + check_budget_status), shown for the selected month.

st.subheader(ui.t("budget_heading"))  # Aylık bütçe limitleri bölümü.
st.caption(f"{ui.month_label(period)} · {ui.t('budget_hint')}")
ui.show_flash()  # Önceki işlemden kalan mesaj varsa (ör. "Limitler kaydedildi") gösteriliyor.
limits = repo.list_budgets(conn, user.id, period.year, period.month)
statuses = {s.category: s for s in reports.budget_status(conn, user.id, period)}
spent_by_category = dict(breakdown)
step, number_format = 0.01, "%.2f"
budget_df = pd.DataFrame(  # Bütçe tablosu: kategori, limit, harcanan, kalan ve kullanım oranı.
    {
        "key": list(CATEGORIES),
        "category": [ui.category_name(c) for c in CATEGORIES],
        "limit": [float(to_lira(limits.get(c, 0))) for c in CATEGORIES],
        "spent": [ui.money(spent_by_category.get(c, 0)) for c in CATEGORIES],
        "remaining": [ui.money(statuses[c].remaining_kurus) if c in statuses else "—"
                      for c in CATEGORIES],
        "usage": [statuses[c].usage_percent if c in statuses else 0.0 for c in CATEGORIES],
    }
)
# Limitler bir form içinde düzenleniyor; kaydet düğmesine basılınca işleniyor.
with st.form("budget_form", border=False):
    edited_budgets = st.data_editor(  # Düzenlenebilir tablo; yalnızca limit sütunu değiştirilebiliyor.
        budget_df,
        hide_index=True,
        width="stretch",
        num_rows="fixed",
        disabled=["category", "spent", "remaining", "usage"],
        column_config={
            "key": None,  # Kategori anahtarı sütunu ekranda gizli.
            "category": st.column_config.TextColumn(ui.t("col_category")),
            "limit": st.column_config.NumberColumn(
                ui.t("col_budget_limit", symbol="₺"), min_value=0.0, step=step,
                format=number_format,
            ),
            "spent": st.column_config.TextColumn(ui.t("col_spent")),
            "remaining": st.column_config.TextColumn(ui.t("col_remaining")),
            "usage": st.column_config.ProgressColumn(  # Kullanım oranı ilerleme çubuğu olarak gösteriliyor.
                ui.t("col_usage"), min_value=0.0, max_value=100.0, format="%.0f%%"
            ),
        },
        key=f"budget_editor_{period}",
    )
    save_budgets = st.form_submit_button(ui.t("save_budgets"), type="primary",  # Limitleri kaydet düğmesi.
                                         icon=":material/save:")
if save_budgets:  # Düğmeye basıldıysa değişen limitler kaydediliyor.
    try:
        changes = {}
        for row in edited_budgets.to_dict("records"):
            value = row.get("limit")
            new_limit = 0 if value is None or pd.isna(value) else to_kurus(value)
            if new_limit < 0:
                raise AppError("err_budget_invalid")
            if new_limit != limits.get(row["key"], 0):
                changes[row["key"]] = new_limit
        repo.save_budgets(conn, user.id, period.year, period.month, changes)
    except ValueError as exc:  # Geçersiz bir değer girildiyse hata mesajı gösteriliyor.
        st.error(ui.err(exc))
    else:  # Kayıt başarılıysa mesaj saklanıp sayfa yenileniyor.
        ui.flash(ui.t("budgets_saved"))
        st.rerun()

with st.popover(ui.t("export"), icon=":material/download:", on_change="rerun") as download:
    if download.open:
        headers = [ui.t("date"), ui.t("type_label"), ui.t("description") + " / " + ui.t("col_store"),
                   ui.t("category"), ui.t("amount", symbol="₺")]
        csv_data, excel_data = exports.monthly_files(
            conn, user.id, start, end, headers, ui.t("card_income"), ui.t("card_expenses"), ui.category_name,
        )
        st.download_button("CSV", csv_data, f"{start:%Y-%m}.csv", "text/csv")
        st.download_button("Excel", excel_data, f"{start:%Y-%m}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
