"""HMRC monthly exchange rates (reference/exchange_rates/monthly_csv_YYYY-MM.csv)."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from .common import parse_decimal, pack_root


@lru_cache(maxsize=64)
def _month_rates(path_str: str) -> dict[str, Decimal]:
    rates: dict[str, Decimal] = {}
    with open(path_str, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            code = (row.get("Currency Code") or "").strip().upper()
            value = parse_decimal(row.get("Currency Units per £1"), field="rate")
            if code and value is not None:
                rates[code] = value
    return rates


def hmrc_rate(currency: str, on: date, rates_dir: Path | None = None) -> Decimal | None:
    """Currency units per £1 for the HMRC month containing `on`; GBP -> 1; None if unavailable."""
    currency = currency.upper()
    if currency == "GBP":
        return Decimal("1")
    rates_dir = rates_dir or pack_root() / "reference" / "exchange_rates"
    path = rates_dir / f"monthly_csv_{on:%Y-%m}.csv"
    if not path.is_file():
        return None
    return _month_rates(str(path)).get(currency)
