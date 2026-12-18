"""Aggregations computed from a user's real records."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from budget import repository as repo
from budget.timeutil import format_date, format_month, month_bounds


@dataclass(frozen=True)
class MonthSummary:
    income_kurus: int
    expense_kurus: int

    @property
    def balance_kurus(self) -> int:
        return self.income_kurus - self.expense_kurus


@dataclass(frozen=True)
class TrendPoint:
    period_start: date
    label: str
    amount_kurus: int


def today_total(conn: sqlite3.Connection, user_id: int, today: date) -> int:
    return repo.sum_expenses(conn, user_id, today, today + timedelta(days=1))


def month_summary(conn: sqlite3.Connection, user_id: int, today: date) -> MonthSummary:
    start, end = month_bounds(today)
    return MonthSummary(
        repo.sum_incomes(conn, user_id, start, end), repo.sum_expenses(conn, user_id, start, end)
    )


def transaction_months(conn: sqlite3.Connection, user_id: int) -> list[date]:
    """Months containing either an income or an expense for this account."""
    rows = conn.execute(
        "SELECT substr(income_date, 1, 7) AS period FROM incomes WHERE user_id = ?"
        " UNION SELECT substr(expense_date, 1, 7) FROM expenses WHERE user_id = ?"
        " ORDER BY period DESC",
        (user_id, user_id),
    )
    return [date.fromisoformat(f"{row['period']}-01") for row in rows]


def category_breakdown(
    conn: sqlite3.Connection, user_id: int, start: date, end: date
) -> list[tuple[str, int]]:
    """(category, total) for categories with spending, largest first."""
    rows = conn.execute(
        "SELECT category, SUM(amount_kurus) AS total FROM expenses"
        " WHERE user_id = ? AND expense_date >= ? AND expense_date < ?"
        " GROUP BY category HAVING total > 0 ORDER BY total DESC, category",
        (user_id, start.isoformat(), end.isoformat()),
    )
    return [(r["category"], int(r["total"])) for r in rows]


def _normalise(name: str) -> str:
    return " ".join(name.split()).casefold()


def _group_totals(pairs: list[tuple[str, int]], limit: int | None) -> list[tuple[str, int]]:
    """Sum amounts per normalised name; the first-recorded spelling is used as the label."""
    totals: dict[str, int] = defaultdict(int)
    display: dict[str, str] = {}
    for name, amount in pairs:
        key = _normalise(name)
        if not key:
            continue
        totals[key] += amount
        display.setdefault(key, " ".join(name.split()))
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    if limit is not None:
        ranked = ranked[:limit]
    return [(display[k], v) for k, v in ranked]


def top_items(
    conn: sqlite3.Connection, user_id: int, start: date, end: date, limit: int = 5
) -> list[tuple[str, int]]:
    """Products whose line totals sum highest in [start, end) (case/whitespace-insensitive)."""
    items = repo.list_items_in_range(conn, user_id, start, end)
    return _group_totals([(i.name, i.amount_kurus) for i in items], limit)


def top_merchants(
    conn: sqlite3.Connection, user_id: int, start: date | None = None, end: date | None = None
) -> list[tuple[str, int]]:
    """Rank merchants by total spending, optionally within a date range."""
    expenses = sorted(repo.list_expenses(conn, user_id, start, end), key=lambda e: e.id)
    return _group_totals([(e.merchant, e.amount_kurus) for e in expenses], None)


def spending_trend(conn: sqlite3.Connection, user_id: int, granularity: str,
                   start: date | None = None, end: date | None = None) -> list[TrendPoint]:
    """Total spending per calendar day or month, in chronological order."""
    if granularity not in ("day", "month"):
        raise ValueError("granularity must be 'day' or 'month'")
    query = "SELECT expense_date, SUM(amount_kurus) AS total FROM expenses WHERE user_id = ?"
    params = [user_id]
    if start:
        query += " AND expense_date >= ?"
        params.append(start.isoformat())
    if end:
        query += " AND expense_date < ?"
        params.append(end.isoformat())
    rows = conn.execute(query + " GROUP BY expense_date ORDER BY expense_date", params)
    totals: dict[date, int] = defaultdict(int)
    for r in rows:
        day = date.fromisoformat(r["expense_date"])
        key = day if granularity == "day" else day.replace(day=1)
        totals[key] += int(r["total"])
    fmt = format_date if granularity == "day" else format_month
    return [TrendPoint(k, fmt(k), totals[k]) for k in sorted(totals)]


def expenses_on_day(conn: sqlite3.Connection, user_id: int, day: date) -> list[repo.Expense]:
    return repo.list_expenses(conn, user_id, day, day + timedelta(days=1))


@dataclass(frozen=True)
class BudgetStatus:
    """One category's monthly limit compared with the spending (team's check_budget_status)."""

    category: str
    limit_kurus: int
    spent_kurus: int

    @property
    def remaining_kurus(self) -> int:
        return self.limit_kurus - self.spent_kurus

    @property
    def exceeded(self) -> bool:
        return self.spent_kurus > self.limit_kurus

    @property
    def usage_percent(self) -> float:
        return round(self.spent_kurus / self.limit_kurus * 100, 1) if self.limit_kurus else 0.0


def budget_status(conn: sqlite3.Connection, user_id: int, today: date) -> list[BudgetStatus]:
    """Status of every category that has a limit this month, in category order."""
    from budget.config import CATEGORIES

    limits = repo.list_budgets(conn, user_id, today.year, today.month)
    if not limits:
        return []
    start, end = month_bounds(today)
    spent = dict(category_breakdown(conn, user_id, start, end))
    return [BudgetStatus(c, limits[c], spent.get(c, 0)) for c in CATEGORIES if c in limits]
