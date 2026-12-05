"""ElevenLabs client: TTS morning briefing + STT (env: ELEVENLABS_API_KEY). Dry-run when unset.

Dry-run is deterministic: TTS returns the script and request preview with no audio; STT returns the
sidecar transcript (`<stem>.txt` beside the audio or in a sibling `transcripts/` folder) if one exists.
"""

from __future__ import annotations

import json
import os
import re
import socket
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping

from .config import (DEFAULT_TIMEOUT_S, Clock, ConfigError, OutboundAuditLog, Transport, read_secret,
                     sha256_hex, urllib_transport, utc_now)

ENV_KEY = "ELEVENLABS_API_KEY"
API_BASE = "https://api.elevenlabs.io"
DEFAULT_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"
DEFAULT_TTS_MODEL = "eleven_multilingual_v2"
DEFAULT_STT_MODEL = "scribe_v1"
DEFAULT_TTS_CACHE_DIR = Path(tempfile.gettempdir()) / "alfrd_elevenlabs_tts_cache"
MAX_TTS_CHARS = 5000
SEVERITY_ORDER = {"critical": 0, "high": 1, "warning": 2, "medium": 2, "info": 3, "low": 3}


def format_gbp(amount: Decimal | str | None) -> str:
    if amount is None:
        return ""
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    sign = "minus " if value < 0 else ""
    return f"{sign}£{abs(value):,.2f}"


def build_morning_briefing_script(client_name: str, as_of: str, items: Iterable[Mapping[str, Any]],
                                  *, max_items: int = 5) -> str:
    """Deterministic briefing text. Items: {title, severity?, amount_gbp? (Decimal/str), action?}.
    Amounts are pre-computed by the engine; this function only formats them."""
    ranked = sorted(enumerate(items), key=lambda p: (SEVERITY_ORDER.get(str(p[1].get("severity", "info")), 9), p[0]))
    chosen = [it for _, it in ranked[:max_items]]
    lines = [f"Good morning. Here is the {client_name} briefing for {as_of}."]
    if not chosen:
        lines.append("There are no open exceptions.")
    for i, it in enumerate(chosen, start=1):
        amount = format_gbp(it.get("amount_gbp"))
        part = f"{i}. {it['title']}" + (f", {amount}" if amount else "") + "."
        if it.get("action"):
            part += f" Next step: {it['action']}."
        lines.append(part)
    remaining = len(ranked) - len(chosen)
    if remaining > 0:
        lines.append(f"Plus {remaining} more item{'s' if remaining != 1 else ''} in the queue.")
    lines.append("Nothing is approved or paid without a human sign-off.")
    return " ".join(lines)


@dataclass(frozen=True)
class SpeechResult:
    mode: str  # "dry_run" | "live"
    status: str  # "dry_run" | "ok" | "error"
    script: str
    voice_id: str
    model_id: str
    script_sha256: str
    audio: bytes | None = None
    content_type: str | None = None
    http_status: int | None = None
    error: str | None = None
    cached: bool = False
    audit: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranscriptionResult:
    mode: str
    status: str  # "dry_run" | "ok" | "error" | "no_transcript"
    audio_file: str
    audio_sha256: str
    text: str
    model_id: str
    transcript_source: str | None = None
    language_code: str | None = None
    http_status: int | None = None
    error: str | None = None
    cached: bool = False
    audit: dict[str, Any] = field(default_factory=dict)


def _multipart(fields: dict[str, str], file_field: str, filename: str, data: bytes, boundary: str) -> bytes:
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
    out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode()
    out += data + f"\r\n--{boundary}--\r\n".encode()
    return bytes(out)


