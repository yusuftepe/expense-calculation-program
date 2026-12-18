"""Data access. Every query is scoped by ``user_id`` so accounts never see each other's data."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from budget import config
from budget.i18n import AppError, Msg

MAX_MERCHANT_LENGTH = 100
MAX_TEXT_LENGTH = 200
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class Income:
    id: int
    income_date: date
    amount_kurus: int
    description: str


@dataclass(frozen=True)
class Expense:
    id: int
    expense_date: date
    merchant: str
    category: str
    amount_kurus: int
    has_receipt: bool = False


@dataclass(frozen=True)
class ExpenseItem:
    name: str
    amount_kurus: int


@dataclass(frozen=True)
class Receipt:
    expense_id: int
    path: Path
    ocr_text: str


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_amount(amount_kurus: int, label: Msg = Msg("lbl_amount")) -> None:
    if not isinstance(amount_kurus, int) or isinstance(amount_kurus, bool):
        raise AppError("err_amount_whole", label=label)
    if amount_kurus <= 0:
        raise AppError("err_amount_positive", label=label)
    if amount_kurus > config.MAX_AMOUNT_KURUS:
        raise AppError("err_amount_large", label=label)


def _check_date(value: date) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise AppError("err_date_invalid")
    if value.year < 2000 or value.year > 2100:
        raise AppError("err_date_range")


def _find_by_key(conn: sqlite3.Connection, table: str, user_id: int, key: str | None) -> int | None:
    if not key:
        return None
    row = conn.execute(
        f"SELECT id FROM {table} WHERE idempotency_key = ? AND user_id = ?", (key, user_id)
    ).fetchone()
    return int(row["id"]) if row else None


# ---------------------------------------------------------------- incomes


def add_income(
    conn: sqlite3.Connection,
    user_id: int,
    income_date: date,
    amount_kurus: int,
    description: str = "",
    idempotency_key: str | None = None,
) -> tuple[int, bool]:
    """Insert an income. Returns (id, created); a repeated idempotency key returns the original."""
    _check_date(income_date)
    _check_amount(amount_kurus)
    description = (description or "").strip()[:MAX_TEXT_LENGTH]
    if idempotency_key:
        row = conn.execute(
            "SELECT id FROM incomes WHERE idempotency_key = ? AND user_id = ?",
            (idempotency_key, user_id),
        ).fetchone()
        if row:
            return int(row["id"]), False
    try:
        cur = conn.execute(
            "INSERT INTO incomes (user_id, income_date, amount_kurus, description,"
            " idempotency_key, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, income_date.isoformat(), amount_kurus, description, idempotency_key,
             _now_utc()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        existing = _find_by_key(conn, "incomes", user_id, idempotency_key)
        if existing is None:
            raise
        return existing, False
    return int(cur.lastrowid), True


def list_incomes(
    conn: sqlite3.Connection, user_id: int, start: date | None = None, end: date | None = None,
    *, limit: int | None = None,
) -> list[Income]:
    """Incomes in [start, end), newest first."""
    sql = "SELECT id, income_date, amount_kurus, description FROM incomes WHERE user_id = ?"
    params: list = [user_id]
    if start:
        sql += " AND income_date >= ?"
        params.append(start.isoformat())
    if end:
        sql += " AND income_date < ?"
        params.append(end.isoformat())
    sql += " ORDER BY income_date DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [
        Income(r["id"], date.fromisoformat(r["income_date"]), r["amount_kurus"], r["description"])
        for r in conn.execute(sql, params)
    ]


def delete_income(conn: sqlite3.Connection, user_id: int, income_id: int) -> bool:
    cur = conn.execute("DELETE FROM incomes WHERE id = ? AND user_id = ?", (income_id, user_id))
    conn.commit()
    return cur.rowcount > 0


def sum_incomes(conn: sqlite3.Connection, user_id: int, start: date, end: date) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_kurus), 0) AS total FROM incomes"
        " WHERE user_id = ? AND income_date >= ? AND income_date < ?",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchone()
    return int(row["total"])


# ---------------------------------------------------------------- expenses


def _validate_expense(
    expense_date: date, merchant: str, category: str, amount_kurus: int, items
) -> tuple[str, list[ExpenseItem]]:
    _check_date(expense_date)
    merchant = (merchant or "").strip()
    if not merchant:
        raise AppError("err_store_required")
    if len(merchant) > MAX_MERCHANT_LENGTH:
        raise AppError("err_store_too_long", count=MAX_MERCHANT_LENGTH)
    if category not in config.CATEGORIES:
        raise AppError("err_category_invalid")
    _check_amount(amount_kurus, Msg("lbl_total_amount"))
    clean_items: list[ExpenseItem] = []
    for item in items or []:
        name = (item.name or "").strip()[:MAX_TEXT_LENGTH]
        if not name:
            raise AppError("err_item_name_required")
        _check_amount(item.amount_kurus, Msg("lbl_amount_for", {"name": name}))
        clean_items.append(ExpenseItem(name, item.amount_kurus))
    return merchant, clean_items


def add_expense(
    conn: sqlite3.Connection,
    user_id: int,
    expense_date: date,
    merchant: str,
    category: str,
    amount_kurus: int,
    items: list[ExpenseItem] | None = None,
    idempotency_key: str | None = None,
    receipt_image: bytes | None = None,
    receipt_extension: str = ".jpg",
    ocr_text: str = "",
) -> tuple[int, bool]:
    """Insert an expense with optional item lines and receipt photo, atomically.

    Returns (expense_id, created). If ``idempotency_key`` was already used by this user,
    nothing is written and the existing id is returned with created=False.
    """
    merchant, clean_items = _validate_expense(expense_date, merchant, category, amount_kurus, items)
    if idempotency_key:
        row = conn.execute(
            "SELECT id FROM expenses WHERE idempotency_key = ? AND user_id = ?",
            (idempotency_key, user_id),
        ).fetchone()
        if row:
            return int(row["id"]), False

    extension = receipt_extension.lower()
    if receipt_image is not None:
        if extension not in ALLOWED_IMAGE_EXTENSIONS:
            raise AppError("err_receipt_type")
        if len(receipt_image) > config.MAX_UPLOAD_BYTES:
            raise AppError("err_receipt_size")

    written: Path | None = None
    try:
        cur = conn.execute(
            "INSERT INTO expenses (user_id, expense_date, merchant, category, amount_kurus,"
            " idempotency_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                expense_date.isoformat(),
                merchant,
                category,
                amount_kurus,
                idempotency_key,
                _now_utc(),
            ),
        )
        expense_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO expense_items (expense_id, user_id, name, amount_kurus) VALUES (?, ?, ?, ?)",
            [(expense_id, user_id, i.name, i.amount_kurus) for i in clean_items],
        )
        if receipt_image is not None:
            relative = f"{user_id}/{uuid.uuid4().hex}{extension}"
            written = config.receipts_dir() / relative
            written.parent.mkdir(parents=True, exist_ok=True)
            written.write_bytes(receipt_image)
            conn.execute(
                "INSERT INTO receipts (user_id, expense_id, file_name, ocr_text, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (user_id, expense_id, relative, ocr_text or "", _now_utc()),
            )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        if written is not None and written.exists():
            written.unlink()
        if isinstance(exc, sqlite3.IntegrityError):
            existing = _find_by_key(conn, "expenses", user_id, idempotency_key)
            if existing is not None:
                return existing, False
        raise
    return expense_id, True


_EXPENSE_SELECT = (
    "SELECT e.id, e.expense_date, e.merchant, e.category, e.amount_kurus,"
    " (r.id IS NOT NULL) AS has_receipt"
    " FROM expenses e LEFT JOIN receipts r ON r.expense_id = e.id AND r.user_id = e.user_id"
    " WHERE e.user_id = ?"
)


def _row_to_expense(r: sqlite3.Row) -> Expense:
    return Expense(
        r["id"],
        date.fromisoformat(r["expense_date"]),
        r["merchant"],
        r["category"],
        r["amount_kurus"],
        bool(r["has_receipt"]),
    )


def list_expenses(
    conn: sqlite3.Connection,
    user_id: int,
    start: date | None = None,
    end: date | None = None,
    category: str | None = None,
    *, limit: int | None = None,
) -> list[Expense]:
    """Expenses in [start, end), optionally one category, newest first."""
    sql = _EXPENSE_SELECT
    params: list = [user_id]
    if start:
        sql += " AND e.expense_date >= ?"
        params.append(start.isoformat())
    if end:
        sql += " AND e.expense_date < ?"
        params.append(end.isoformat())
    if category:
        sql += " AND e.category = ?"
        params.append(category)
    sql += " ORDER BY e.expense_date DESC, e.id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [_row_to_expense(r) for r in conn.execute(sql, params)]


def get_expense(conn: sqlite3.Connection, user_id: int, expense_id: int) -> Expense | None:
    row = conn.execute(_EXPENSE_SELECT + " AND e.id = ?", (user_id, expense_id)).fetchone()
    return _row_to_expense(row) if row else None


def get_expense_items(conn: sqlite3.Connection, user_id: int, expense_id: int) -> list[ExpenseItem]:
    rows = conn.execute(
        "SELECT name, amount_kurus FROM expense_items WHERE user_id = ? AND expense_id = ?"
        " ORDER BY id",
        (user_id, expense_id),
    )
    return [ExpenseItem(r["name"], r["amount_kurus"]) for r in rows]


def items_by_expense(conn: sqlite3.Connection, user_id: int, expenses: list[Expense]):
    """Load visible line items in batches within SQLite's parameter limit."""
    grouped = {expense.id: [] for expense in expenses}
    ids = list(grouped)
    for offset in range(0, len(ids), 500):
        batch = ids[offset:offset + 500]
        placeholders = ",".join("?" for _ in batch)
        rows = conn.execute(
            "SELECT expense_id, name, amount_kurus FROM expense_items "
            f"WHERE user_id = ? AND expense_id IN ({placeholders}) ORDER BY id",
            (user_id, *batch),
        )
        for row in rows:
            grouped[row["expense_id"]].append(ExpenseItem(row["name"], row["amount_kurus"]))
    return grouped


