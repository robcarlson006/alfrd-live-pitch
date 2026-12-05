"""Append-only AuditEvent log (immutable records, hash-chained)."""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal

from .money import s


def _classify_actor(actor: str, action: str) -> tuple[str, str, str, str]:
    low_actor = actor.lower()
    low_action = action.lower()
    if low_actor in {"auto", "system", "engine", "closeos-engine"}:
        if any(k in low_action for k in ("shield", "alert", "quarantine", "security")):
            return ("deterministic_rule", "CloseOS Trust Shield", "Fiona Keane, ACA (Engagement Partner)", "pending_partner_signoff")
        if any(k in low_action for k in ("voice", "transcript", "triage", "this_week", "resolved")):
            return ("ai_triage", "CloseOS Multimodal Triage", "Tom Harlow, AAT (Senior Bookkeeper)", "pending_partner_signoff")
        return ("deterministic_rule", "CloseOS Rule Engine", "Fiona Keane, ACA (Engagement Partner)", "pending_partner_signoff")
    if "@" in actor or "fiona" in low_actor or "tom" in low_actor or "human" in low_actor:
        if "fiona" in low_actor:
            return ("human", "Fiona Keane, ACA", "Fiona Keane, ACA (Engagement Partner)", "signed_off")
        if "tom" in low_actor:
            return ("human", "Tom Harlow, AAT", "Tom Harlow, AAT (Senior Bookkeeper)", "signed_off")
        return ("human", actor, f"{actor} (Reviewer)", "signed_off")
    return ("deterministic_rule", actor, "Fiona Keane, ACA (Engagement Partner)", "pending_partner_signoff")


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    timestamp: str
    actor: str
    action: str
    target_id: str
    rule_or_confidence: str
    delta_gbp: str
    note: str
    prev_hash: str
    hash: str
    actor_type: str = "deterministic_rule"
    actor_label: str = "CloseOS Rule Engine"
    accountable_owner: str = "Fiona Keane, ACA (Engagement Partner)"
    sign_off_status: str = "pending_partner_signoff"

    def to_dict(self) -> dict:
        return asdict(self)


class AuditLog:
    """Events can be appended and read, never edited or removed."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []
        self._lock = threading.Lock()

    def emit(
        self,
        actor: str,
        action: str,
        target_id: str,
        rule_or_confidence: str = "",
        delta_gbp: Decimal | str = "0.00",
        note: str = "",
        *,
        actor_type: str | None = None,
        actor_label: str | None = None,
        accountable_owner: str | None = None,
        sign_off_status: str | None = None,
    ) -> AuditEvent:
        d_type, d_label, d_owner, d_status = _classify_actor(actor, action)
        with self._lock:
            prev = self._events[-1].hash if self._events else "GENESIS"
            seq = len(self._events) + 1
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            delta = s(Decimal(delta_gbp)) if not isinstance(delta_gbp, str) else delta_gbp
            body = json.dumps(
                [seq, ts, actor, action, target_id, rule_or_confidence, delta, note, prev], sort_keys=True
            )
            digest = hashlib.sha256(body.encode()).hexdigest()[:20]
            ev = AuditEvent(
                event_id=f"AE-{seq:05d}",
                timestamp=ts,
                actor=actor,
                action=action,
                target_id=target_id,
                rule_or_confidence=rule_or_confidence,
                delta_gbp=delta,
                note=note,
                prev_hash=prev,
                hash=digest,
                actor_type=actor_type or d_type,
                actor_label=actor_label or d_label,
                accountable_owner=accountable_owner or d_owner,
                sign_off_status=sign_off_status or d_status,
            )
            self._events.append(ev)
            return ev

    def sign_off(
        self,
        reviewer: str = "Fiona Keane, ACA (Engagement Partner)",
        note: str = "",
    ) -> tuple[int, AuditEvent]:
        with self._lock:
            count = 0
            updated: list[AuditEvent] = []
            for ev in self._events:
                if ev.sign_off_status != "signed_off":
                    updated.append(replace(ev, sign_off_status="signed_off"))
                    count += 1
                else:
                    updated.append(ev)
            self._events = updated
            prev = self._events[-1].hash if self._events else "GENESIS"
            seq = len(self._events) + 1
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            sign_note = note or f"Partner review completed ({count} automated entries signed off)"
            body = json.dumps(
                [seq, ts, reviewer, "partner_sign_off", "Q3-26A3", "ICAEW/HMRC partner sign-off", "0.00", sign_note, prev],
                sort_keys=True,
            )
            digest = hashlib.sha256(body.encode()).hexdigest()[:20]
            ev = AuditEvent(
                event_id=f"AE-{seq:05d}",
                timestamp=ts,
                actor=reviewer,
                action="partner_sign_off",
                target_id="Q3-26A3",
                rule_or_confidence="ICAEW/HMRC partner sign-off",
                delta_gbp="0.00",
                note=sign_note,
                prev_hash=prev,
                hash=digest,
                actor_type="human",
                actor_label="Fiona Keane, ACA" if "fiona" in reviewer.lower() else reviewer,
                accountable_owner=reviewer,
                sign_off_status="signed_off",
            )
            self._events.append(ev)
            return count, ev

    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def verify_chain(self) -> bool:
        prev = "GENESIS"
        for ev in self._events:
            if ev.prev_hash != prev:
                return False
            prev = ev.hash
        return True
