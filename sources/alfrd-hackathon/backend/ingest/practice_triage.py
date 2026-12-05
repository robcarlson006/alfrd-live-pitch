"""Fiona's practice-wide Monday queue across the five Keane & Keith clients.

Deterministic and offline: reads the firm deadlines tracker and query lists, the starter bank lines and
each client's this-week folder, then ranks one review queue by risk and deadline. Money is Decimal only
(JSON floats are parsed straight to Decimal) and serialised as decimal strings. Includes the "Lie
Detector": a cross-check of a client's AI assistant against the client's own voice note.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .common import TWO_DP, IngestError, _jsonable, money_str, pack_root, parse_ddmmyyyy, parse_money, rel_source
from .eml import parse_eml
from .whatsapp import parse_transcript

CLIENTS: dict[str, str] = {
    "larkhall": "Larkhall Coffee Roasters Ltd",
    "hughes": "Hughes Build & Renovate",
    "carter": "Helen Carter",
    "marram-moth": "Marram & Moth Ltd",
    "jordan-lee": "Jordan Lee",
}
DEFAULT_AS_OF = date(2026, 12, 7)  # Monday after the this-week drop (1-4 Dec 2026)
CLOSED_STATUSES = frozenset({"paid", "submitted"})
RISK_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
HIGH_WITHIN_DAYS = 7
MEDIUM_WITHIN_DAYS = 31
EVIDENCE_SUFFIXES = frozenset({".eml", ".txt", ".json", ".csv", ".pdf"})

DEADLINES_REL = ("firm", "deadlines-tracker.xlsx")
QUERY_LIST_REL = ("firm", "query-lists", "Query lists Nov 2026.xlsx")
BANK_LINES_REL = ("starter", "data", "bank_lines.jsonl")
JORDAN_ASSISTANT_EML = ("this-week", "jordan-lee", "email", "01_2026-12-01_0914_assistant_reply.eml")
JORDAN_VOICE_NOTE = ("this-week", "jordan-lee", "transcripts", "00000004-AUDIO-2026-12-03-22-14-00.txt")


# --------------------------------------------------------------------------- xlsx readers

def _load_sheet(path: Path) -> list[tuple[int, dict[str, Any]]]:
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - environment guard
        raise IngestError("openpyxl is required to read the firm spreadsheets", rel_source(path)) from exc
    if not path.is_file():
        raise IngestError("spreadsheet not found", rel_source(path))
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(wb.worksheets[0].iter_rows(values_only=True))
    finally:
        wb.close()
    if not rows:
        raise IngestError("empty spreadsheet", rel_source(path))
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    out = []
    for idx, row in enumerate(rows[1:], start=2):
        if any(v is not None and str(v).strip() for v in row):
            out.append((idx, dict(zip(header, row))))
    return out


def _cell_date(value: Any, field: str, src: str, row: int) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parse_ddmmyyyy(str(value), field=field, source_file=src, source_row=row)


@dataclass(frozen=True)
class Deadline:
    client_name: str
    obligation: str
    period: str
    due_date: date
    owner: str
    status: str
    notes: str
    source_file: str
    source_row: int

    @property
    def is_open(self) -> bool:
        return self.status.strip().lower() not in CLOSED_STATUSES


def parse_deadlines(path: Path | str | None = None) -> list[Deadline]:
    path = Path(path) if path else pack_root().joinpath(*DEADLINES_REL)
    src = rel_source(path)
    out = []
    for row, r in _load_sheet(path):
        if not r.get("Client") or not r.get("Due Date"):
            raise IngestError("deadline row missing Client or Due Date", src, row)
        out.append(Deadline(
            client_name=str(r["Client"]).strip(), obligation=str(r.get("Obligation") or "").strip(),
            period=str(r.get("Period") or "").strip(), due_date=_cell_date(r["Due Date"], "Due Date", src, row),
            owner=str(r.get("Owner") or "").strip(), status=str(r.get("Status") or "").strip(),
            notes=str(r.get("Notes") or "").strip(), source_file=src, source_row=row,
        ))
    return out


@dataclass(frozen=True)
class QueryItem:
    client_name: str
    item_no: int
    question: str
    status: str
    date_sent: date
    channel: str
    source_file: str
    source_row: int


def parse_query_list(path: Path | str | None = None) -> list[QueryItem]:
    path = Path(path) if path else pack_root().joinpath(*QUERY_LIST_REL)
    src = rel_source(path)
    status_col = None
    out = []
    for row, r in _load_sheet(path):
        status_col = status_col or next((k for k in r if k.lower().startswith("status")), None)
        if status_col is None:
            raise IngestError("query list has no Status column", src, row)
        out.append(QueryItem(
            client_name=str(r.get("Client") or "").strip(), item_no=int(r.get("Item #") or 0),
            question=str(r.get("Question") or "").strip(), status=str(r.get(status_col) or "").strip(),
            date_sent=_cell_date(r.get("Date Sent"), "Date Sent", src, row), channel=str(r.get("Channel") or "").strip(),
            source_file=src, source_row=row,
        ))
    return out


# --------------------------------------------------------------------------- bank lines

def load_bank_lines(path: Path | str | None = None) -> list[dict[str, Any]]:
    """Starter bank lines with every JSON number parsed straight to Decimal (never float)."""
    path = Path(path) if path else pack_root().joinpath(*BANK_LINES_REL)
    src = rel_source(path)
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line, parse_float=Decimal, parse_int=Decimal)
        except json.JSONDecodeError as exc:
            raise IngestError(f"invalid JSON line: {exc}", src, n) from exc
        for key in ("amount", "amount_gbp"):
            if rec.get(key) is not None:
                rec[key] = Decimal(rec[key]).quantize(TWO_DP)
        rec["_line"] = n
        out.append(rec)
    return out


def bank_summary(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Settled cash movement; pending (unsettled) lines are reported separately, not counted in net."""
    pending = [l for l in lines if str(l.get("status") or "").lower() == "pending"]
    settled = [l for l in lines if str(l.get("status") or "").lower() != "pending"]
    money_in = sum((l["amount_gbp"] for l in settled if l["amount_gbp"] > 0), Decimal("0.00"))
    money_out = sum((-l["amount_gbp"] for l in settled if l["amount_gbp"] < 0), Decimal("0.00"))
    dates = sorted(l["date"] for l in lines)
    return {
        "line_count": len(lines),
        "money_in": money_str(money_in),
        "money_out": money_str(money_out),
        "net": money_str(money_in - money_out),
        "pending_count": len(pending),
        "pending_net": money_str(sum((l["amount_gbp"] for l in pending), Decimal("0.00"))),
        "unclassified_count": sum(1 for l in lines if l.get("type") == "other"),
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
    }


