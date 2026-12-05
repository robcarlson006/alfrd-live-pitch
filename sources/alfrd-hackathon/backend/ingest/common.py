"""Shared helpers for deterministic ingestion: money parsing, hashing, provenance."""

from __future__ import annotations

import dataclasses
import hashlib
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

TWO_DP = Decimal("0.01")
PACK_PARTS = ("data", "keane-keith-pack")


class IngestError(ValueError):
    """Raised when a source file or row cannot be parsed deterministically."""

    def __init__(self, message: str, source_file: str | None = None, source_row: int | None = None):
        where = ""
        if source_file is not None:
            where = f" [{source_file}" + (f":{source_row}" if source_row is not None else "") + "]"
        super().__init__(message + where)
        self.source_file = source_file
        self.source_row = source_row


def repo_root() -> Path:
    """Locate the repository root (the directory holding data/keane-keith-pack)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / PACK_PARTS[0] / PACK_PARTS[1]).is_dir():
            return parent
    return here.parents[2]


def pack_root() -> Path:
    return repo_root().joinpath(*PACK_PARTS)


def rel_source(path: Path | str) -> str:
    """Repo-relative POSIX path used as `source_file` (never an absolute home path)."""
    p = Path(path).resolve()
    try:
        return p.relative_to(repo_root()).as_posix()
    except ValueError:
        return p.name


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


_MONEY_RE = re.compile(r"^-?\d+(\.\d+)?$")


def parse_decimal(raw: str | None, *, field: str = "value", source_file: str | None = None,
                  source_row: int | None = None) -> Decimal | None:
    """Parse a numeric string into Decimal. Blank, '--' -> None. Never goes through float."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise IngestError(f"{field}: expected str, got {type(raw).__name__}", source_file, source_row)
    s = raw.strip().replace("\u00a0", "")
    if s in ("", "--", "-"):
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    if s.startswith("-"):
        negative, s = (not negative), s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()
    for sym in ("£", "$", "€", "GBP", "USD", "EUR"):
        if s.startswith(sym):
            s = s[len(sym):].strip()
    if s.startswith("-"):
        negative, s = (not negative), s[1:].strip()
    s = s.replace(",", "")
    if not _MONEY_RE.match(s):
        raise IngestError(f"{field}: not a decimal amount: {raw!r}", source_file, source_row)
    try:
        value = Decimal(s)
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise IngestError(f"{field}: invalid decimal {raw!r}", source_file, source_row) from exc
    return -value if negative else value


def parse_money(raw: str | None, *, field: str = "amount", source_file: str | None = None,
                source_row: int | None = None) -> Decimal | None:
    """Parse a monetary string (max 2 dp) into Decimal quantised to 0.01."""
    value = parse_decimal(raw, field=field, source_file=source_file, source_row=source_row)
    if value is None:
        return None
    if value.as_tuple().exponent < -2:
        raise IngestError(f"{field}: more than 2 decimal places: {raw!r}", source_file, source_row)
    return value.quantize(TWO_DP)


def parse_ddmmyyyy(raw: str, *, field: str = "date", source_file: str | None = None,
                   source_row: int | None = None) -> date:
    try:
        return datetime.strptime(raw.strip(), "%d/%m/%Y").date()
    except (ValueError, AttributeError) as exc:
        raise IngestError(f"{field}: expected DD/MM/YYYY, got {raw!r}", source_file, source_row) from exc


def money_str(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(TWO_DP)) if value.as_tuple().exponent >= -2 else str(value)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return value.to_dict() if hasattr(value, "to_dict") else _jsonable(dataclasses.asdict(value))
    return value


class RecordMixin:
    """Gives dataclass records a JSON-safe dict (Decimal -> decimal string, dates -> ISO)."""

    def to_dict(self) -> dict[str, Any]:
        return {f.name: _jsonable(getattr(self, f.name)) for f in dataclasses.fields(self)}  # type: ignore[arg-type]