def list_items_in_range(
    conn: sqlite3.Connection, user_id: int, start: date, end: date
) -> list[ExpenseItem]:
    rows = conn.execute(
        "SELECT i.name, i.amount_kurus FROM expense_items i"
        " JOIN expenses e ON e.id = i.expense_id AND e.user_id = i.user_id"
        " WHERE i.user_id = ? AND e.expense_date >= ? AND e.expense_date < ? ORDER BY i.id",
        (user_id, start.isoformat(), end.isoformat()),
    )
    return [ExpenseItem(r["name"], r["amount_kurus"]) for r in rows]


def sum_expenses(conn: sqlite3.Connection, user_id: int, start: date, end: date) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_kurus), 0) AS total FROM expenses"
        " WHERE user_id = ? AND expense_date >= ? AND expense_date < ?",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchone()
    return int(row["total"])


def get_receipt(conn: sqlite3.Connection, user_id: int, expense_id: int) -> Receipt | None:
    row = conn.execute(
        "SELECT expense_id, file_name, ocr_text FROM receipts WHERE user_id = ? AND expense_id = ?",
        (user_id, expense_id),
    ).fetchone()
    if row is None:
        return None
    return Receipt(row["expense_id"], config.receipts_dir() / row["file_name"], row["ocr_text"])


