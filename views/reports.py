"""Reports page: this month's category split, top products and top stores."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from budget import reports, ui
from budget import repository as repo
from budget.config import CATEGORIES
from budget.i18n import AppError
from budget.entry import to_minor
from budget.money import to_kurus, to_lira
from budget.timeutil import month_bounds, today_istanbul

PALETTE = ["#3b5a7f", "#7fa7cf", "#e07a7a", "#5fb98a", "#f0b45f", "#a68bc9", "#94a3b8",
           "#2f7f8a", "#d9a5b3", "#8fb996", "#c9a66b", "#5d6d8a", "#b5838d"]  # one per category

st.title(ui.t("nav_reports"))
today = today_istanbul()
start, end = month_bounds(today)
user = ui.current_user()

st.subheader(ui.t("reports_breakdown"))
st.caption(ui.month_label(today))
if user is None:
    ui.login_required(ui.t("login_for_reports"))
    st.stop()

conn = ui.get_conn()
breakdown = reports.category_breakdown(conn, user.id, start, end)
if not breakdown:
    st.info(ui.t("no_chart_data"))
else:
    labels = [ui.category_name(c) for c, _ in breakdown]
    values = [float(to_lira(v)) for _, v in breakdown]
    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.45,
            sort=False,
            marker=dict(colors=PALETTE[: len(labels)], line=dict(color="#ffffff", width=2)),
            textinfo="label+percent",
            textposition="outside",
            customdata=[ui.money(v) for _, v in breakdown],
            hovertemplate="<b>%{label}</b><br>%{customdata}<br>%{percent}<extra></extra>",
        )
    )
    total = sum(v for _, v in breakdown)
    fig.update_layout(
        margin=dict(t=30, b=30, l=10, r=10),
        height=420,
        showlegend=True,
        legend=dict(orientation="h", y=-0.1),
        annotations=[dict(text=f"<b>{ui.money(total)}</b><br>{ui.t('chart_total')}",
                          showarrow=False, font=dict(size=15))],
    )
    ui.style_chart(fig)
    st.plotly_chart(fig, width="stretch", key="category_pie")

st.subheader(ui.t("top_products"))
items = reports.top_items(conn, user.id, start, end, limit=5)
if not items:
    st.info(ui.t("no_item_lines"))
else:
    ui.data_table(
        pd.DataFrame(
            {
                ui.t("col_rank"): range(1, len(items) + 1),
                ui.t("col_product"): [n for n, _ in items],
                ui.t("col_total_spent"): [ui.money(v) for _, v in items],
            }
        ),
        right=(ui.t("col_rank"), ui.t("col_total_spent")),
    )

st.subheader(ui.t("top_stores"))
merchants = reports.top_merchants(conn, user.id, start, end)
if not merchants:
    st.info(ui.t("no_expenses_month"))
else:
    ui.data_table(
        pd.DataFrame(
            {
                ui.t("col_rank"): range(1, len(merchants) + 1),
                ui.t("col_store"): [n for n, _ in merchants],
                ui.t("col_total_spent"): [ui.money(v) for _, v in merchants],
            }
        ),
        right=(ui.t("col_rank"), ui.t("col_total_spent")),
    )

# ---------------------------------------------------------------- monthly budget limits
# Team feature (budgets table + check_budget_status), shown for the current month.

st.subheader(ui.t("budget_heading"))
st.caption(f"{ui.month_label(today)} · {ui.t('budget_hint')}")
ui.show_flash()
limits = repo.list_budgets(conn, user.id, today.year, today.month)
statuses = {s.category: s for s in reports.budget_status(conn, user.id, today)}
spent_by_category = dict(breakdown)
cur = ui.currency()
step, number_format = (1.0, "%.0f") if ui.decimals() == 0 else (0.01, "%.2f")
budget_df = pd.DataFrame(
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
with st.form("budget_form", border=False):
    edited_budgets = st.data_editor(
        budget_df,
        hide_index=True,
        width="stretch",
        num_rows="fixed",
        row_height=ui.TABLE_ROW_HEIGHT,
        disabled=["category", "spent", "remaining", "usage"],
        column_config={
            "key": None,
            "category": st.column_config.TextColumn(ui.t("col_category"), alignment="left"),
            "limit": st.column_config.NumberColumn(
                ui.t("col_budget_limit", symbol=ui.symbol()), min_value=0.0, step=step,
                format=number_format, alignment="right",
            ),
            "spent": st.column_config.TextColumn(ui.t("col_spent"), alignment="right"),
            "remaining": st.column_config.TextColumn(ui.t("col_remaining"), alignment="right"),
            "usage": st.column_config.ProgressColumn(
                ui.t("col_usage"), min_value=0.0, max_value=100.0, format="%.0f%%"
            ),
        },
        key=f"budget_editor_{cur}",  # new editor when the currency changes
    )
    save_budgets = st.form_submit_button(ui.t("save_budgets"), type="primary",
                                         icon=":material/save:")
if save_budgets:
    try:
        changes = {}
        for row in edited_budgets.to_dict("records"):
            value, old_limit = row.get("limit"), limits.get(row["key"], 0)
            if value is None or pd.isna(value):
                new_limit = 0
            elif to_kurus(value) == old_limit:
                continue  # untouched: a saved ₺500.50 shown as ¥501 is kept as it is
            else:
                new_limit = to_minor(value, cur)
            if new_limit < 0:
                raise AppError("err_budget_invalid")
            if new_limit != old_limit:
                changes[row["key"]] = new_limit
        for category, new_limit in changes.items():  # save only if every row is valid
            repo.set_budget(conn, user.id, category, today.year, today.month, new_limit)
    except ValueError as exc:
        st.error(ui.err(exc))
    else:
        ui.flash(ui.t("budgets_saved"))
        st.rerun()
