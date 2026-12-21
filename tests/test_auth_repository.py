from datetime import date

import pytest

from budget import config
from budget import repository as repo
from budget.auth import AuthError, authenticate, register_user
from budget.db import connect
from budget.i18n import AppError
from budget.repository import ExpenseItem

D = date(2026, 11, 15)
PNG = b"\x89PNG\r\n\x1a\nfake-but-bytes"


# ---------------------------------------------------------------- auth


def test_password_is_hashed_not_plain(conn, alice):
    stored = conn.execute("SELECT password_hash FROM users WHERE id = ?", (alice.id,)).fetchone()[0]
    assert "password-a1" not in stored
    assert stored.startswith("$2")  # bcrypt


def test_login_success_and_failures(conn, alice):
    assert authenticate(conn, "alice", "password-a1").id == alice.id
    assert authenticate(conn, "ALICE", "password-a1").id == alice.id  # case-insensitive username
    with pytest.raises(AuthError):
        authenticate(conn, "alice", "wrong-password")
    with pytest.raises(AuthError):
        authenticate(conn, "nobody", "password-a1")


def test_duplicate_username_rejected(conn, alice):
    with pytest.raises(AuthError, match="taken"):
        register_user(conn, "Alice", "Other", "password-x1", "password-x1")


@pytest.mark.parametrize(
    "username, name, pw, confirm, msg",
    [
        ("ab", "A", "password1", "password1", "Username"),
        ("bad name", "A", "password1", "password1", "Username"),
        ("valid", "", "password1", "password1", "name"),
        ("valid", "A", "short", "short", "at least"),
        ("valid", "A", "password1", "password2", "match"),
    ],
)
def test_registration_validation(conn, username, name, pw, confirm, msg):
    with pytest.raises(AuthError, match=msg):
        register_user(conn, username, name, pw, confirm)


# ---------------------------------------------------------------- isolation


def test_accounts_cannot_see_each_others_data(conn, alice, bob):
    a_exp, _ = repo.add_expense(
        conn, alice.id, D, "Alice Market", "Food", 1000, [ExpenseItem("Bread", 1000)],
    )
    add_old_receipt(conn, alice.id, a_exp)
    repo.add_income(conn, alice.id, D, 50000, "Salary")
    b_exp, _ = repo.add_expense(conn, bob.id, D, "Bob Store", "Electronics", 2000)

    assert [e.merchant for e in repo.list_expenses(conn, alice.id)] == ["Alice Market"]
    assert [e.merchant for e in repo.list_expenses(conn, bob.id)] == ["Bob Store"]
    assert repo.list_incomes(conn, bob.id) == []
    # Direct lookups by id are scoped too
    assert repo.get_expense(conn, bob.id, a_exp) is None
    assert repo.get_receipt(conn, bob.id, a_exp) is None
    assert repo.get_expense_items(conn, bob.id, a_exp) == []
    assert repo.list_items_in_range(conn, bob.id, D, date(2026, 12, 1)) == []
    assert repo.sum_expenses(conn, bob.id, D, date(2026, 12, 1)) == 2000
    assert repo.sum_incomes(conn, bob.id, D, date(2026, 12, 1)) == 0
    # Bob cannot delete Alice's records
    assert repo.delete_expense(conn, bob.id, a_exp) is False
    assert repo.get_expense(conn, alice.id, a_exp) is not None
    assert repo.get_receipt(conn, alice.id, a_exp).path.exists()


def add_old_receipt(conn, user_id, expense_id):
    # Eski sürümden kalmış fişi yalnızca geçici test klasöründe oluştur.
    name = f"{user_id}/old.png"
    path = config.receipts_dir() / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(PNG)
    with conn:
        conn.execute(
            "INSERT INTO receipts (user_id, expense_id, file_name, ocr_text, created_at)"
            " VALUES (?, ?, ?, ?, ?)", (user_id, expense_id, name, "old", D.isoformat())
        )
    return path


# ---------------------------------------------------------------- persistence


