"""n8n webhook escalation client (env: N8N_WEBHOOK_URL). Dry-run when the URL is unset."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .config import (DEFAULT_TIMEOUT_S, Clock, ConfigError, OutboundAuditLog, Transport, canonical_json,
                     read_url, redact_url, sha256_hex, urllib_transport, utc_now)

ENV_URL = "N8N_WEBHOOK_URL"
SEVERITIES = ("info", "warning", "critical")


@dataclass(frozen=True)
class EscalationResult:
    mode: str  # "dry_run" | "live"
    status: str  # "dry_run" | "delivered" | "error"
    event_type: str
    idempotency_key: str
    payload_json: str
    http_status: int | None = None
    response_body: str | None = None
    error: str | None = None
    audit: dict[str, Any] = field(default_factory=dict)


class N8nClient:
    def __init__(self, *, dry_run: bool | None = None, timeout: float = DEFAULT_TIMEOUT_S,
                 transport: Transport | None = None, clock: Clock = utc_now,
                 audit_log: OutboundAuditLog | None = None):
        self.webhook_url = read_url(ENV_URL)
        if dry_run is False and self.webhook_url is None:
            raise ConfigError(f"{ENV_URL} is required for live mode")
        self.dry_run = self.webhook_url is None if dry_run is None else dry_run
        if timeout <= 0:
            raise ConfigError("timeout must be positive")
        self.timeout = timeout
        self.transport = transport or urllib_transport
        self.audit_log = audit_log or OutboundAuditLog(clock=clock)

    @property
    def mode(self) -> str:
        return "dry_run" if self.dry_run else "live"

    def build_payload(self, event_type: str, severity: str, summary: str, *, client_id: str = "larkhall",
                      details: dict[str, Any] | None = None, source_refs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if severity not in SEVERITIES:
            raise ValueError(f"severity must be one of {SEVERITIES}")
        if not event_type or not summary:
            raise ValueError("event_type and summary are required")
        return {"event_type": event_type, "severity": severity, "client_id": client_id, "summary": summary,
                "details": details or {}, "source_refs": source_refs or []}

    def escalate(self, event_type: str, severity: str, summary: str, *, idempotency_key: str | None = None,
                 **kwargs: Any) -> EscalationResult:
        payload = self.build_payload(event_type, severity, summary, **kwargs)
        body = canonical_json(payload)
        key = idempotency_key or sha256_hex(body)
        payload_json = canonical_json({**payload, "idempotency_key": key})
        action = f"n8n.escalate:{event_type}"
        if self.dry_run:
            audit = self.audit_log.record(action, "n8n:dry-run", "dry_run", self.mode)
            return EscalationResult("dry_run", "dry_run", event_type, key, payload_json, audit=audit)

        target = redact_url(self.webhook_url)  # type: ignore[arg-type]
        req = urllib.request.Request(
            self.webhook_url, data=payload_json.encode("utf-8"), method="POST",  # type: ignore[arg-type]
            headers={"Content-Type": "application/json", "Idempotency-Key": key, "User-Agent": "alfrd-closeos/1.0"},
        )
        try:
            status, _, resp = self.transport(req, self.timeout)
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            audit = self.audit_log.record(action, target, "error", self.mode, type(exc).__name__)
            return EscalationResult("live", "error", event_type, key, payload_json, error=f"{type(exc).__name__}: {exc}", audit=audit)
        text = resp.decode("utf-8", "replace")[:2000]
        ok = 200 <= status < 300
        audit = self.audit_log.record(action, target, "delivered" if ok else "error", self.mode, f"http {status}")
        return EscalationResult("live", "delivered" if ok else "error", event_type, key, payload_json,
                                http_status=status, response_body=text,
                                error=None if ok else f"HTTP {status}", audit=audit)

    def escalate_security_alert(self, alert: dict[str, Any]) -> EscalationResult:
        """Convenience wrapper for SPEC SecurityAlert dicts (e.g. bank-detail change BEC alerts)."""
        sev = str(alert.get("severity") or "").lower()
        return self.escalate(
            event_type=f"security.{alert.get('category') or alert.get('alert_type') or 'alert'}",
            severity="critical" if sev in ("high", "critical") else "warning",
            summary=str(alert.get("title") or alert.get("reason") or alert.get("summary") or "security alert"),
            details={k: v for k, v in alert.items() if k not in ("title", "reason", "summary")},
            idempotency_key=alert.get("id"),
        )


def parse_response_json(result: EscalationResult) -> Any:
    return json.loads(result.response_body) if result.response_body else None
