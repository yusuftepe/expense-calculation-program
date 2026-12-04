"""Spending Trend page: horizontal bars, x = money spent, y = date."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from budget import reports, ui
from budget.money import symbol_after_number, to_lira

st.title(ui.t("nav_trend"))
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
if user is None:
    ui.login_required(ui.t("login_for_trend"))
    st.stop()

conn = ui.get_conn()
points = reports.spending_trend(conn, user.id, view.lower())
if not points:
    st.info(ui.t("no_trend_data"))
    st.stop()

labels = [p.label for p in points]
amounts = [float(to_lira(p.amount_kurus)) for p in points]
exact = [ui.money(p.amount_kurus) for p in points]
axis_title = ui.t("date") if view == "Day" else ui.t("month")
spent = ui.t("spent")

fig = go.Figure(
    go.Bar(
        x=amounts,
        y=labels,
        orientation="h",
        marker_color="#3b5a7f",
        text=exact,
        textposition="auto",
        customdata=exact,
        hovertemplate=f"{axis_title}: %{{y}}<br>{spent}: %{{customdata}}<extra></extra>",
    )
)
fig.update_layout(
    height=max(240, 100 + 36 * len(points)),
    margin=dict(t=20, b=40, l=10, r=20),
    xaxis=dict(
        title=ui.t("money_spent_axis", unit=ui.unit()),
        tickprefix="" if symbol_after_number(ui.lang()) else ui.symbol(),
        ticksuffix=f" {ui.symbol()}" if symbol_after_number(ui.lang()) else "",
        gridcolor="#e6ecf3",
        separatethousands=True,
        rangemode="tozero",
    ),
    yaxis=dict(
        title=axis_title,
        type="category",
        categoryorder="array",
        categoryarray=labels,
        autorange="reversed",  # earliest at the top, chronological downwards
    ),
    bargap=0.25,
)
ui.style_chart(fig)
st.plotly_chart(fig, width="stretch", key="trend_chart")
caption_key = "trend_caption_day" if view == "Day" else "trend_caption_month"
st.caption(
    ui.t(caption_key, count=len(points), amount=ui.money(sum(p.amount_kurus for p in points)))
)

st.subheader(ui.t("top_stores"))
merchants = reports.top_merchants(conn, user.id)
st.dataframe(
    pd.DataFrame({
        ui.t("col_store"): [name for name, _ in merchants],
        ui.t("col_total_spent"): [ui.money(amount) for _, amount in merchants],
    }),
    hide_index=True,
    width="stretch",
)