def test_data_persists_after_reconnect(isolated_data_dir):
    first = connect(config.db_path())
    user = register_user(first, "carol", "Carol", "password-c3", "password-c3")
    repo.add_expense(first, user.id, D, "Market", "Food", 4590)
    repo.add_income(first, user.id, D, 100000, "Salary")
    first.close()

    second = connect(config.db_path())
    again = authenticate(second, "carol", "password-c3")
    assert again.id == user.id
    assert [e.amount_kurus for e in repo.list_expenses(second, user.id)] == [4590]
    assert [i.amount_kurus for i in repo.list_incomes(second, user.id)] == [100000]
    second.close()


# ---------------------------------------------------------------- idempotency & delete


def test_same_idempotency_key_creates_one_expense(conn, alice):
    first = repo.add_expense(conn, alice.id, D, "M", "Food", 500, [ExpenseItem("A", 500)],
                             idempotency_key="k1")
    second = repo.add_expense(conn, alice.id, D, "M", "Food", 500, [ExpenseItem("A", 500)],
                              idempotency_key="k1")
    assert first == (first[0], True)
    assert second == (first[0], False)
    assert len(repo.list_expenses(conn, alice.id)) == 1
    assert not repo.get_receipt(conn, alice.id, first[0])
    assert len(repo.get_expense_items(conn, alice.id, first[0])) == 1


def test_same_idempotency_key_creates_one_income(conn, alice):
    assert repo.add_income(conn, alice.id, D, 100, idempotency_key="i1")[1] is True
    assert repo.add_income(conn, alice.id, D, 100, idempotency_key="i1")[1] is False
    assert len(repo.list_incomes(conn, alice.id)) == 1


def test_delete_expense_removes_items_and_photo(conn, alice):
    exp_id, _ = repo.add_expense(conn, alice.id, D, "M", "Food", 500, [ExpenseItem("A", 500)])
    path = add_old_receipt(conn, alice.id, exp_id)
    assert repo.delete_expense(conn, alice.id, exp_id) is True
    assert not path.exists()
    assert conn.execute("SELECT COUNT(*) FROM expense_items").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 0


def test_delete_income(conn, alice, bob):
    inc_id, _ = repo.add_income(conn, alice.id, D, 100)
    assert repo.delete_income(conn, bob.id, inc_id) is False
    assert repo.delete_income(conn, alice.id, inc_id) is True
    assert repo.list_incomes(conn, alice.id) == []


def test_old_photo_delete_failure_keeps_expense(conn, alice, monkeypatch, caplog):
    exp_id, _ = repo.add_expense(conn, alice.id, D, "Market", "Food", 500)
    path = add_old_receipt(conn, alice.id, exp_id)

    def deny_delete(self, missing_ok=False):
        raise PermissionError("private file name")

    monkeypatch.setattr(type(path), "unlink", deny_delete)
    with pytest.raises(AppError) as err:
        repo.delete_expense(conn, alice.id, exp_id)
    assert err.value.key == "storage_error"
    assert "private file name" not in caplog.text
    assert repo.get_expense(conn, alice.id, exp_id).has_receipt
    assert path.exists()


def test_missing_old_photo_allows_delete(conn, alice):
    exp_id, _ = repo.add_expense(conn, alice.id, D, "Market", "Food", 500)
    add_old_receipt(conn, alice.id, exp_id).unlink()
    assert repo.delete_expense(conn, alice.id, exp_id)


def test_locked_write_can_be_retried(conn, alice, caplog):
    other = connect(config.db_path())
    conn.execute("PRAGMA busy_timeout = 0")
    try:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(AppError) as err:
            repo.add_income(conn, alice.id, D, 100, "private description")
        assert err.value.key == "storage_error"
        assert "SQLITE_BUSY" in caplog.text
        assert "private description" not in caplog.text
        assert not conn.in_transaction
    finally:
        other.close()
    repo.add_income(conn, alice.id, D, 100)
    assert len(repo.list_incomes(conn, alice.id)) == 1


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "kwargs, msg",
    [
        (dict(merchant=""), "store"),
        (dict(merchant="x" * 101), "at most"),
        (dict(category="Bills"), "category"),
        (dict(amount_kurus=0), "greater"),
        (dict(amount_kurus=-5), "greater"),
        (dict(amount_kurus=12.5), "whole number"),
        (dict(expense_date=date(1999, 12, 31)), "between"),
        (dict(items=[ExpenseItem("", 100)]), "product name"),
        (dict(items=[ExpenseItem("Milk", 0)]), "greater"),
    ],
)
def test_expense_validation(conn, alice, kwargs, msg):
    args = dict(expense_date=D, merchant="M", category="Food", amount_kurus=100, items=None)
    args.update(kwargs)
    with pytest.raises(ValueError, match=msg):
        repo.add_expense(conn, alice.id, **args)