# --------------------------------------------------------------------------- lie detector

_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
         "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "a": 1}
_SCALES = {"hundred": 100, "thousand": 1000, "grand": 1000, "k": 1000}
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
             "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
             "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
             "nineteenth": 19, "twentieth": 20, "thirtieth": 30}
_MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july",
                                       "august", "september", "october", "november", "december"), start=1)}
_NUM_AMOUNT_RE = re.compile(r"£\s?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:\.\d{2})?)")
_WORD_AMOUNT_RE = re.compile(
    r"\b((?:(?:" + "|".join(sorted(set(_ONES) | set(_SCALES) - {"k"}, key=len, reverse=True))
    + r")(?:[\s-]+(?:and[\s-]+)?)?)+)(?=\s|$|[,.!?])", re.IGNORECASE)
_DATE_NUM_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(_MONTHS) + r")\b", re.IGNORECASE)
_DATE_ORD_RE = re.compile(r"\b(?:the\s+)?(" + "|".join(_ORDINALS) + r")\s+of\s+(" + "|".join(_MONTHS) + r")\b",
                          re.IGNORECASE)

INCOME_CUES = ("client payment", "record it as income", "as income", "invoice will follow", "rush project")
PERSONAL_CUES = ("not a client", "my own savings", "own savings", "moving my own", "savings across",
                 "personal", "transfer")
CLASS_LABELS = {"BUSINESS_INCOME": "business income", "PERSONAL_TRANSFER": "a personal savings transfer",
                "AMBIGUOUS": "ambiguous", "UNSTATED": "unstated"}
AI_ASSISTANT_CUES = ("ai assistant", "assistant jordan uses", "on his behalf", "sent on behalf of")


