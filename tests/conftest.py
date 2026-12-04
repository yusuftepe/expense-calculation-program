"""Shared fixtures. Every test gets its own temporary data folder, never the real ./data."""

from __future__ import annotations

import urllib.error

import pytest

from budget import config, rates, scraper
from budget.auth import register_user, reset_failed_attempts
from budget.db import connect
from budget.ocr import _configure_tesseract_env

# Same Tesseract setup the app uses (project tessdata with Turkish), so the team's
# Tesseract tests run instead of being skipped.
_configure_tesseract_env()


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("BUDGET_DATA_DIR", str(data))
    monkeypatch.delenv("BUDGET_NOW", raising=False)
    reset_failed_attempts()  # the failed-login counter is process-wide

    # Tests never go online: the TCMB request fails as if offline (tests that need rates
    # replace urlopen themselves), and the shared 1-hour rate cache starts empty.
    def offline(*_args, **_kwargs):
        raise urllib.error.URLError("tests run offline")

    monkeypatch.setattr(scraper.urllib.request, "urlopen", offline)
    monkeypatch.setattr(rates.rates_scraper, "_cached_snapshot", None)
    monkeypatch.setattr(rates.rates_scraper, "_cache_timestamp", 0.0)
    assert config.data_dir() == data
    return data


@pytest.fixture
def conn(isolated_data_dir):
    connection = connect(config.db_path())
    yield connection
    connection.close()


@pytest.fixture
def alice(conn):
    return register_user(conn, "alice", "Alice", "password-a1", "password-a1")


@pytest.fixture
def bob(conn):
    return register_user(conn, "bob", "Bob", "password-b2", "password-b2")
