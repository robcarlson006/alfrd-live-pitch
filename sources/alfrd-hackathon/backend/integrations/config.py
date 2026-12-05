"""Strict environment-variable config and shared HTTP/audit plumbing for integrations."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

logger = logging.getLogger("alfrd.integrations")

DEFAULT_TIMEOUT_S = 15.0
Clock = Callable[[], datetime]
# transport(request, timeout_seconds) -> (http_status, headers, body)
Transport = Callable[[urllib.request.Request, float], "tuple[int, dict[str, str], bytes]"]


class ConfigError(RuntimeError):
    """Raised when an integration env var is present but invalid, or live mode lacks config."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def load_dotenv_file(path: Path, *, override: bool = False) -> int:
    """Zero-dependency .env loader. Returns count of variables set (0 if missing)."""
    if not path.is_file():
        return 0
    count = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key or key.startswith("#"):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        if not val:
            continue
        if override:
            os.environ[key] = val
            count += 1
        elif key not in os.environ:
            os.environ[key] = val
            count += 1
    return count


def read_secret(name: str) -> str | None:
    """Return the env var, None when unset/empty; reject values with whitespace or control chars."""
    value = os.environ.get(name)
    if value is None or value == "":
        return None
    if value != value.strip() or any(c.isspace() or ord(c) < 32 for c in value):
        raise ConfigError(f"{name} contains whitespace or control characters")
    return value


def read_url(name: str) -> str | None:
    value = read_secret(name)
    if value is None:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.netloc:
        raise ConfigError(f"{name} must be an absolute http(s) URL")
    if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1"):
        raise ConfigError(f"{name} must use https outside localhost")
    return value


def sha256_hex(data: bytes | str) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def redact_url(url: str) -> str:
    """Keep scheme+host only: webhook paths often embed secret tokens."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/…"


def json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    raise TypeError(f"not JSON serialisable: {type(obj).__name__}")


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, default=json_default, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def urllib_transport(request: urllib.request.Request, timeout: float) -> tuple[int, dict[str, str], bytes]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310 - URL validated by read_url
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read() or b""


@dataclass
class OutboundAuditLog:
    """In-memory record of every outbound action: action, target, status, timestamp (+ mode/detail)."""

    clock: Clock = utc_now
    entries: list[dict[str, Any]] = field(default_factory=list)

    def record(self, action: str, target: str, status: str, mode: str, detail: str | None = None) -> dict[str, Any]:
        entry = {"action": action, "target": target, "status": status, "mode": mode,
                 "timestamp": self.clock().isoformat(), "detail": detail}
        self.entries.append(entry)
        logger.info("outbound action=%s target=%s status=%s mode=%s", action, target, status, mode)
        return entry