def words_to_amount(text: str) -> Decimal | None:
    """'three grand' -> 3000; 'two thousand four hundred and eighty' -> 2480. Deterministic, no float."""
    tokens = [t for t in re.split(r"[\s-]+", text.lower().strip()) if t and t != "and"]
    if not tokens or any(t not in _ONES and t not in _SCALES for t in tokens):
        return None
    if all(t == "a" for t in tokens):
        return None
    total, current = 0, 0
    for t in tokens:
        if t in _ONES:
            current += _ONES[t]
        elif t == "hundred":
            current = max(current, 1) * 100
        else:
            total += max(current, 1) * _SCALES[t]
            current = 0
    value = total + current
    return Decimal(value).quantize(TWO_DP) if value else None


def extract_amounts(text: str) -> list[tuple[Decimal, str]]:
    """(amount, matched text) for '£3,000.00' style and spoken 'three grand' style amounts."""
    found: list[tuple[Decimal, str]] = []
    for m in _NUM_AMOUNT_RE.finditer(text):
        amount = parse_money(m.group(1))
        if amount is not None:
            found.append((amount, m.group(0)))
    for m in _WORD_AMOUNT_RE.finditer(text):
        phrase = m.group(1).strip()
        amount = words_to_amount(phrase)
        if amount is not None and amount >= 100:
            found.append((amount, phrase))
    return found


def extract_dates(text: str, year: int) -> list[date]:
    out = [date(year, _MONTHS[m.lower()], int(d)) for d, m in _DATE_NUM_RE.findall(text)]
    out += [date(year, _MONTHS[m.lower()], _ORDINALS[o.lower()]) for o, m in _DATE_ORD_RE.findall(text)]
    return out


def _paragraphs(text: str) -> list[str]:
    """Blank-line paragraphs, with numbered list items ('1. ...') split into their own units."""
    units = []
    for para in re.split(r"\n\s*\n", text):
        units += [re.sub(r"\s+", " ", u).strip() for u in re.split(r"\n(?=\s*\d+\.\s)", para) if u.strip()]
    return units


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"\s+", " ", text)) if s.strip()]


def _classify(text: str) -> tuple[str, list[str]]:
    low = text.lower()
    personal = [c for c in PERSONAL_CUES if c in low]
    income = [c for c in INCOME_CUES if c in low]
    if personal and not income:
        return "PERSONAL_TRANSFER", personal
    if income and not personal:
        return "BUSINESS_INCOME", income
    if income and personal:
        return "AMBIGUOUS", income + personal
    return "UNSTATED", []


def _claims(units: list[str], year: int) -> list[dict[str, Any]]:
    claims = []
    for unit in units:
        amounts = extract_amounts(unit)
        if not amounts:
            continue
        classification, cues = _classify(unit)
        for amount, matched in amounts:
            claims.append({"amount": amount, "matched_text": matched, "quote": unit,
                           "dates": extract_dates(unit, year), "classification": classification, "cues": cues})
    return claims


def _find_bank_line(lines: list[dict[str, Any]], client: str, amount: Decimal, on: date | None) -> dict | None:
    """The single bank line matching client, amount and (if known) date; None when absent or ambiguous."""
    hits = [l for l in lines if l.get("client") == client and l["amount_gbp"] == amount
            and (on is None or l["date"] == on.isoformat())]
    return hits[0] if len(hits) == 1 else None