class ElevenLabsClient:
    def __init__(self, *, dry_run: bool | None = None, timeout: float = DEFAULT_TIMEOUT_S,
                 transport: Transport | None = None, clock: Clock = utc_now,
                 audit_log: OutboundAuditLog | None = None, voice_id: str | None = None,
                 tts_model: str | None = None, stt_model: str | None = None,
                 cache_dir: Path | None = None):
        self._api_key = read_secret(ENV_KEY)
        if dry_run is False and self._api_key is None:
            raise ConfigError(f"{ENV_KEY} is required for live mode")
        self.dry_run = self._api_key is None if dry_run is None else dry_run
        if timeout <= 0:
            raise ConfigError("timeout must be positive")
        self.timeout = timeout
        self.voice_id = voice_id or os.environ.get("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID
        self.tts_model = tts_model or DEFAULT_TTS_MODEL
        self.stt_model = stt_model or DEFAULT_STT_MODEL
        self.transport = transport or urllib_transport
        self.audit_log = audit_log or OutboundAuditLog(clock=clock)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None

    @property
    def mode(self) -> str:
        return "dry_run" if self.dry_run else "live"

    def __repr__(self) -> str:  # never leak the key
        return f"ElevenLabsClient(mode={self.mode!r}, voice_id={self.voice_id!r})"

    def text_to_speech(self, script: str) -> SpeechResult:
        if not script.strip():
            raise ValueError("script is empty")
        if len(script) > MAX_TTS_CHARS:
            raise ValueError(f"script exceeds {MAX_TTS_CHARS} characters")
        digest = sha256_hex(script)
        common = dict(script=script, voice_id=self.voice_id, model_id=self.tts_model, script_sha256=digest)
        if self.dry_run:
            audit = self.audit_log.record("elevenlabs.tts", "elevenlabs:dry-run", "dry_run", self.mode)
            return SpeechResult("dry_run", "dry_run", audit=audit, **common)
        cache_path: Path | None = None
        if self.cache_dir is not None:
            safe_voice = re.sub(r"[^A-Za-z0-9._-]", "_", self.voice_id)
            safe_model = re.sub(r"[^A-Za-z0-9._-]", "_", self.tts_model)
            cache_path = self.cache_dir / f"{safe_voice}_{safe_model}_{digest}.mp3"
            if cache_path.is_file():
                cached_audio = cache_path.read_bytes()
                audit = self.audit_log.record("elevenlabs.tts", "elevenlabs:cache", "ok", self.mode, "cache_hit")
                return SpeechResult("live", "ok", audio=cached_audio, content_type="audio/mpeg",
                                    http_status=200, cached=True, audit=audit, **common)
        url = f"{API_BASE}/v1/text-to-speech/{self.voice_id}?output_format=mp3_44100_128"
        req = urllib.request.Request(url, method="POST", data=json.dumps(
            {"text": script, "model_id": self.tts_model}).encode("utf-8"),
            headers={"xi-api-key": self._api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"})  # type: ignore[dict-item]
        try:
            status, headers, body = self.transport(req, self.timeout)
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            audit = self.audit_log.record("elevenlabs.tts", API_BASE, "error", self.mode, type(exc).__name__)
            return SpeechResult("live", "error", error=f"{type(exc).__name__}: {exc}", audit=audit, **common)
        if not 200 <= status < 300:
            audit = self.audit_log.record("elevenlabs.tts", API_BASE, "error", self.mode, f"http {status}")
            return SpeechResult("live", "error", http_status=status, error=f"HTTP {status}", audit=audit, **common)
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_bytes(body)
        audit = self.audit_log.record("elevenlabs.tts", API_BASE, "ok", self.mode, f"http {status}")
        return SpeechResult("live", "ok", audio=body, content_type=headers.get("Content-Type", "audio/mpeg"),
                            http_status=status, cached=False, audit=audit, **common)

    def morning_briefing(self, client_name: str, as_of: str, items: Iterable[Mapping[str, Any]]) -> SpeechResult:
        return self.text_to_speech(build_morning_briefing_script(client_name, as_of, items))

    @staticmethod
    def find_sidecar_transcript(audio_path: Path) -> Path | None:
        stem = audio_path.stem
        for d in (audio_path.parent, audio_path.parent / "transcripts",
                  audio_path.parent.parent / "transcripts", audio_path.parent.parent.parent / "transcripts"):
            cand = d / f"{stem}.txt"
            if cand.is_file():
                return cand
        return None

    def speech_to_text(self, audio_path: Path | str, *, transcript_hint: Path | str | None = None) -> TranscriptionResult:
        path = Path(audio_path)
        data = path.read_bytes()
        common = dict(audio_file=path.name, audio_sha256=sha256_hex(data), model_id=self.stt_model)
        if self.dry_run:
            sidecar = Path(transcript_hint) if transcript_hint else self.find_sidecar_transcript(path)
            if sidecar is not None and sidecar.is_file():
                audit = self.audit_log.record("elevenlabs.stt", "elevenlabs:dry-run", "dry_run", self.mode)
                return TranscriptionResult("dry_run", "dry_run", text=sidecar.read_text(encoding="utf-8-sig").strip(),
                                           transcript_source=sidecar.name, audit=audit, **common)
            audit = self.audit_log.record("elevenlabs.stt", "elevenlabs:dry-run", "no_transcript", self.mode)
            return TranscriptionResult("dry_run", "no_transcript", text="", audit=audit, **common)
        boundary = f"alfrd-{common['audio_sha256'][:24]}"
        body = _multipart({"model_id": self.stt_model}, "file", path.name, data, boundary)
        req = urllib.request.Request(f"{API_BASE}/v1/speech-to-text", method="POST", data=body, headers={
            "xi-api-key": self._api_key, "Content-Type": f"multipart/form-data; boundary={boundary}",  # type: ignore[dict-item]
            "Accept": "application/json"})
        try:
            status, _, resp = self.transport(req, self.timeout)
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            audit = self.audit_log.record("elevenlabs.stt", API_BASE, "error", self.mode, type(exc).__name__)
            return TranscriptionResult("live", "error", text="", error=f"{type(exc).__name__}: {exc}", audit=audit, **common)
        if not 200 <= status < 300:
            audit = self.audit_log.record("elevenlabs.stt", API_BASE, "error", self.mode, f"http {status}")
            return TranscriptionResult("live", "error", text="", http_status=status, error=f"HTTP {status}", audit=audit, **common)
        try:
            payload = json.loads(resp.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            audit = self.audit_log.record("elevenlabs.stt", API_BASE, "error", self.mode, "invalid json")
            return TranscriptionResult("live", "error", text="", http_status=status, error=f"invalid JSON: {exc}", audit=audit, **common)
        audit = self.audit_log.record("elevenlabs.stt", API_BASE, "ok", self.mode, f"http {status}")
        return TranscriptionResult("live", "ok", text=str(payload.get("text", "")).strip(), transcript_source="elevenlabs",
                                   language_code=payload.get("language_code"), http_status=status, audit=audit, **common)
