"""ASSURE Voice session service: caller authentication, short-lived tokens, bounded context.

Security model (docs/ASSURE-VOICE.md §7):
- Caller must be on an explicit allowlist AND present a PIN (second factor). Caller ID alone never authenticates.
- PINs are compared as SHA-256 digests in constant time; the plaintext PIN is never stored or logged.
- Session tokens are random, short-lived Bearer tokens. Only their SHA-256 digest is held in memory.
- Every query re-checks the token, expiry and the caller's client scope (not just at session start).
- Follow-up context (active client/period, last references) is bounded; transcripts are owner-only and purged
  after the retention window.
- Nothing in this module writes to logs; callers must not log transcripts, PINs or tokens either.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

DEFAULT_ALLOWED_CALLERS = "fiona@keane-keith,tom@keane-keith"
# Local-development default only: sha256("2468"). Production must set VOICE_PIN_HASH.
DEV_PIN_HASH = hashlib.sha256(b"2468").hexdigest()
# Fiona (engagement partner) sees the whole practice; Tom (senior bookkeeper) works the Larkhall close.
DEFAULT_CLIENT_SCOPES = "fiona@keane-keith=*;tom@keane-keith=larkhall"

DEFAULT_IDLE_TTL_S = 900  # 15 min inactivity
DEFAULT_MAX_TTL_S = 3600  # hard cap per session
DEFAULT_RETENTION_S = 900  # transcript kept this long after end; 0 = purge at end
MAX_TURNS = 50
MAX_CONTEXT_REFS = 10
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_S = 300

Clock = Callable[[], float]


class VoiceAuthError(Exception):
    """Authentication failed. The message is safe to show to an unauthenticated caller."""

    status_code = 401


class VoiceScopeError(Exception):
    """Authenticated caller is not permitted to see this client."""

    status_code = 403


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _parse_scopes(raw: str) -> dict[str, frozenset[str]]:
    out: dict[str, frozenset[str]] = {}
    for part in raw.split(";"):
        if "=" not in part:
            continue
        caller, clients = part.split("=", 1)
        caller = caller.strip().lower()
        if caller:
            out[caller] = frozenset(c.strip().lower() for c in clients.split(",") if c.strip())
    return out


@dataclass
class VoiceSession:
    session_id: str
    caller_id: str
    channel: str
    token_sha256: str
    created_at: float
    last_seen: float
    expires_at: float
    client_scope: frozenset[str]
    active_client: str | None = None
    active_period: str | None = None
    last_refs: deque = field(default_factory=lambda: deque(maxlen=MAX_CONTEXT_REFS))
    pending_clarification: dict | None = None
    turns: deque = field(default_factory=lambda: deque(maxlen=MAX_TURNS))
    ended_at: float | None = None

    def __repr__(self) -> str:  # never leak token material or transcript text
        return (f"VoiceSession(id={self.session_id!r}, caller={self.caller_id!r}, channel={self.channel!r}, "
                f"active_client={self.active_client!r}, ended={self.ended_at is not None})")

    def can_access(self, client_id: str) -> bool:
        return "*" in self.client_scope or client_id.lower() in self.client_scope

    def public(self) -> dict:
        return {
            "session_id": self.session_id,
            "caller_id": self.caller_id,
            "channel": self.channel,
            "created_at": _iso(self.created_at),
            "expires_at": _iso(self.expires_at),
            "client_scope": sorted(self.client_scope),
            "context": {"active_client": self.active_client, "active_period": self.active_period},
            "ended": self.ended_at is not None,
        }


class VoiceSessionService:
    def __init__(self, *, clock: Clock = time.time, allowed_callers: str | None = None,
                 pin_hash: str | None = None, client_scopes: str | None = None,
                 idle_ttl_s: int | None = None, max_ttl_s: int | None = None,
                 retention_s: int | None = None) -> None:
        self._clock = clock
        self._lock = threading.RLock()
        raw_callers = allowed_callers if allowed_callers is not None else os.environ.get(
            "VOICE_ALLOWED_CALLERS", DEFAULT_ALLOWED_CALLERS)
        self.allowed_callers = frozenset(c.strip().lower() for c in raw_callers.split(",") if c.strip())
        configured_hash = (pin_hash if pin_hash is not None else os.environ.get("VOICE_PIN_HASH", "")).strip().lower()
        self.using_dev_pin = not configured_hash
        self._pin_hash = configured_hash or DEV_PIN_HASH
        self._scopes = _parse_scopes(client_scopes if client_scopes is not None else os.environ.get(
            "VOICE_CLIENT_SCOPES", DEFAULT_CLIENT_SCOPES))
        self.idle_ttl_s = idle_ttl_s if idle_ttl_s is not None else int(os.environ.get("VOICE_SESSION_TTL_S", DEFAULT_IDLE_TTL_S))
        self.max_ttl_s = max_ttl_s if max_ttl_s is not None else int(os.environ.get("VOICE_SESSION_MAX_TTL_S", DEFAULT_MAX_TTL_S))
        self.retention_s = retention_s if retention_s is not None else int(
            os.environ.get("VOICE_TRANSCRIPT_RETENTION_S", DEFAULT_RETENTION_S))
        self._sessions: dict[str, VoiceSession] = {}
        self._failures: dict[str, list[float]] = {}

    def __repr__(self) -> str:
        return f"VoiceSessionService(callers={len(self.allowed_callers)}, sessions={len(self._sessions)})"

    # ------------------------------------------------------------------ auth
    def _locked_out(self, caller: str, now: float) -> bool:
        recent = [t for t in self._failures.get(caller, []) if now - t < LOCKOUT_S]
        if recent:
            self._failures[caller] = recent
        else:
            self._failures.pop(caller, None)
        return len(recent) >= MAX_FAILED_ATTEMPTS

    def create_session(self, caller_id: str, pin: str, *, channel: str = "browser") -> tuple[VoiceSession, str]:
        """Return (session, bearer_token). The token is only ever returned here."""
        caller = (caller_id or "").strip().lower()
        now = self._clock()
        with self._lock:
            self._purge(now)
            if self._locked_out(caller, now):
                raise VoiceAuthError("Too many failed attempts. Try again later.")
            pin_ok = hmac.compare_digest(_sha256(pin or ""), self._pin_hash)
            if caller not in self.allowed_callers or not pin_ok:
                if caller in self.allowed_callers:  # unknown IDs can never log in; tracking them only grows memory
                    self._failures.setdefault(caller, []).append(now)
                # Same message for unknown caller and wrong PIN: do not reveal which factor failed.
                raise VoiceAuthError("Caller could not be verified.")
            self._failures.pop(caller, None)
            token = secrets.token_urlsafe(32)
            sess = VoiceSession(
                session_id=f"vs-{secrets.token_hex(8)}",
                caller_id=caller,
                channel=channel,
                token_sha256=_sha256(token),
                created_at=now,
                last_seen=now,
                expires_at=min(now + self.idle_ttl_s, now + self.max_ttl_s),
                client_scope=self._scopes.get(caller, frozenset()),
            )
            self._sessions[sess.session_id] = sess
            return sess, token

    def authorize(self, session_id: str | None, token: str | None, *, touch: bool = True,
                  allow_ended: bool = False) -> VoiceSession:
        """Per-request check: session exists, token matches, not expired/ended. Slides the idle window."""
        now = self._clock()
        with self._lock:
            self._purge(now)
            sess = self._sessions.get(session_id or "")
            if sess is None or not token or not hmac.compare_digest(_sha256(token), sess.token_sha256):
                raise VoiceAuthError("Voice session is not valid. Start a new session.")
            if sess.ended_at is not None:
                if not allow_ended:
                    raise VoiceAuthError("Voice session has ended. Start a new session.")
                return sess
            if now >= sess.expires_at:
                self._end(sess, now)
                raise VoiceAuthError("Voice session expired. Start a new session.")
            if touch:
                sess.last_seen = now
                sess.expires_at = min(now + self.idle_ttl_s, sess.created_at + self.max_ttl_s)
            return sess

    def session_for_token(self, token: str | None) -> VoiceSession:
        """Resolve a Bearer token to its session (for /api/voice/query bodies that omit session_id)."""
        digest = _sha256(token or "")
        with self._lock:
            for sid, sess in self._sessions.items():
                if hmac.compare_digest(sess.token_sha256, digest):
                    return self.authorize(sid, token)
        raise VoiceAuthError("Voice session is not valid. Start a new session.")

    @staticmethod
    def require_client(sess: VoiceSession, client_id: str) -> None:
        if not sess.can_access(client_id):
            raise VoiceScopeError("You are not authorised for that client.")

    # ------------------------------------------------------------------ context + transcript
    def remember(self, sess: VoiceSession, *, client: str | None, period: str | None, refs: list[str]) -> None:
        with self._lock:
            if client:
                sess.active_client = client
            if period:
                sess.active_period = period
            if refs:
                sess.last_refs.clear()
                sess.last_refs.extend(refs[:MAX_CONTEXT_REFS])

    def record_turn(self, sess: VoiceSession, role: str, text: str, **meta) -> None:
        with self._lock:
            sess.turns.append({"at": _iso(self._clock()), "role": role, "text": text, **meta})

    def transcript(self, sess: VoiceSession) -> dict:
        with self._lock:
            return {
                "session_id": sess.session_id,
                "caller_id": sess.caller_id,
                "ended": sess.ended_at is not None,
                "retention_s": self.retention_s,
                "turns": list(sess.turns),
            }

    # ------------------------------------------------------------------ lifecycle
    def end_session(self, sess: VoiceSession) -> dict:
        now = self._clock()
        with self._lock:
            turns = len(sess.turns)
            self._end(sess, now)
            purged = self.retention_s <= 0
            if purged:
                self._sessions.pop(sess.session_id, None)
            return {"session_id": sess.session_id, "ended": True, "turns": turns,
                    "transcript_retained_until": None if purged else _iso(now + self.retention_s)}

    def _end(self, sess: VoiceSession, now: float) -> None:
        if sess.ended_at is None:
            sess.ended_at = now
            sess.pending_clarification = None
            sess.last_refs.clear()

    def _purge(self, now: float) -> None:
        for sid in list(self._sessions):
            sess = self._sessions[sid]
            if sess.ended_at is None and now >= sess.expires_at:
                self._end(sess, now)
            if sess.ended_at is not None and now >= sess.ended_at + max(self.retention_s, 0):
                del self._sessions[sid]

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for s in self._sessions.values() if s.ended_at is None)