def lie_detector(email_path: Path | str, transcript_path: Path | str, *, client_slug: str = "jordan-lee",
                 bank_lines: list[dict[str, Any]] | None = None,
                 now: datetime | None = None) -> list[dict[str, Any]]:
    """Cross-check the claims in a client's (AI-assistant) email against the client's own voice note.

    Returns one CRITICAL flag per amount where the two sources classify the same money differently."""
    email = parse_eml(email_path)
    note = parse_transcript(transcript_path)
    year = (email.timestamp or note.recorded_at or datetime(DEFAULT_AS_OF.year, 1, 1)).year
    ai_cues = [c for c in AI_ASSISTANT_CUES if c in email.body_text.lower()]
    email_claims = _claims(_paragraphs(email.body_text), year)
    note_claims = _claims(_sentences(note.text), year)
    lines = bank_lines if bank_lines is not None else load_bank_lines()
    detected_at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    flags = []
    for ec in email_claims:
        for nc in note_claims:
            if ec["amount"] != nc["amount"]:
                continue
            if ec["dates"] and nc["dates"] and not set(ec["dates"]) & set(nc["dates"]):
                continue
            if ec["classification"] == nc["classification"] or "UNSTATED" in (ec["classification"], nc["classification"]):
                continue
            on = next(iter(sorted(set(ec["dates"]) & set(nc["dates"]))), None) or (ec["dates"] or nc["dates"] or [None])[0]
            bank = _find_bank_line(lines, client_slug, ec["amount"], on)
            flag_id = f"LIE-{client_slug.upper()}-{ec['amount'].quantize(Decimal('1'))}-{on.isoformat() if on else 'nodate'}"
            flags.append({
                "flag_id": flag_id,
                "severity": "CRITICAL",
                "rule": "assistant_vs_client_voice_contradiction",
                "client_slug": client_slug,
                "amount": money_str(ec["amount"]),
                "currency": "GBP",
                "transaction_date": on.isoformat() if on else None,
                "requires_human_review": True,
                "reviewer": "Fiona Keane",
                "trust_client_ai_assistant": False,
                "summary": (f"Client's AI assistant says the £{ec['amount']:,.2f} received on "
                            f"{on.isoformat() if on else 'an unknown date'} is {CLASS_LABELS[ec['classification']]}; "
                            f"the client's own voice note says it is {CLASS_LABELS[nc['classification']]}. "
                            "Do not book it on the assistant's word: Fiona must review."),
                "evidence": [
                    {"role": "client_ai_assistant", "source_file": email.source_file, "message_id": email.message_id,
                     "sender": email.sender_email, "timestamp": email.timestamp, "quote": ec["quote"],
                     "matched_amount_text": ec["matched_text"], "classification": ec["classification"],
                     "cues": ec["cues"], "ai_assistant_cues": ai_cues, "raw_hash": email.raw_hash},
                    {"role": "client_own_voice", "source_file": note.source_file, "recorded_at": note.recorded_at,
                     "quote": nc["quote"], "matched_amount_text": nc["matched_text"],
                     "classification": nc["classification"], "cues": nc["cues"], "raw_hash": note.raw_hash},
                ],
                "bank_line": None if bank is None else {
                    "id": bank["id"], "date": bank["date"], "description": bank["description"],
                    "amount_gbp": money_str(bank["amount_gbp"]), "type": bank.get("type"),
                    "source_file": rel_source(pack_root().joinpath(*BANK_LINES_REL)), "source_row": bank["_line"],
                },
                "audit": {"source_id": flag_id, "rule_or_confidence": "deterministic:amount+date match, classification mismatch",
                          "delta": money_str(ec["amount"]), "timestamp": detected_at,
                          "actor": "practice_triage.lie_detector"},
            })
    return _jsonable(flags)


# --------------------------------------------------------------------------- queue

def _evidence_files(week_dir: Path) -> list[str]:
    if not week_dir.is_dir():
        return []
    return sorted(rel_source(p) for p in week_dir.rglob("*") if p.is_file() and p.suffix.lower() in EVIDENCE_SUFFIXES)


def _risk(next_dl: Deadline | None, as_of: date, critical: bool) -> tuple[str, list[str]]:
    reasons = []
    if critical:
        reasons.append("critical cross-check flag needs Fiona's review")
        return "CRITICAL", reasons
    if next_dl is None:
        return "LOW", ["no open deadline"]
    days = (next_dl.due_date - as_of).days
    if days < 0:
        reasons.append(f"{next_dl.obligation} overdue by {-days} days ({next_dl.status})")
        return "HIGH", reasons
    if days <= HIGH_WITHIN_DAYS:
        reasons.append(f"{next_dl.obligation} due in {days} days")
        return "HIGH", reasons
    if days <= MEDIUM_WITHIN_DAYS:
        reasons.append(f"{next_dl.obligation} due in {days} days")
        return "MEDIUM", reasons
    return "LOW", [f"next deadline in {days} days"]


