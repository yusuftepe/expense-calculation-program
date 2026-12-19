import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from budget import reports, ui
from budget.money import symbol_after_number
from budget.timeutil import month_bounds, today_istanbul

st.title(ui.t("nav_trend"))  # Sayfa başlığı.
# Harcamalar günlük ya da aylık gruplanabiliyor; seçenekler yan yana düğmeler.
view_labels = {"Day": ui.t("day"), "Month": ui.t("month")}
view = st.segmented_control(
    ui.t("group_by"),
    list(view_labels),
    format_func=view_labels.get,
    default="Day",
    required=True,
    key="trend_granularity",
)

user = ui.current_user()
if user is None:  # Ziyaretçiye giriş yapması gerektiği söyleniyor.
    ui.login_required(ui.t("login_for_trend"))
    st.stop()

conn = ui.get_conn()
month = ui.report_month(conn, user.id, today_istanbul(), "trend_month", allow_all=True)
start, end = month_bounds(month) if month else (None, None)
points = reports.spending_trend(conn, user.id, view.lower(), start, end)
if not points:  # Gösterilecek harcama yoksa bilgi mesajı gösterilip sayfa bitiyor.
    st.info(ui.t("no_trend_data"))
    st.stop()

labels = [p.label for p in points]  # Grafik için tarih etiketleri.
amounts = [float(ui.display_amount(p.amount_kurus)) for p in points]
exact = [ui.money(p.amount_kurus) for p in points]  # Çubukların üstünde ve ipucunda yazan biçimli tutarlar.
axis_title = ui.t("date") if view == "Day" else ui.t("month")  # Dikey eksenin başlığı seçime göre "Tarih" ya da "Ay".
spent = ui.t("spent")

fig = go.Figure(  # Yatay çubuk grafik: uzunluk harcanan para, satırlar tarihler.
    go.Bar(
        x=amounts,
        y=labels,
        orientation="h",
        marker_color="#3b5a7f",  # Çubuk rengi uygulamanın ana lacivert rengi.
        text=exact,  # Tutar çubuğun üstünde yazıyor.
        textposition="auto",
        customdata=exact,
        # Fareyle üzerine gelince tarih ve tutar gösteriliyor.
        hovertemplate=f"{axis_title}: %{{y}}<br>{spent}: %{{customdata}}<extra></extra>",
    )
)
fig.update_layout(  # Grafiğin yüksekliği çubuk sayısına göre ayarlanıyor.
    height=min(700, max(240, 100 + 36 * len(points))),
    margin=dict(t=20, b=40, l=10, r=20),
    xaxis=dict(  # Yatay eksen: para birimi sembolü dile göre sayının önüne ya da arkasına geliyor.
        title=ui.t("money_spent_axis", unit=ui.unit()),
        tickprefix="" if symbol_after_number(ui.lang()) else ui.symbol(),
        ticksuffix=f" {ui.symbol()}" if symbol_after_number(ui.lang()) else "",
        gridcolor="#e6ecf3",
        separatethousands=True,
        rangemode="tozero",
    ),
    yaxis=dict(  # Dikey eksen: tarihler sırayla, en eskisi üstte.
        title=axis_title,
        type="category",
        categoryorder="array",
        categoryarray=labels,
        autorange="reversed",
    ),
    bargap=0.25,
)
ui.style_chart(fig)  # Ortak grafik stili uygulanıyor (yazı tipi, gündüz/gece renkleri).
if len(points) > 16:
    with st.container(height=650):
        fig.update_layout(height=100 + 36 * len(points))
        st.plotly_chart(fig, width="stretch", key="trend_chart")
else:
    st.plotly_chart(fig, width="stretch", key="trend_chart")
# Grafiğin altında gün/ay sayısı ve toplam harcama yazıyor.
caption_key = "trend_caption_day" if view == "Day" else "trend_caption_month"
st.caption(
    ui.t(caption_key, count=len(points), amount=ui.money(sum(p.amount_kurus for p in points)))
)

st.subheader(ui.t("top_stores"))  # En çok harcama yapılan marketler tablosu.
merchants = reports.top_merchants(conn, user.id, start, end)
st.dataframe(
    pd.DataFrame({
        ui.t("col_store"): [name for name, _ in merchants],
        ui.t("col_total_spent"): [ui.money(amount) for _, amount in merchants],
    }),
    hide_index=True,
    width="stretch",
)