def delete_expense(conn: sqlite3.Connection, user_id: int, expense_id: int) -> bool:
    """Delete one of the user's expenses, its item lines and its receipt photo."""
    receipt = get_receipt(conn, user_id, expense_id)
    cur = conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id))
    conn.commit()
    if cur.rowcount and receipt is not None and receipt.path.exists():
        receipt.path.unlink()
    return cur.rowcount > 0


# ---------------------------------------------------------------- monthly budgets
# Adapted from the team's backend/services/expense_service.py (set_monthly_budget /
# get_monthly_budgets), with limits stored per user in kuruş.


def set_budget(
    conn: sqlite3.Connection, user_id: int, category: str, year: int, month: int,
    limit_kurus: int | None,
) -> None:
    save_budgets(conn, user_id, year, month, {category: limit_kurus})


def save_budgets(conn, user_id, year, month, changes: dict[str, int | None]) -> None:
    """Apply all changed limits in a single transaction."""
    with conn:
        for category, amount in changes.items():
            _write_budget(conn, user_id, category, year, month, amount)


def _write_budget(conn, user_id, category, year, month, limit_kurus):
    """Create/update the user's limit for one category and month; 0 or None removes it."""
    if category not in config.CATEGORIES:
        raise AppError("err_category_invalid")
    if not (2000 <= int(year) <= 2100 and 1 <= int(month) <= 12):
        raise AppError("err_date_range")
    if not limit_kurus:
        conn.execute(
            "DELETE FROM budgets WHERE user_id = ? AND category = ? AND year = ? AND month = ?",
            (user_id, category, year, month),
        )
        return
    if not isinstance(limit_kurus, int) or limit_kurus < 0 or limit_kurus > config.MAX_AMOUNT_KURUS:
        raise AppError("err_budget_invalid")
    conn.execute(
        "INSERT INTO budgets (user_id, category, year, month, limit_kurus) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(user_id, category, year, month) DO UPDATE SET limit_kurus = excluded.limit_kurus",
        (user_id, category, year, month, limit_kurus),
    )