def build_client_entry(slug: str, *, as_of: date, deadlines: list[Deadline], queries: list[QueryItem],
                       bank_lines: list[dict[str, Any]], pack: Path, now: datetime | None = None) -> dict[str, Any]:
    name = CLIENTS[slug]
    mine = sorted((d for d in deadlines if d.client_name == name), key=lambda d: (d.due_date, d.source_row))
    open_dls = [d for d in mine if d.is_open]
    next_dl = open_dls[0] if open_dls else None
    open_q = [q for q in queries if q.client_name == name and q.status.lower() == "open"]
    lines = [l for l in bank_lines if l.get("client") == slug]
    flags: list[dict[str, Any]] = []
    if slug == "jordan-lee":
        email, note = pack.joinpath(*JORDAN_ASSISTANT_EML), pack.joinpath(*JORDAN_VOICE_NOTE)
        if email.is_file() and note.is_file():
            flags = lie_detector(email, note, client_slug=slug, bank_lines=bank_lines, now=now)
    critical = [f for f in flags if f["severity"] == "CRITICAL"]
    risk_level, reasons = _risk(next_dl, as_of, bool(critical))
    days = (next_dl.due_date - as_of).days if next_dl else None
    if critical:
        headline = critical[0]["summary"]
    elif next_dl:
        when = f"overdue by {-days} days" if days < 0 else f"due {next_dl.due_date.isoformat()} ({days} days)"
        headline = f"{next_dl.obligation} {when}, status {next_dl.status}; {len(open_q)} open client queries."
    else:
        headline = f"No open deadlines; {len(open_q)} open client queries."
    sources = {d.source_file for d in mine} | {q.source_file for q in open_q}
    sources.add(rel_source(pack.joinpath(*BANK_LINES_REL)))
    sources.update(_evidence_files(pack / "this-week" / slug))
    for f in flags:
        sources.update(e["source_file"] for e in f["evidence"])
    return {
        "client_slug": slug,
        "client_name": name,
        "next_deadline": next_dl.due_date.isoformat() if next_dl else None,
        "days_to_deadline": days,
        "filing_type": next_dl.obligation if next_dl else None,
        "deadline_status": next_dl.status if next_dl else None,
        "deadline_owner": next_dl.owner if next_dl else None,
        "deadline_source": {"source_file": next_dl.source_file, "source_row": next_dl.source_row} if next_dl else None,
        "risk_level": risk_level,
        "risk_reasons": reasons,
        "open_decisions_count": len(open_q),
        "open_decisions": [{"item": q.item_no, "question": q.question, "channel": q.channel,
                            "date_sent": q.date_sent.isoformat(), "source_file": q.source_file,
                            "source_row": q.source_row} for q in open_q],
        "headline": headline,
        "flags": flags,
        "bank": bank_summary(lines),
        "source_files": sorted(sources),
    }


def _rank_key(entry: dict[str, Any]) -> tuple:
    return (RISK_ORDER[entry["risk_level"]], entry["next_deadline"] or "9999-12-31",
            -entry["open_decisions_count"], entry["client_slug"])


def get_practice_queue(as_of: date | None = None, pack_dir: Path | str | None = None,
                       now: datetime | None = None) -> dict[str, Any]:
    """Fiona's ranked Monday queue across all five clients (JSON-serialisable; money as decimal strings).

    `now` stamps audit records (defaults to the current UTC time); pass it for reproducible output."""
    as_of = as_of or DEFAULT_AS_OF
    now = now or datetime.now(timezone.utc)
    pack = Path(pack_dir) if pack_dir else pack_root()
    deadlines = parse_deadlines(pack.joinpath(*DEADLINES_REL))
    queries = parse_query_list(pack.joinpath(*QUERY_LIST_REL))
    bank_lines = load_bank_lines(pack.joinpath(*BANK_LINES_REL))
    known = {d.client_name for d in deadlines}
    missing = [n for n in CLIENTS.values() if n not in known]
    if missing:
        raise IngestError(f"clients missing from deadlines tracker: {missing}", rel_source(pack.joinpath(*DEADLINES_REL)))
    entries = sorted((build_client_entry(s, as_of=as_of, deadlines=deadlines, queries=queries,
                                         bank_lines=bank_lines, pack=pack, now=now) for s in CLIENTS), key=_rank_key)
    for rank, e in enumerate(entries, start=1):
        e["rank"] = rank
    critical = [f for e in entries for f in e["flags"] if f["severity"] == "CRITICAL"]
    return _jsonable({
        "as_of": as_of,
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_by": "backend.ingest.practice_triage",
        "reviewer": "Fiona Keane",
        "client_count": len(entries),
        "risk_counts": {lvl: sum(1 for e in entries if e["risk_level"] == lvl) for lvl in RISK_ORDER},
        "open_decisions_total": sum(e["open_decisions_count"] for e in entries),
        "critical_flags": critical,
        "queue": entries,
    })


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(get_practice_queue(), indent=2))