def test_expenses_sorted_newest_first(conn, alice):
    repo.add_expense(conn, alice.id, date(2026, 11, 1), "Old", "Food", 100)
    repo.add_expense(conn, alice.id, date(2026, 11, 20), "New", "Food", 100)
    repo.add_expense(conn, alice.id, date(2026, 11, 10), "Mid", "Food", 100)
    assert [e.merchant for e in repo.list_expenses(conn, alice.id, category="Food")] == [
        "New", "Mid", "Old",
    ]
    assert repo.list_expenses(conn, alice.id, category="Health") == []


def test_invalid_budget_keeps_old_limit(conn, alice):
    repo.set_budget(conn, alice.id, "Food", 2026, 11, 50000)
    for value in (False, True, "", 0.0, 1.5, -1, config.MAX_AMOUNT_KURUS + 1):
        with pytest.raises(AppError) as err:
            repo.set_budget(conn, alice.id, "Food", 2026, 11, value)
        assert err.value.key == "err_budget_invalid"
        assert repo.list_budgets(conn, alice.id, 2026, 11) == {"Food": 50000}
    repo.set_budget(conn, alice.id, "Food", 2026, 11, None)
    assert repo.list_budgets(conn, alice.id, 2026, 11) == {}


def test_update_income_checks_owner_and_old_values(conn, alice, bob):
    repo.add_income(conn, alice.id, D, 100, "Old")
    original = repo.list_incomes(conn, alice.id)[0]
    with pytest.raises(AppError):
        repo.update_income(conn, bob.id, original, D, 300, "Other")
    repo.update_income(conn, alice.id, original, D, 200, "New")
    with pytest.raises(AppError) as err:
        repo.update_income(conn, alice.id, original, D, 400, "Stale")
    assert err.value.key == "record_changed"
    assert repo.list_incomes(conn, alice.id) == [repo.Income(original.id, D, 200, "New")]


def test_update_expense_checks_owner_and_stale_items(conn, alice, bob):
    old = [ExpenseItem("Bread", 500)]
    new = [ExpenseItem("Milk", 500)]
    exp_id, _ = repo.add_expense(conn, alice.id, D, "Market", "Food", 500, old)
    original = repo.get_expense(conn, alice.id, exp_id)
    with pytest.raises(AppError):
        repo.update_expense(conn, bob.id, original, D, "Other", "Food", 500, new, old)
    repo.update_expense(conn, alice.id, original, D, "Market", "Food", 500, new, old)
    # İkinci ekran eski ürünleri görüyor. Mağaza değişikliği de geri alınmalı.
    with pytest.raises(AppError) as err:
        repo.update_expense(conn, alice.id, original, D, "Stale", "Food", 500, old, old)
    assert err.value.key == "record_changed"
    assert repo.get_expense(conn, alice.id, exp_id) == original
    assert repo.get_expense_items(conn, alice.id, exp_id) == new


def test_item_save_failure_rolls_back_expense(conn, alice, monkeypatch, caplog):
    def fail_save(*args):
        raise RuntimeError("private product name")

    monkeypatch.setattr(repo, "_insert_items", fail_save)
    with pytest.raises(RuntimeError):
        repo.add_expense(conn, alice.id, D, "Market", "Food", 500, [ExpenseItem("Milk", 500)])
    assert repo.list_expenses(conn, alice.id) == []
    assert "RuntimeError" in caplog.text
    assert "private product name" not in caplog.text


@pytest.mark.parametrize("year, month", [(2026, True), (2026, 1.5), (2026.5, 1), (None, 1)])
def test_invalid_budget_period(conn, alice, year, month):
    with pytest.raises(AppError) as err:
        repo.set_budget(conn, alice.id, "Food", year, month, 500)
    assert err.value.key == "err_date_range"
