"""SQLite connection, schema and small in-place migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from budget.config import CATEGORIES, LEGACY_CATEGORY_MAP

_CATEGORY_LIST = ", ".join("'" + c.replace("'", "''") + "'" for c in CATEGORIES)
_CATEGORY_CHECK = f"CHECK (category IN ({_CATEGORY_LIST}))"

EXPENSES_TABLE = f"""
CREATE TABLE IF NOT EXISTS {{name}} (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expense_date    TEXT    NOT NULL,              -- ISO YYYY-MM-DD (Istanbul calendar day)
    merchant        TEXT    NOT NULL,
    category        TEXT    NOT NULL {_CATEGORY_CHECK},
    amount_kurus    INTEGER NOT NULL CHECK (amount_kurus > 0),
    idempotency_key TEXT    UNIQUE,
    created_at      TEXT    NOT NULL
);
"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS incomes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    income_date     TEXT    NOT NULL,              -- ISO YYYY-MM-DD (Istanbul calendar day)
    amount_kurus    INTEGER NOT NULL CHECK (amount_kurus > 0),
    description     TEXT    NOT NULL DEFAULT '',
    idempotency_key TEXT    UNIQUE,
    created_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_incomes_user_date ON incomes(user_id, income_date);
{EXPENSES_TABLE.format(name="expenses")}
CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses(user_id, expense_date);

CREATE TABLE IF NOT EXISTS expense_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_id   INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT    NOT NULL,
    amount_kurus INTEGER NOT NULL CHECK (amount_kurus > 0)
);
CREATE INDEX IF NOT EXISTS idx_items_expense ON expense_items(expense_id);

CREATE TABLE IF NOT EXISTS receipts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expense_id  INTEGER NOT NULL UNIQUE REFERENCES expenses(id) ON DELETE CASCADE,
    file_name   TEXT    NOT NULL,
    ocr_text    TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);

-- Monthly budget limit per category (team's budgets feature), one row per user/category/month.
CREATE TABLE IF NOT EXISTS budgets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category    TEXT    NOT NULL {_CATEGORY_CHECK},
    year        INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    month       INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    limit_kurus INTEGER NOT NULL CHECK (limit_kurus > 0),
    UNIQUE (user_id, category, year, month)
);
"""


def _migrate_expense_categories(conn: sqlite3.Connection) -> None:
    """Rebuild 'expenses' once if it still has the old 7-category CHECK; maps old values.

    Follows SQLite's documented table-rebuild procedure with foreign keys switched off, so
    item lines and receipts that reference expenses are kept untouched.
    """
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='expenses'").fetchone()
    if row is None or _CATEGORY_CHECK in row[0]:
        return
    cases = " ".join(
        "WHEN '" + old.replace("'", "''") + "' THEN '" + new.replace("'", "''") + "'"
        for old, new in LEGACY_CATEGORY_MAP.items()
    )
    fallback = CATEGORIES[0].replace("'", "''")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute("DROP TABLE IF EXISTS expenses_new")
        conn.execute(EXPENSES_TABLE.format(name="expenses_new"))
        conn.execute(
            "INSERT INTO expenses_new (id, user_id, expense_date, merchant, category, amount_kurus,"
            " idempotency_key, created_at) SELECT id, user_id, expense_date, merchant,"
            f" CASE WHEN category IN ({_CATEGORY_LIST}) THEN category"
            f" ELSE CASE category {cases} ELSE '{fallback}' END END,"
            " amount_kurus, idempotency_key, created_at FROM expenses"
        )
        conn.execute("DROP TABLE expenses")
        conn.execute("ALTER TABLE expenses_new RENAME TO expenses")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses(user_id, expense_date)"
        )
        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise sqlite3.IntegrityError(f"Foreign key problems after migration: {problems[:3]}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a connection with foreign keys enabled and ensure the schema exists."""
    conn = sqlite3.connect(str(path), check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}\nCOMMIT;")
        _migrate_expense_categories(conn)
    except Exception:
        conn.close()
        raise
    return conn
