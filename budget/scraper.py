"""TCMB satış kurlarını alır ve bir süre önbellekte tutar."""

from __future__ import annotations

import functools
import logging
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from typing import Any

logger = logging.getLogger("expense_tracker")


def execution_timer(func):
    """Fonksiyonun çalışma süresini milisaniye (ms) cinsinden ölçer ve loglar."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start_time = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            logger.info("'%s' fonksiyonu %.2f ms içinde tamamlandı.", func.__name__, elapsed_ms)

    return wrapper


TCMB_TODAY_XML_URL: str = "https://www.tcmb.gov.tr/kurlar/today.xml"

# İnternet bağlantısı olmadığında veya sunucu yanıt vermediğinde kullanılacak yedek kurlar
FALLBACK_EXCHANGE_RATES: dict[str, float] = {
    "TRY": 1.0,
    "USD": 34.50,
    "EUR": 37.20,
    "GBP": 44.10,
    "JPY": 0.23,
}


@dataclass
class ExchangeRateSnapshot:
    """Belirli bir anda çekilen döviz kuru verilerini temsil eden veri sınıfı."""

    base_currency: str
    rates: dict[str, float]
    source: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_currency": self.base_currency,
            "rates": self.rates.copy(),
            "source": self.source,
            "updated_at": self.updated_at,
        }


class ExchangeRateScraper:
    def __init__(
        self,
        url: str = TCMB_TODAY_XML_URL,
        cache_ttl_seconds: int = 3600,
        timeout_seconds: float = 3.0,
    ) -> None:
        self.url = url
        self.cache_ttl_seconds = max(0, int(cache_ttl_seconds))
        self.timeout_seconds = float(timeout_seconds)
        self._cached_snapshot: ExchangeRateSnapshot | None = None
        self._cache_timestamp: float = 0.0

    def _is_cache_valid(self) -> bool:
        if self._cached_snapshot is None:
            return False
        elapsed = time.time() - self._cache_timestamp
        return elapsed < self.cache_ttl_seconds

    @staticmethod
    def parse_tcmb_xml(xml_content: str | bytes) -> dict[str, float]:
        """Her dövizin bir birimlik TL karşılığını hesaplar."""
        rates: dict[str, float] = {"TRY": 1.0}
        root = ET.fromstring(xml_content)

        for currency_node in root.findall("Currency"):
            code = currency_node.get("CurrencyCode", "")
            code = code.strip().upper()
            if code not in ("USD", "EUR", "GBP", "JPY"):
                continue

            raw_val = currency_node.findtext("ForexSelling")
            if not raw_val:
                raw_val = currency_node.findtext("BanknoteSelling")
            if not raw_val or not raw_val.strip():
                continue

            try:
                unit = int(currency_node.findtext("Unit") or "1")
                value = float(raw_val.strip().replace(",", "."))
            except ValueError:
                continue

            # TCMB bazı kurları 100 birim üzerinden yayımlar (örneğin Japon yeni).
            if unit > 0 and 0 < value < float("inf"):
                rates[code] = value / unit

        if len(rates) <= 1:
            raise ValueError("XML içeriğinden geçerli döviz kuru ayrıştırılamadı.")

        return rates

    @execution_timer
    def get_latest_rates(self, force_refresh: bool = False) -> dict[str, Any]:
        if not force_refresh and self._is_cache_valid():
            return self._cached_snapshot.to_dict()

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            req = urllib.request.Request(
                self.url,
                headers={"User-Agent": "SmartExpenseAnalyzer/1.0"},
            )
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                xml_bytes = response.read()

            rates = self.parse_tcmb_xml(xml_bytes)
            source = "TCMB"
        except (OSError, ET.ParseError, ValueError) as exc:
            logger.info("TCMB verisi alınamadı, yedek kurlar kullanılıyor: %s", exc)
            rates = FALLBACK_EXCHANGE_RATES.copy()
            source = "fallback"

        snapshot = ExchangeRateSnapshot("TRY", rates, source, now_str)
        self._cached_snapshot = snapshot
        self._cache_timestamp = time.time()
        return snapshot.to_dict()

    def _rate(self, code: str) -> float:
        code = code.strip().upper()
        if code == "TRY":
            return 1.0
        rates = self.get_latest_rates()["rates"]
        rate = rates.get(code)
        if not rate:
            rate = FALLBACK_EXCHANGE_RATES.get(code, 1.0)
        return float(rate)

    def convert_to_try(self, amount: float, currency: str = "TRY") -> float:
        amount = float(amount)
        rate = self._rate(currency or "TRY")
        return round(amount * rate, 2)

    def convert_from_try(self, amount_try: float, target_currency: str = "USD") -> float:
        amount = float(amount_try)
        rate = self._rate(target_currency or "USD")
        if rate <= 0:
            return 0.0
        return round(amount / rate, 2)


currency_scraper = ExchangeRateScraper()


def get_exchange_rates(force_refresh: bool = False) -> dict[str, Any]:
    """Servis katmanı ve Dashboard için güncel döviz kuru bilgilerini döndürür."""
    return currency_scraper.get_latest_rates(force_refresh=force_refresh)
