"""RFC 5322 .eml parser: sender domain, MIME body text, attachments, bank-detail mentions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from .common import IngestError, RecordMixin, rel_source, sha256_hex
from .peppol import normalise_sort_code

_SORT_RE = re.compile(r"sort\s*code\s*(?:is|:)?\s*(\d{2})[-\s]?(\d{2})[-\s]?(\d{2})\b", re.IGNORECASE)
_ACCT_RE = re.compile(r"account\s*(?:number|no\.?|#)?\s*(?:is|:)?\s*(\d{8})\b", re.IGNORECASE)
_BANK_TOPIC_RE = re.compile(r"bank(?:ing)?\s+(?:details|account)|payment\s+details|sort\s*code|account\s*number|remittance\s+details", re.IGNORECASE)
_CHANGE_RE = re.compile(r"\b(?:new|update[ds]?|updating|change[ds]?|changing|migrat(?:e|ed|ion|ing)|switch(?:ed|ing)?|replac(?:e|ed|ing)|moved?)\b", re.IGNORECASE)
_FWD_FROM_RE = re.compile(r"^(?:>\s*)?From:\s*(?:.*?<)?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>?\s*$", re.MULTILINE)
_TAG_RE = re.compile(r"<[^>]+>")
_RFC822_HDR_RE = re.compile(rb"(?im)^content-type:[ \t]*message/rfc822")
_HDR_END_RE = re.compile(rb"\r?\n\r?\n")


@dataclass(frozen=True)
class EmailAttachment(RecordMixin):
    filename: str | None
    content_type: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class EmailRecord(RecordMixin):
    message_id: str
    timestamp: datetime | None
    sender_email: str
    sender_name: str
    sender_domain: str
    to: tuple[str, ...]
    subject: str
    body_text: str
    in_reply_to: str | None
    mentions_bank_details: bool
    mentions_bank_change: bool
    extracted_sort_code: str | None
    extracted_account: str | None
    bank_detail_mentions: tuple[dict, ...]
    forwarded_from: tuple[str, ...]
    attachments: tuple[EmailAttachment, ...]
    source_file: str
    source_row: int
    raw_hash: str
    warnings: tuple[str, ...] = field(default_factory=tuple)


def _body_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_subtype() == "html":
        content = _TAG_RE.sub(" ", content)
    return content.replace("\r\n", "\n").strip()


def _raw_rfc822_bodies(data: bytes, boundary: str | None) -> list[bytes]:
    """Original bytes of top-level message/rfc822 parts (re-serialising would refold headers / change EOLs)."""
    if not boundary:
        return []
    delim = re.compile(rb"(?:\r?\n)?--" + re.escape(boundary.encode()) + rb"(?:--)?[ \t]*(?:\r?\n|$)")
    out = []
    for chunk in delim.split(data)[1:-1]:
        sep = _HDR_END_RE.search(chunk)
        if sep and _RFC822_HDR_RE.search(chunk[:sep.start()]):
            out.append(chunk[sep.end():])
    return out


def bank_change_signal(text: str, window: int = 160) -> bool:
    """True when a change keyword appears near a bank-detail phrase ('unchanged'/'remain' do not count)."""
    for topic in _BANK_TOPIC_RE.finditer(text):
        lo, hi = max(0, topic.start() - window), topic.end() + window
        if _CHANGE_RE.search(text[lo:hi]):
            return True
    return False


def extract_bank_mentions(text: str) -> list[dict]:
    """Ordered (sort_code, account) mentions; each sort code paired with the closest account within 120 chars."""
    out = []
    accounts = list(_ACCT_RE.finditer(text))
    for sm in _SORT_RE.finditer(text):
        sort_code = "-".join(sm.groups())
        gap = lambda am: am.start() - sm.end() if am.start() >= sm.end() else sm.start() - am.end()  # noqa: E731
        near = [am for am in accounts if 0 <= gap(am) <= 120]
        am = min(near, key=gap) if near else None
        out.append({"sort_code": sort_code, "account": am.group(1) if am else None, "offset": sm.start()})
    if not out:
        for am in _ACCT_RE.finditer(text):
            out.append({"sort_code": None, "account": am.group(1), "offset": am.start()})
    return out


def parse_eml(path: Path | str) -> EmailRecord:
    path = Path(path)
    src = rel_source(path)
    data = path.read_bytes()
    try:
        msg = BytesParser(policy=policy.default).parsebytes(data)
    except Exception as exc:  # pragma: no cover - email parser is lenient
        raise IngestError(f"unparseable email: {exc}", src) from exc
    from_header = msg.get("From")
    addrs = getaddresses([str(from_header)]) if from_header else []
    if not addrs or "@" not in addrs[0][1]:
        raise IngestError("missing or invalid From header", src)
    sender_name, sender_email = addrs[0][0], addrs[0][1].lower()
    warnings: list[str] = []
    ts = None
    if msg.get("Date"):
        try:
            ts = parsedate_to_datetime(str(msg["Date"]))
        except (TypeError, ValueError):
            warnings.append(f"unparseable Date header {msg['Date']!r}")
    subject = str(msg.get("Subject", ""))
    body = _body_text(msg)
    haystack = f"{subject}\n{body}"
    mentions = extract_bank_mentions(haystack)
    attachments = []
    raw_rfc822 = iter(_raw_rfc822_bodies(data, msg.get_boundary()))
    for att in msg.iter_attachments():
        payload = att.get_payload(decode=True)
        if payload is None:
            payload = next(raw_rfc822, None)
            if payload is None:
                inner = att.get_payload()
                payload = b"".join(m.as_bytes() for m in inner) if isinstance(inner, list) else b""
        attachments.append(EmailAttachment(att.get_filename(), att.get_content_type(), len(payload), sha256_hex(payload)))
    message_id = str(msg.get("Message-ID", "")).strip() or f"<sha256:{sha256_hex(data)[:16]}>"
    return EmailRecord(
        message_id=message_id, timestamp=ts, sender_email=sender_email, sender_name=sender_name,
        sender_domain=sender_email.rsplit("@", 1)[1],
        to=tuple(a.lower() for _, a in getaddresses([str(msg.get("To", ""))]) if a),
        subject=subject, body_text=body,
        in_reply_to=str(msg["In-Reply-To"]).strip() if msg.get("In-Reply-To") else None,
        mentions_bank_details=bool(mentions) or bool(_BANK_TOPIC_RE.search(haystack)),
        mentions_bank_change=bank_change_signal(haystack),
        extracted_sort_code=normalise_sort_code(mentions[0]["sort_code"]) if mentions and mentions[0]["sort_code"] else None,
        extracted_account=mentions[0]["account"] if mentions else None,
        bank_detail_mentions=tuple(mentions),
        forwarded_from=tuple(dict.fromkeys(e.lower() for e in _FWD_FROM_RE.findall(body))),
        attachments=tuple(attachments), source_file=src, source_row=1, raw_hash=sha256_hex(data),
        warnings=tuple(warnings),
    )
