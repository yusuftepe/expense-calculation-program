"""Aylık gelir, gider, bütçe ve harcama raporları."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from budget import repository as repo
from budget.config import CATEGORIES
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
    income = repo.sum_incomes(conn, user_id, start, end)
    expenses = repo.sum_expenses(conn, user_id, start, end)
    return MonthSummary(income, expenses)


def transaction_months(conn: sqlite3.Connection, user_id: int) -> list[date]:
    """Gelir veya gider kaydı olan ayları en yeniden eskiye getir."""
    rows = conn.execute(
        "SELECT substr(income_date, 1, 7) AS period FROM incomes WHERE user_id = ?"
        " UNION SELECT substr(expense_date, 1, 7) FROM expenses WHERE user_id = ?"
        " ORDER BY period DESC",
        (user_id, user_id),
    )
    months = []
    for row in rows:
        first_day = row["period"] + "-01"
        months.append(date.fromisoformat(first_day))
    return months


def category_breakdown(
    conn: sqlite3.Connection, user_id: int, start: date, end: date
) -> list[tuple[str, int]]:
    """Seçilen dönemdeki harcamaları kategoriye göre topla."""
    rows = conn.execute(
        "SELECT category, SUM(amount_kurus) AS total FROM expenses"
        " WHERE user_id = ? AND expense_date >= ? AND expense_date < ?"
        " GROUP BY category HAVING total > 0 ORDER BY total DESC, category",
        (user_id, start.isoformat(), end.isoformat()),
    )
    categories = []
    for row in rows:
        categories.append((row["category"], int(row["total"])))
    return categories


def _group_totals(pairs: list[tuple[str, int]], limit: int | None) -> list[tuple[str, int]]:
    """Aynı ürün veya mağazanın kayıtlarını birleştirip tutara göre sırala."""
    totals = {}
    labels = {}
    for name, amount in pairs:
        name = " ".join(name.split())
        if not name:
            continue
        # Büyük/küçük harf farkını yok say, ekranda ilk yazımı göster.
        key = name.casefold()
        if key not in totals:
            totals[key] = 0
            labels[key] = name
        totals[key] += amount

    # Tutarlar eşitse alfabetik sıra korunur.
    names = sorted(totals)
    names.sort(key=totals.get, reverse=True)
    if limit is not None:
        names = names[:limit]

    result = []
    for key in names:
        result.append((labels[key], totals[key]))
    return result


def top_items(
    conn: sqlite3.Connection, user_id: int, start: date, end: date, limit: int = 5
) -> list[tuple[str, int]]:
    items = repo.list_items_in_range(conn, user_id, start, end)
    prices = []
    for item in items:
        prices.append((item.name, item.amount_kurus))
    return _group_totals(prices, limit)


def top_merchants(
    conn: sqlite3.Connection, user_id: int, start: date | None = None, end: date | None = None
) -> list[tuple[str, int]]:
    expenses = repo.list_expenses(conn, user_id, start, end)
    # Aynı mağaza farklı yazıldıysa ilk kayıttaki adı kullan.
    def record_id(expense):
        return expense.id

    expenses.sort(key=record_id)
    purchases = []
    for expense in expenses:
        purchases.append((expense.merchant, expense.amount_kurus))
    return _group_totals(purchases, None)


def spending_trend(conn: sqlite3.Connection, user_id: int, granularity: str,
                   start: date | None = None, end: date | None = None) -> list[TrendPoint]:
    """Günlük harcamaları istenirse ay bazında birleştir."""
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
    totals = {}
    for row in rows:
        period = date.fromisoformat(row["expense_date"])
        if granularity == "month":
            # Aynı aydaki günleri tek anahtarda topluyoruz.
            period = period.replace(day=1)
        if period not in totals:
            totals[period] = 0
        totals[period] += int(row["total"])

    points = []
    for period, amount in totals.items():
        if granularity == "month":
            label = format_month(period)
        else:
            label = format_date(period)
        points.append(TrendPoint(period, label, amount))
    return points


def expenses_on_day(conn: sqlite3.Connection, user_id: int, day: date) -> list[repo.Expense]:
    return repo.list_expenses(conn, user_id, day, day + timedelta(days=1))


@dataclass(frozen=True)
class BudgetStatus:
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
        if not self.limit_kurus:
            return 0.0
        percent = self.spent_kurus / self.limit_kurus * 100
        return round(percent, 1)


def budget_status(conn: sqlite3.Connection, user_id: int, today: date) -> list[BudgetStatus]:
    """Yalnızca limit belirlenen kategorileri göster."""
    limits = repo.list_budgets(conn, user_id, today.year, today.month)
    if not limits:
        return []
    start, end = month_bounds(today)
    spent = {}
    for category, amount in category_breakdown(conn, user_id, start, end):
        spent[category] = amount

    results = []
    for category in CATEGORIES:
        if category in limits:
            amount = spent.get(category, 0)
            results.append(BudgetStatus(category, limits[category], amount))
    return results