def list_budgets(conn: sqlite3.Connection, user_id: int, year: int, month: int) -> dict[str, int]:
    """{category: limit_kurus} of the user's limits for one month."""
    rows = conn.execute(
        "SELECT category, limit_kurus FROM budgets WHERE user_id = ? AND year = ? AND month = ?",
        (user_id, year, month),
    )
    return {r["category"]: int(r["limit_kurus"]) for r in rows}


def update_income(conn, user_id: int, original: Income, day: date, amount: int, description: str):
    _check_date(day)
    _check_amount(amount)
    with conn:
        result = conn.execute(
            "UPDATE incomes SET income_date=?, amount_kurus=?, description=?"
            " WHERE id=? AND user_id=? AND income_date=? AND amount_kurus=? AND description=?",
            (day.isoformat(), amount, description.strip()[:MAX_TEXT_LENGTH], original.id, user_id,
             original.income_date.isoformat(), original.amount_kurus, original.description),
        )
        if not result.rowcount:
            raise AppError("record_changed")


def update_expense(conn, user_id: int, original: Expense, day: date, merchant: str,
                   category: str, amount: int, items: list[ExpenseItem], original_items):
    merchant, items = _validate_expense(day, merchant, category, amount, items)
    with conn:
        result = conn.execute(
            "UPDATE expenses SET expense_date=?, merchant=?, category=?, amount_kurus=?"
            " WHERE id=? AND user_id=? AND expense_date=? AND merchant=? AND category=? AND amount_kurus=?",
            (day.isoformat(), merchant, category, amount, original.id, user_id,
             original.expense_date.isoformat(), original.merchant, original.category, original.amount_kurus),
        )
        if not result.rowcount or get_expense_items(conn, user_id, original.id) != original_items:
            raise AppError("record_changed")
        if items != original_items:
            conn.execute("DELETE FROM expense_items WHERE user_id=? AND expense_id=?", (user_id, original.id))
            conn.executemany(
                "INSERT INTO expense_items (expense_id,user_id,name,amount_kurus) VALUES (?,?,?,?)",
                [(original.id, user_id, item.name, item.amount_kurus) for item in items],
            )
