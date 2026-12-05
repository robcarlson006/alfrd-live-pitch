"""WhatsApp chat export (_chat.txt, iOS and Android) and voice-note transcript parser."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .common import IngestError, RecordMixin, rel_source, sha256_hex

try:
    from zoneinfo import ZoneInfo
    _LONDON = ZoneInfo("Europe/London")
except Exception:  # pragma: no cover - tzdata missing
    _LONDON = None

_INVISIBLE = "\u200e\u200f\u202a\u202c\ufeff"
_IOS_RE = re.compile(r"^\[(\d{1,2}/\d{1,2}/\d{4}), (\d{1,2}:\d{2}(?::\d{2})?)\] ([^:]+?): ?(.*)$")
_ANDROID_RE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}), (\d{1,2}:\d{2}) - ([^:]+?): ?(.*)$")
_ATTACH_RE = re.compile(r"<attached:\s*([^>]+?)\s*>|^(\S+\.\w{2,4}) \(file attached\)$")
_EDITED = "<This message was edited>"
_STEM_TS_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})")


@dataclass(frozen=True)
class WhatsAppEvent(RecordMixin):
    id: str
    timestamp: datetime
    sender: str
    message_type: str  # text | audio | image | video | document | media_omitted | deleted
    text_or_transcript: str
    attachment_file: str | None
    attachment_present: bool | None
    transcript_file: str | None
    edited: bool
    message_key: str  # content hash independent of row position, for diffing re-exports
    source_file: str
    source_row: int
    raw_hash: str
    warnings: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class TranscriptRecord(RecordMixin):
    id: str
    audio_stem: str
    recorded_at: datetime | None
    text: str
    source_file: str
    source_row: int
    raw_hash: str


def _clean(s: str) -> str:
    return s.translate({ord(c): None for c in _INVISIBLE})


def _ts(d: str, t: str) -> datetime:
    fmt = "%d/%m/%Y %H:%M:%S" if t.count(":") == 2 else "%d/%m/%Y %H:%M"
    dt = datetime.strptime(f"{d} {t}", fmt)
    return dt.replace(tzinfo=_LONDON) if _LONDON else dt


def _media_type(name: str) -> str:
    n = name.upper()
    if "AUDIO" in n or "PTT" in n or n.endswith((".OPUS", ".M4A", ".OGG", ".MP3", ".AAC")):
        return "audio"
    if "PHOTO" in n or "IMG" in n or n.endswith((".JPG", ".JPEG", ".PNG", ".WEBP", ".HEIC")):
        return "image"
    if "VIDEO" in n or n.endswith((".MP4", ".MOV")):
        return "video"
    return "document"


def parse_transcript(path: Path | str) -> TranscriptRecord:
    path = Path(path)
    data = path.read_bytes()
    m = _STEM_TS_RE.search(path.stem)
    recorded = None
    if m:
        y, mo, d, h, mi, s = (int(x) for x in m.groups())
        recorded = datetime(y, mo, d, h, mi, s, tzinfo=_LONDON) if _LONDON else datetime(y, mo, d, h, mi, s)
    return TranscriptRecord(
        id=f"transcript-{path.stem}", audio_stem=path.stem, recorded_at=recorded,
        text=data.decode("utf-8-sig").strip(), source_file=rel_source(path), source_row=1,
        raw_hash=sha256_hex(data),
    )


def _find_transcript(stem: str, dirs: list[Path]) -> Path | None:
    for d in dirs:
        candidate = d / f"{stem}.txt"
        if candidate.is_file():
            return candidate
    return None


def parse_whatsapp_chat(path: Path | str, transcripts_dir: Path | str | None = None) -> list[WhatsAppEvent]:
    """Parse a _chat.txt export. Audio attachments are joined to `<stem>.txt` transcripts found in
    `transcripts_dir`, the chat folder, or the sibling `transcripts/` folder of the export root."""
    path = Path(path)
    src = rel_source(path)
    chat_dir = path.parent
    search = [Path(transcripts_dir)] if transcripts_dir else []
    search += [chat_dir, chat_dir.parent.parent / "transcripts", chat_dir.parent / "transcripts"]
    raw_text = path.read_bytes().decode("utf-8-sig")

    pending: list[dict] = []
    for row, raw in enumerate(raw_text.splitlines(), start=1):
        line = _clean(raw).rstrip()
        m = _IOS_RE.match(line) or _ANDROID_RE.match(line)
        if m:
            pending.append({"row": row, "date": m.group(1), "time": m.group(2), "sender": m.group(3).strip(),
                            "text": m.group(4), "raw": [raw]})
        elif pending:
            pending[-1]["text"] += "\n" + line
            pending[-1]["raw"].append(raw)
        elif line.strip():
            raise IngestError("chat line before first timestamped message", src, row)

    events: list[WhatsAppEvent] = []
    seen: Counter = Counter()
    for p in pending:
        text = p["text"].strip()
        edited = _EDITED in text
        text = text.replace(_EDITED, "").strip()
        attachment, present, transcript_file, warnings = None, None, None, []
        am = _ATTACH_RE.search(text)
        if am:
            attachment = (am.group(1) or am.group(2)).strip()
            mtype = _media_type(attachment)
            present = (chat_dir / attachment).is_file()
            if not present:
                warnings.append(f"attachment {attachment} not found beside chat export")
            text = _ATTACH_RE.sub("", text).strip()
            if mtype == "audio":
                tpath = _find_transcript(Path(attachment).stem, search)
                if tpath is not None:
                    transcript_file = rel_source(tpath)
                    text = parse_transcript(tpath).text
                else:
                    warnings.append(f"no transcript for {attachment}")
        elif text in ("<Media omitted>", "image omitted", "audio omitted"):
            mtype = "media_omitted"
        elif text in ("This message was deleted", "You deleted this message"):
            mtype = "deleted"
        else:
            mtype = "text"
        try:
            ts = _ts(p["date"], p["time"])
        except ValueError as exc:
            raise IngestError(f"bad timestamp {p['date']} {p['time']}", src, p["row"]) from exc
        key_base = f"{ts.isoformat()}|{p['sender']}|{attachment or ''}|{_clean(p['text']).strip()}"
        seen[key_base] += 1
        key = sha256_hex(f"{key_base}|{seen[key_base]}")
        events.append(WhatsAppEvent(
            id=f"wa-{key[:16]}", timestamp=ts, sender=p["sender"], message_type=mtype,
            text_or_transcript=text, attachment_file=attachment, attachment_present=present,
            transcript_file=transcript_file, edited=edited, message_key=key,
            source_file=src, source_row=p["row"], raw_hash=sha256_hex("\n".join(p["raw"])),
            warnings=tuple(warnings),
        ))
    return events


def new_events_since(previous: list[WhatsAppEvent], current: list[WhatsAppEvent]) -> list[WhatsAppEvent]:
    """WhatsApp re-exports contain full history; return only events absent from the earlier export."""
    known = {e.message_key for e in previous}
    return [e for e in current if e.message_key not in known]
