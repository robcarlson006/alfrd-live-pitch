"""Deterministic money helpers. Decimal only, ROUND_HALF_UP, never float."""
from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0.00")
PENNY = Decimal("0.01")
SIX = Decimal("6")


def D(value) -> Decimal:
    """Parse a money-like value ("£1,234.56", "-£5.00", "$4,000.00", 12) into Decimal."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):  # pragma: no cover - guard rail
        raise TypeError("float is not allowed for money")
    if value is None:
        return ZERO
    s = str(value).strip().replace(",", "").replace("£", "").replace("$", "").replace("GBP", "").strip()
    if s in ("", "-"):
        return ZERO
    try:
        return Decimal(s)
    except InvalidOperation as exc:  # pragma: no cover
        raise ValueError(f"not a money value: {value!r}") from exc


def q(value: Decimal) -> Decimal:
    """Quantize to the penny, ROUND_HALF_UP."""
    return D(value).quantize(PENNY, rounding=ROUND_HALF_UP)


def whole_pounds(value: Decimal) -> Decimal:
    """HMRC boxes 6-9 are whole pounds; pence are dropped."""
    return D(value).quantize(Decimal("1"), rounding=ROUND_DOWN)


def vat_fraction(gross: Decimal) -> Decimal:
    """VAT fraction (1/6) of a 20% VAT-inclusive amount."""
    return q(D(gross) / SIX)


def usd_to_gbp(usd: Decimal, rate: Decimal) -> Decimal:
    """HMRC monthly rate is quoted as USD per GBP."""
    return q(D(usd) / D(rate))


def s(value: Decimal) -> str:
    """Serialize money as a 2dp string."""
    return str(q(value))


def total(values) -> Decimal:
    acc = ZERO
    for v in values:
        acc += D(v)
    return q(acc)
