"""Kullanıcı kaydı, parola kontrolü ve giriş denemeleri."""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import bcrypt

from budget.i18n import AppError

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72  # bcrypt limit

# Aynı kullanıcı adına ait denemeler tüm oturumlarda birlikte sayılır.
MAX_FAILED_ATTEMPTS: int = 5
LOCKOUT_DURATION_SECONDS: int = 60
_failed_attempts: dict[str, dict[str, float]] = {}
_attempts_lock = threading.Lock()


class AuthError(AppError):
    """Kayıt veya giriş sırasında kullanıcıya gösterilen hata."""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    display_name: str


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        entered = password.encode("utf-8")
        saved = password_hash.encode("ascii")
        return bcrypt.checkpw(entered, saved)
    except ValueError:
        return False


def validate_registration(username: str, display_name: str, password: str, confirm: str) -> None:
    if not USERNAME_RE.match(username or ""):
        raise AuthError("err_username_rule")
    display_name = (display_name or "").strip()
    if not display_name:
        raise AuthError("err_name_required")
    if len(display_name) > 50:
        raise AuthError("err_name_too_long")
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise AuthError("err_password_short", count=MIN_PASSWORD_LENGTH)
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise AuthError("err_password_long")
    if password != confirm:
        raise AuthError("err_password_mismatch")


def register_user(
    conn: sqlite3.Connection, username: str, display_name: str, password: str, confirm: str
) -> User:
    username = (username or "").strip()
    validate_registration(username, display_name, password, confirm)
    try:
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, created_at)"
            " VALUES (?, ?, ?, ?)",
            (
                username,
                display_name.strip(),
                hash_password(password),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise AuthError("err_username_taken") from exc
    return User(id=int(cur.lastrowid), username=username, display_name=display_name.strip())


def _attempt_key(username: str) -> str:
    return (username or "").strip().casefold()


def _check_rate_limit(key: str) -> None:
    with _attempts_lock:
        state = _failed_attempts.get(key)
        if not state or not state["locked_until"]:
            return

        remaining = state["locked_until"] - time.time()
        if remaining > 0:
            seconds = max(1, round(remaining))
            raise AuthError("err_too_many_attempts", seconds=seconds)
        del _failed_attempts[key]


def _record_failed_attempt(key: str) -> None:
    with _attempts_lock:
        if key not in _failed_attempts:
            _failed_attempts[key] = {"count": 0, "locked_until": 0.0}
        state = _failed_attempts[key]
        state["count"] += 1
        if state["count"] >= MAX_FAILED_ATTEMPTS:
            state["locked_until"] = time.time() + LOCKOUT_DURATION_SECONDS


def reset_failed_attempts(username: str | None = None) -> None:
    with _attempts_lock:
        if username is None:
            _failed_attempts.clear()
        else:
            _failed_attempts.pop(_attempt_key(username), None)


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> User:
    key = _attempt_key(username)
    _check_rate_limit(key)
    row = conn.execute(
        "SELECT id, username, display_name, password_hash FROM users WHERE username = ?",
        ((username or "").strip(),),
    ).fetchone()
    if row is None or not verify_password(password or "", row["password_hash"]):
        _record_failed_attempt(key)
        raise AuthError("err_bad_login")
    reset_failed_attempts(username)
    return User(id=row["id"], username=row["username"], display_name=row["display_name"])
