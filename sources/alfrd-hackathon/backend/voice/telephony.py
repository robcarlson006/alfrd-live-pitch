"""Twilio telephone adapter for ASSURE Voice (optional delivery path).

Enabled only when TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER, PUBLIC_BASE_URL and
VOICE_PIN_HASH are all set; otherwise the
API routes return 503 and the demo uses the browser fallback (POST /api/voice/ask).

Security (docs/ASSURE-VOICE.md §7):
- Every webhook must carry a valid X-Twilio-Signature (HMAC-SHA1 over URL + sorted POST params, keyed by the
  auth token), compared in constant time.
- Caller ID is NOT sufficient: the From number only selects a candidate caller identity (VOICE_PHONE_CALLERS,
  e.g. "+447700900001=fiona@keane-keith"); the caller must still key in the PIN.
- The session token never leaves the server; it is held against the CallSid and dropped when the call ends.
- Nothing is logged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import threading
from typing import Mapping
from xml.sax.saxutils import escape

from .query_service import AssureQueryService
from .session import VoiceAuthError, VoiceScopeError, VoiceSessionService

# PUBLIC_BASE_URL is required so the API can fence the tunnel to the telephony webhooks (backend/api/main.py).
REQUIRED_ENV = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER", "PUBLIC_BASE_URL")
TERMINAL_CALL_STATUSES = frozenset({"completed", "busy", "failed", "no-answer", "canceled"})
MAX_SAY_CHARS = 1500


def _twiml(*verbs: str) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(verbs) + "</Response>"


def _say(text: str) -> str:
    return f'<Say voice="alice" language="en-GB">{escape(text[:MAX_SAY_CHARS])}</Say>'


def _parse_phone_callers(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split(","):
        if "=" in part:
            number, caller = part.split("=", 1)
            if number.strip() and caller.strip():
                out[number.strip()] = caller.strip().lower()
    return out


class TwilioWebhookAdapter:
    def __init__(self, sessions: VoiceSessionService, query: AssureQueryService, *,
                 env: Mapping[str, str] | None = None) -> None:
        self.sessions = sessions
        self.query = query
        self._env = env
        self._calls: dict[str, tuple[str, str]] = {}  # CallSid -> (session_id, token); server-side only
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # never leak the auth token
        return f"TwilioWebhookAdapter(configured={self.configured()}, active_calls={len(self._calls)})"

    def _get(self, key: str) -> str:
        src = self._env if self._env is not None else os.environ
        return (src.get(key) or "").strip()

    def configured(self) -> bool:
        # Never answer the phone with the published dev PIN: VOICE_PIN_HASH must be set.
        return all(self._get(k) for k in REQUIRED_ENV) and not self.sessions.using_dev_pin

    # ------------------------------------------------------------------ signature
    @staticmethod
    def compute_signature(auth_token: str, url: str, params: Mapping[str, str]) -> str:
        payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
        digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
        return base64.b64encode(digest).decode("ascii")

    def public_url(self, request_url: str, path: str) -> str:
        """Twilio signs the public URL it called; behind a tunnel set PUBLIC_BASE_URL to match it."""
        base = self._get("PUBLIC_BASE_URL").rstrip("/")
        return f"{base}{path}" if base else request_url

    def validate(self, url: str, params: Mapping[str, str], signature: str | None) -> bool:
        token = self._get("TWILIO_AUTH_TOKEN")
        if not token or not signature:
            return False
        expected = self.compute_signature(token, url, params)
        return hmac.compare_digest(expected, signature)

    # ------------------------------------------------------------------ call flow
    def _gather_pin(self, action: str) -> str:
        return _twiml(f'<Gather input="dtmf" numDigits="8" finishOnKey="#" timeout="10" action="{escape(action)}" method="POST">'
                      + _say("Welcome to ASSURE. Please enter your PIN, then press hash.") + "</Gather>",
                      _say("No PIN received. Goodbye."), "<Hangup/>")

    def _gather_speech(self, action: str, text: str) -> str:
        return _twiml(f'<Gather input="speech" language="en-GB" speechTimeout="auto" timeout="8" action="{escape(action)}" method="POST">'
                      + _say(text) + "</Gather>", _say("Goodbye."), "<Hangup/>")

    def handle_inbound(self, params: Mapping[str, str], action_url: str) -> str:
        call_sid = params.get("CallSid", "")
        caller = _parse_phone_callers(self._get("VOICE_PHONE_CALLERS")).get(params.get("From", ""))
        if not call_sid or caller is None:
            return _twiml(_say("This number is not registered for ASSURE. Goodbye."), "<Hangup/>")

        with self._lock:
            entry = self._calls.get(call_sid)
        if entry is None:
            digits = params.get("Digits")
            if not digits:
                return self._gather_pin(action_url)
            try:
                sess, token = self.sessions.create_session(caller, digits, channel="telephone")
            except VoiceAuthError:
                return _twiml(_say("That PIN was not accepted. Goodbye."), "<Hangup/>")
            with self._lock:
                self._calls[call_sid] = (sess.session_id, token)
            return self._gather_speech(action_url, "Verified. What would you like to know?")

        session_id, token = entry
        try:
            sess = self.sessions.authorize(session_id, token)
        except VoiceAuthError:
            with self._lock:
                self._calls.pop(call_sid, None)
            return _twiml(_say("Your session has ended. Please call again."), "<Hangup/>")
        speech = (params.get("SpeechResult") or "").strip()
        if not speech:
            return self._gather_speech(action_url, "Sorry, I didn't catch that. What would you like to know?")
        try:
            answer = self.query.handle(sess, speech, channel="telephone")["answer_text"]
        except VoiceScopeError:
            answer = "You are not authorised for that client."
        except Exception:  # safe fallback: never read internals to a caller
            answer = "Sorry, I can't answer that right now. Please check CloseOS."
        return self._gather_speech(action_url, answer + " Anything else?")

    def handle_status(self, params: Mapping[str, str]) -> dict:
        call_sid = params.get("CallSid", "")
        status = params.get("CallStatus", "")
        ended = False
        if status in TERMINAL_CALL_STATUSES:
            with self._lock:
                entry = self._calls.pop(call_sid, None)
            if entry is not None:
                try:
                    sess = self.sessions.authorize(entry[0], entry[1], touch=False, allow_ended=True)
                    self.sessions.end_session(sess)
                    ended = True
                except VoiceAuthError:
                    pass
        return {"call_status": status, "session_ended": ended}
