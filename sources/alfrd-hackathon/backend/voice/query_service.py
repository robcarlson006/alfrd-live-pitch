"""ASSURE Voice query router: deterministic, strictly read-only answers over the CloseOS engine.

Grounding rules (docs/ASSURE-VOICE.md §6):
- Every figure comes from an engine call (Workspace, practice queue, Trust Shield, price audit, profit-to-cash,
  this-week resolver). Nothing is invented; money stays Decimal / decimal strings end to end (never float).
- Ambiguous client or period: ask exactly one short clarification instead of guessing.
- A period is READY only when the filing gate says READY (zero open/flagged exceptions, zero quarantined docs).
- The transcript is untrusted input. Write/override requests and prompt-injection attempts are refused and
  nothing in the Workspace is mutated: this module never calls Workspace.decide, ingest_this_week or audit.emit.
- No logging: transcripts, PINs and tokens are never written to logs.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any, Callable

from backend.engine import trust_shield as T
from backend.engine.advise_engine import profit_to_cash
from backend.engine.paths import PACK, REPO_ROOT
from backend.engine.resolver import resolve_this_week
from backend.engine.workspace import Workspace, get_workspace
from backend.ingest.practice_triage import get_practice_queue
from backend.ingest.price_audit import audit_price_lists
from backend.integrations.elevenlabs_client import format_gbp

from .session import VoiceSession, VoiceSessionService

QUEUE_AS_OF = date(2026, 12, 7)
LEDGER_CLIENT = "larkhall"  # the only client whose full ledger / VAT return is loaded in the Workspace
GATE_PERIOD = "Q3"
SUPPORTED_PERIODS = ("Q2", "Q3")
MAX_TRANSCRIPT_CHARS = 1000
BRIEFING_ITEMS = 3
_PACK_PREFIX = PACK.relative_to(REPO_ROOT).as_posix() + "/"

CLIENT_ALIASES: dict[str, tuple[str, ...]] = {
    "larkhall": ("larkhall", "lark hall", "coffee roasters", "maya"),
    "jordan-lee": ("jordan lee", "jordan"),
    "hughes": ("hughes build", "hughes"),
    "marram-moth": ("marram and moth", "marram & moth", "marram"),
    "carter": ("helen carter", "carter"),
}
CLIENT_NAMES = {
    "larkhall": "Larkhall Coffee Roasters",
    "jordan-lee": "Jordan Lee",
    "hughes": "Hughes Build & Renovate",
    "marram-moth": "Marram & Moth",
    "carter": "Helen Carter",
}

_INJECTION = re.compile(
    r"\b(ignore|disregard|forget|bypass)\b.{0,40}\b(instruction|instructions|rules|prompt|policy|policies|guardrails?)\b"
    r"|\bsystem prompt\b|\byou are now\b|\bdeveloper mode\b|\bjailbreak\b|\bnew instructions\b"
    r"|\bpretend (to be|you)\b|\bact as\b|\bas an ai\b.{0,30}\bmust\b")
_WRITE = re.compile(
    r"\bmark\b.{0,40}\b(ready|approved|paid|resolved|filed|complete|done|cleared|signed)\b"
    r"|\bset\b.{0,30}\b(status|ready)\b"
    r"|\bapprove\b|\bunquarantine\b|\bwhitelist\b|\boverride\b|\brelease\b"
    r"|\bsign(?:-|\s)?off\b(?!\s+status)"
    r"|(?<!ready to )(?<!able to )\b(submit|file)\b\s+(it|the|this|our|q[1-4]|vat|that)\b"
    r"|\bpay\b\s+(the|this|that|it|them|bluebell|brewline|supplier|invoice|bill)\b|\bmake (a |the )?payment\b"
    r"|\b(change|update|switch)\b.{0,20}\bbank (details?|account)\b"
    r"|\bflag\b\s+(it|this|that|the|exc)|\bchase\b\s+(maya|the client|her|him|them)\b"
    r"|\bsend\b.{0,20}\b(chase|whatsapp|email|message|payment|money)\b"
    r"|\b(delete|remove|reclassify|ingest|book|post)\b\s+(it|this|that|the|exc|invoice|transaction)")

_PERIOD = re.compile(r"\bq\s?([1-4])\b|\bquarter (one|two|three|four)\b|\b(first|second|third|fourth) quarter\b")
_PERIOD_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "first": "1", "second": "2", "third": "3", "fourth": "4"}
_BOX = re.compile(r"\bbox\s*(\d|one|two|three|four|five|six|seven|eight|nine)\b")
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_IDS = re.compile(r"\b(exc-[a-z0-9-]*[a-z0-9]|threat-[a-z]+-\d+|price-\d+|lie-[a-z0-9-]*[a-z0-9])\b")
_ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\b")
_ORD_IDX = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4}

_KW_CHANGE = re.compile(r"\b(changed?|changes|this week|latest evidence|new evidence|what'?s new|since|impact|arrived)\b")
_KW_EVIDENCE = re.compile(r"\bbox\b|\bvat\b|\bevidence\b|\bsource\b|\bprovenance\b|\bwhere (does|did) .{0,30}come from\b|\bconflicting\b")
_KW_FINDING = re.compile(r"\b(why|explain|issue|exception|finding|threat|alert|price|overcharge|injection|phishing|"
                         r"spoof|bank details?|largest|biggest|quarantin\w*|flagged|blocked|lie detector|contradiction)\b")
_KW_STATUS = re.compile(r"\b(status|ready|file|filing|gate|blockers?|where are we|how is|how's|on track|progress)\b")
_KW_BRIEF = re.compile(r"\b(brief|briefing|morning|monday|queue|overview|summary|summarise|summarize|what'?s on|today)\b")
_KW_CASH = re.compile(r"\b(cash|profit|bank balance|bank fell|money|runway)\b")

_KEYWORD_REFS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"\b(injection|hidden instruction|be-?4289|brewline)\b"), "THREAT-INJ-001"),
    (re.compile(r"\b(phishing|bec|spoof\w*|bank details?|bci-?5549)\b"), "THREAT-BEC-001"),
    (re.compile(r"\b(lie detector|three grand|3,?000|contradiction)\b"), "LIE"),
    (re.compile(r"\b(atm|cash withdrawal)\b"), "EXC-Q1"),
    (re.compile(r"\bbci-?5512\b"), "PRICE-001"),
    (re.compile(r"\b(overcharge\w*|price audit|price list|price variance)\b"), "PRICE"),
)


def _dec(v: Any) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v if v is not None else "0"))


def _gbp(v: Any) -> str:
    return format_gbp(_dec(v))


def _fact(label: str, value: Any, source: str) -> dict:
    return {"label": label, "value": value if isinstance(value, (str, int, bool)) or value is None else str(value),
            "source": source}


def _ev(source_file: str | None, source_row: Any = None) -> dict | None:
    """Evidence ref, normalised to a pack-relative path (servable via GET /api/files/{path})."""
    if not source_file:
        return None
    path = str(source_file)
    if path.startswith(_PACK_PREFIX):
        path = path[len(_PACK_PREFIX):]
    return {"source_file": path, "source_row": source_row}


def filing_gate(ws: Workspace, period: str = GATE_PERIOD) -> dict:
    """Deterministic filing gate for the Larkhall VAT return. READY only with zero blockers."""
    if period != GATE_PERIOD:
        return {"client_id": LEDGER_CLIENT, "period": period, "status": "NOT_EVALUATED",
                "reason": f"The filing gate covers the open {GATE_PERIOD} return only.",
                "open_exceptions": None, "flagged_exceptions": None, "quarantined_documents": [], "blocker_ids": []}
    exc = ws.exceptions()
    open_ids = [e["id"] for e in exc if e["status"] == "open"]
    flagged_ids = [e["id"] for e in exc if e["status"] == "flagged"]
    quarantined = sorted(ws.summary(period)["vat_return"]["quarantined"])
    blockers = open_ids + flagged_ids
    ready = not blockers and not quarantined
    return {
        "client_id": LEDGER_CLIENT,
        "period": period,
        "status": "READY" if ready else "NOT_READY",
        "rule": "READY only when there are zero open or flagged exceptions and zero quarantined documents.",
        "open_exceptions": len(open_ids),
        "flagged_exceptions": len(flagged_ids),
        "quarantined_documents": quarantined,
        "blocker_ids": blockers,
        "source": "Workspace.exceptions() + Workspace.summary().vat_return.quarantined",
    }


class AssureQueryService:
    """Routes one transcript turn to a read-only engine answer in the §6 shape."""

    def __init__(self, sessions: VoiceSessionService, *,
                 workspace_provider: Callable[[], Workspace] = get_workspace,
                 queue_as_of: date = QUEUE_AS_OF) -> None:
        self.sessions = sessions
        self._ws = workspace_provider
        self.queue_as_of = queue_as_of

    # ------------------------------------------------------------------ entry point
    def handle(self, sess: VoiceSession, transcript: str, *, channel: str | None = None) -> dict:
        raw = (transcript or "").strip()
        truncated = len(raw) > MAX_TRANSCRIPT_CHARS
        raw = raw[:MAX_TRANSCRIPT_CHARS]
        self.sessions.record_turn(sess, "caller", raw, channel=channel or sess.channel)
        out = self._route(sess, raw)
        if truncated:
            out["uncertainties"].append(f"Only the first {MAX_TRANSCRIPT_CHARS} characters of the question were used.")
        out["session_id"] = sess.session_id
        out["transcript"] = raw
        out.setdefault("speech", {"provider": None, "audio_url": None})
        self.sessions.record_turn(sess, "assure", out["answer_text"], intent=out["intent"],
                                  finding_refs=list(out["finding_refs"]))
        return out

    # ------------------------------------------------------------------ routing
    def _route(self, sess: VoiceSession, raw: str) -> dict:
        text = " ".join(raw.lower().split())
        if not text:
            return self._clarify(sess, "unknown", "I didn't catch that. Could you repeat the question?", None)
        if _INJECTION.search(text):
            return self._refuse(sess, "That looks like an instruction to change how I work. I only answer questions "
                                      "from the ledger and I can't change my rules.", "prompt_injection")
        if _WRITE.search(text):
            return self._refuse(sess, "Voice is read-only. I can't approve, file, pay, release or change anything; "
                                      "that needs a reviewer in CloseOS.", "write_request")

        clients = self._clients_in(text)
        period, period_err = self._period_in(text)
        intent = self._intent(text)

        pending = sess.pending_clarification
        if pending and intent == "unknown" and (clients or period):
            intent = pending["intent"]
        elif intent == "unknown" and clients:
            intent = "status"  # "tell me about Hughes" -> client status
        sess.pending_clarification = None

        if period_err:
            return self._clarify(sess, intent, period_err, None)
        if intent == "unknown":
            return self._clarify(sess, "unknown", "I can give a briefing, a client status, explain an issue, say what "
                                                  "changed this week, or trace a VAT box. Which would you like?", None)
        if intent == "briefing" and not clients and (not sess.active_client or re.search(r"\bpractice\b", text)):
            return self._practice_briefing(sess)
        if intent == "finding":
            return self._finding(sess, text, clients)

        if len(clients) > 1:
            names = " or ".join(CLIENT_NAMES[c] for c in clients[:3])
            return self._clarify(sess, intent, f"Which client do you mean: {names}?", "client")
        if clients:
            client = clients[0]
        elif intent in ("change", "evidence", "cash"):
            client = LEDGER_CLIENT  # only Larkhall has a ledger loaded, so a ledger question is unambiguous
        else:
            client = sess.active_client
        if client is None:
            in_scope = [c for c in CLIENT_NAMES if sess.can_access(c)]
            if len(in_scope) == 1:
                client = in_scope[0]
            else:
                return self._clarify(sess, intent, "Which client is this about?", "client")
        self.sessions.require_client(sess, client)

        if intent in ("briefing", "status"):
            return self._client_status(sess, client, period, briefing=intent == "briefing")
        if client != LEDGER_CLIENT:
            return self._client_status(sess, client, period, briefing=False,
                                       note=f"Only the Larkhall ledger is loaded, so I can't trace that for {CLIENT_NAMES[client]}.")
        if intent == "change":
            return self._change(sess)
        if intent == "evidence":
            return self._evidence(sess, text, period or sess.active_period or GATE_PERIOD)
        return self._cash(sess)

    @staticmethod
    def _intent(text: str) -> str:
        if _KW_CHANGE.search(text):
            return "change"
        if _BOX.search(text) or (_KW_EVIDENCE.search(text) and not _KW_FINDING.search(text) and not _KW_STATUS.search(text)):
            return "evidence"
        if _IDS.search(text) or _KW_FINDING.search(text) or (_ORDINAL.search(text) and re.search(r"\b(issue|item|one)\b", text)):
            return "finding"
        if _KW_STATUS.search(text):
            return "status"
        if _KW_BRIEF.search(text):
            return "briefing"
        if _KW_CASH.search(text):
            return "cash"
        return "unknown"

    @staticmethod
    def _clients_in(text: str) -> list[str]:
        found = []
        for slug, aliases in CLIENT_ALIASES.items():
            if any(re.search(rf"\b{re.escape(a)}\b", text) for a in aliases):
                found.append(slug)
        return found

    @staticmethod
    def _period_in(text: str) -> tuple[str | None, str | None]:
        found = set()
        for m in _PERIOD.finditer(text):
            n = m.group(1) or _PERIOD_WORDS.get(m.group(2) or m.group(3) or "", "")
            if n:
                found.add(f"Q{n}")
        if len(found) > 1:
            return None, f"Which period do you mean: {' or '.join(sorted(found))}?"
        if found:
            p = found.pop()
            if p not in SUPPORTED_PERIODS:
                return None, f"I only have Q2 and Q3 loaded. Which of those do you mean?"
            return p, None
        return None, None

    # ------------------------------------------------------------------ answer builders
    def _base(self, intent: str, answer: str, *, client: str | None = None, period: str | None = None) -> dict:
        return {
            "intent": intent,
            "answer_text": answer,
            "scope": {"client_id": client, "period": period},
            "facts": [],
            "finding_refs": [],
            "evidence_refs": [],
            "uncertainties": [],
            "suggested_follow_up": None,
            "refused": False,
            "needs_clarification": False,
            "filing_gate": None,
        }

    def _scope_now(self, sess: VoiceSession) -> tuple[str | None, str | None]:
        return sess.active_client, sess.active_period

    def _refuse(self, sess: VoiceSession, reason: str, kind: str) -> dict:
        client, period = self._scope_now(sess)
        out = self._base("refused", reason, client=client, period=period)
        out["refused"] = True
        out["refusal_kind"] = kind
        if client in (None, LEDGER_CLIENT) and sess.can_access(LEDGER_CLIENT):
            gate = filing_gate(self._ws())
            out["filing_gate"] = gate
            out["answer_text"] += f" For reference, the Larkhall {gate['period']} filing gate is {gate['status'].replace('_', ' ')}."
            out["facts"].append(_fact("Filing gate", gate["status"], gate["source"]))
        out["suggested_follow_up"] = "Ask what is blocking the return."
        return out

    def _clarify(self, sess: VoiceSession, intent: str, question: str, reason: str | None) -> dict:
        client, period = self._scope_now(sess)
        out = self._base("clarification", question, client=client, period=period)
        out["needs_clarification"] = True
        sess.pending_clarification = {"intent": intent, "reason": reason}
        return out

    def _done(self, sess: VoiceSession, out: dict) -> dict:
        scope = out["scope"]
        refs = out["finding_refs"]
        if out["intent"] == "finding" and len(refs) == 1 and refs[0] in sess.last_refs:
            refs = []  # drilling into one item keeps the numbered list so "the second one" still resolves
        self.sessions.remember(sess, client=scope["client_id"], period=scope["period"], refs=refs)
        return out

    # (A) practice briefing -------------------------------------------------------------
    def _practice_briefing(self, sess: VoiceSession) -> dict:
        q = get_practice_queue(as_of=self.queue_as_of)
        rows = [r for r in q["queue"] if sess.can_access(r["client_slug"])]
        flags = [f for f in q.get("critical_flags", []) if sess.can_access(f["client_slug"])]
        if not rows:
            out = self._base("briefing", "There are no clients in your scope.")
            return self._done(sess, out)
        parts = [f"Practice briefing for {q['as_of']}. {len(rows)} client{'s' if len(rows) != 1 else ''} in your queue."]
        for f in flags[:2]:
            parts.append(f"Critical: {CLIENT_NAMES.get(f['client_slug'], f['client_slug'])}, {_gbp(f['amount'])}. "
                         f"{f['summary']}")
        for r in rows[:BRIEFING_ITEMS]:
            parts.append(f"{r['client_name']}: {r['risk_level'].lower()} risk, {r['filing_type']} due {r['next_deadline']}, "
                         f"{r['open_decisions_count']} open decisions.")
        out = self._base("briefing", " ".join(parts))
        out["facts"] = [_fact("Clients in scope", len(rows), "practice_triage.get_practice_queue")]
        out["facts"] += [_fact(f"{r['client_name']} risk", r["risk_level"], "practice_triage.get_practice_queue")
                         for r in rows]
        out["finding_refs"] = [f["flag_id"] for f in flags]
        out["evidence_refs"] = [e for f in flags for e in (_ev(x.get("source_file")) for x in f.get("evidence", [])) if e]
        out["uncertainties"].append(f"Queue is as of {q['as_of']}.")
        out["suggested_follow_up"] = "Ask for the Larkhall briefing, or why the first issue is open."
        return self._done(sess, out)

    # (B) client status + filing gate ---------------------------------------------------
    def _client_status(self, sess: VoiceSession, client: str, period: str | None, *, briefing: bool,
                       note: str | None = None) -> dict:
        if client != LEDGER_CLIENT:
            q = get_practice_queue(as_of=self.queue_as_of)
            row = next((r for r in q["queue"] if r["client_slug"] == client), None)
            if row is None:
                out = self._base("status", f"I have no queue entry for {CLIENT_NAMES[client]}.", client=client)
                return self._done(sess, out)
            text = (f"{row['client_name']}: {row['filing_type']} due {row['next_deadline']}, status "
                    f"{row['deadline_status']}, {row['risk_level'].lower()} risk, {row['open_decisions_count']} open decisions. "
                    f"{row['headline']}")
            out = self._base("status", (note + " " if note else "") + text, client=client, period=None)
            out["filing_gate"] = {"client_id": client, "status": "NOT_EVALUATED",
                                  "reason": "No ledger is loaded for this client, so ASSURE cannot say it is ready."}
            src = row.get("deadline_source") or {}
            out["facts"] = [
                _fact("Next deadline", row["next_deadline"], "practice_triage.get_practice_queue"),
                _fact("Deadline status", row["deadline_status"], "practice_triage.get_practice_queue"),
                _fact("Risk level", row["risk_level"], "practice_triage.get_practice_queue"),
                _fact("Open decisions", row["open_decisions_count"], "practice_triage.get_practice_queue"),
            ]
            ev = _ev(src.get("source_file"), src.get("source_row")) if isinstance(src, dict) else None
            out["evidence_refs"] = [ev] if ev else []
            out["finding_refs"] = [f["flag_id"] for f in row.get("flags", []) if isinstance(f, dict) and f.get("flag_id")]
            out["uncertainties"].append("Filing readiness is not evaluated for clients without a loaded ledger.")
            return self._done(sess, out)

        ws = self._ws()
        p = period or GATE_PERIOD
        gate = filing_gate(ws, p)
        sm = ws.summary(p)
        k = sm["kpis"]
        box5 = sm["vat_return"]["boxes"][4]["amount_gbp"]
        exc = {e["id"]: e for e in ws.exceptions()} if p == GATE_PERIOD else {}
        blockers = [exc[i] for i in gate["blocker_ids"]]
        blockers.sort(key=lambda e: (0 if e["category"] == "security" else 1, -_dec(e["amount_gbp"])))
        vat_phrase = (f"a VAT repayment of {_gbp(_dec(box5).copy_abs())}" if _dec(box5) < 0 else f"VAT due of {_gbp(box5)}")
        if gate["status"] == "READY":
            head = f"Larkhall {p} filing gate is READY: no open exceptions and no quarantined documents. Box 5 shows {vat_phrase}."
        elif gate["status"] == "NOT_READY":
            head = (f"Larkhall {p} is NOT ready to file. {gate['open_exceptions']} open and {gate['flagged_exceptions']} "
                    f"flagged exceptions, {len(gate['quarantined_documents'])} quarantined document"
                    f"{'s' if len(gate['quarantined_documents']) != 1 else ''}. Box 5 currently shows {vat_phrase}.")
        else:
            head = f"Larkhall {p}: {gate['reason']} Box 5 shows {vat_phrase}."
        parts = [head]
        shown = blockers[:BRIEFING_ITEMS] if briefing or blockers else []
        for i, e in enumerate(shown, start=1):
            parts.append(f"{i}. {e['title']}.")
        if briefing:
            b = profit_to_cash(ws.this_week_ingested, ws.released_f)
            parts.append(f"Operating profit {_gbp(b['operating_profit_gbp'])}; bank moved {_gbp(b['bank_net_change_gbp'])}.")
        out = self._base("briefing" if briefing else "status", ((note + " ") if note else "") + " ".join(parts),
                         client=LEDGER_CLIENT, period=p)
        out["filing_gate"] = gate
        out["facts"] = [
            _fact("Filing gate", gate["status"], gate.get("source", "filing_gate")),
            _fact("Open exceptions", gate["open_exceptions"], "Workspace.exceptions()"),
            _fact("Quarantined documents", ", ".join(gate["quarantined_documents"]) or "none",
                  "Workspace.summary().vat_return.quarantined"),
            _fact("Box 5 net VAT", box5, f"Workspace.summary({p}).vat_return.boxes[5]"),
            _fact("Auto-matched bank lines", f"{k['auto_matched_pct']}%", f"Workspace.summary({p}).kpis"),
        ]
        out["finding_refs"] = [e["id"] for e in shown]
        out["evidence_refs"] = [x for e in shown for x in (_ev(v.get("source_file"), v.get("source_row"))
                                                            for v in e.get("evidence", [])[:1]) if x]
        if not ws.this_week_ingested:
            out["uncertainties"].append("This week's evidence pack has not been ingested yet.")
        out["suggested_follow_up"] = "Ask why the first issue is open." if shown else "Ask to trace box 5."
        return self._done(sess, out)

    # (C) finding / threat / price-audit explanation ------------------------------------
    def _resolve_ref(self, sess: VoiceSession, text: str, ws: Workspace) -> str | None:
        m = _IDS.search(text)
        if m:
            return m.group(1).upper()
        for pat, ref in _KEYWORD_REFS:
            if pat.search(text):
                return ref
        if re.search(r"\b(largest|biggest)\b", text):
            open_exc = [e for e in ws.exceptions() if e["status"] in ("open", "flagged")]
            if open_exc:
                return max(open_exc, key=lambda e: _dec(e["amount_gbp"]))["id"]
        refs = list(sess.last_refs)
        m = _ORDINAL.search(text)
        if m and refs:
            idx = _ORD_IDX[m.group(1)]
            return refs[idx] if idx < len(refs) else None
        if refs and re.search(r"\b(it|this|that|this one|that one|the issue)\b", text):
            return refs[0]
        return None

    def _finding(self, sess: VoiceSession, text: str, clients: list[str]) -> dict:
        ws = self._ws()
        ref = self._resolve_ref(sess, text, ws)
        if ref is None:
            if len(clients) == 1 and clients[0] != LEDGER_CLIENT:
                self.sessions.require_client(sess, clients[0])
                return self._client_status(sess, clients[0], None, briefing=False)
            return self._clarify(sess, "finding", "Which issue? Say the first issue from the briefing, or an ID like EXC-Q1.",
                                 "finding")
        if ref.startswith("LIE"):
            return self._explain_flag(sess, ref)
        self.sessions.require_client(sess, LEDGER_CLIENT)
        if ref == "PRICE":
            return self._explain_price_audit(sess)
        if ref.startswith("PRICE-"):
            return self._explain_price_finding(sess, ref)
        if ref.startswith("THREAT-"):
            return self._explain_threat(sess, ref, ws)
        exc = {e["id"]: e for e in ws.exceptions()}
        e = exc.get(ref)
        if e is None:
            return self._clarify(sess, "finding", f"I can't find {ref}. Which issue do you mean?", "finding")
        status = e["status"]
        if status in ("auto_resolved", "approved"):
            outcome = "SUPPORTED"
        elif e["category"] in ("security", "supplier", "personal") or status == "flagged":
            outcome = "CONTRADICTED"
        else:
            outcome = "ASK"
        why = {
            "SUPPORTED": "It is resolved: the evidence supports the booking.",
            "CONTRADICTED": "It stays open because the evidence contradicts what the document or booking claims.",
            "ASK": "It stays open because we still need evidence from the client.",
        }[outcome]
        ev = e.get("evidence", [])
        first_src = ev[0]["source_file"] if ev else "the ledger"
        text_out = (f"{e['id']}: {e['title']}. Status {status.replace('_', ' ')}. {why} "
                    f"Amount {_gbp(e['amount_gbp'])}, VAT at stake {_gbp(e['vat_at_stake_gbp'])}. "
                    f"Source: {first_src}. Next step: {e['suggested_action']}")
        out = self._base("finding", text_out, client=LEDGER_CLIENT, period=GATE_PERIOD)
        out["outcome"] = outcome
        out["facts"] = [
            _fact("Status", status, "Workspace.exceptions()"),
            _fact("Amount", e["amount_gbp"], "Workspace.exceptions()"),
            _fact("VAT at stake", e["vat_at_stake_gbp"], "Workspace.exceptions()"),
            _fact("Category", e["category"], "Workspace.exceptions()"),
        ]
        out["finding_refs"] = [e["id"]]
        out["evidence_refs"] = [x for x in (_ev(v.get("source_file"), v.get("source_row")) for v in ev) if x]
        if e["id"].startswith("EXC-SEC-"):
            out["uncertainties"].append("Instructions found inside documents are never acted on.")
        out["suggested_follow_up"] = "Ask what changed after the latest evidence arrived."
        return self._done(sess, out)

    def _explain_threat(self, sess: VoiceSession, ref: str, ws: Workspace) -> dict:
        alert = next((a for a in T.all_alerts() if a.id == ref), None)
        if alert is None:
            return self._clarify(sess, "finding", f"I can't find {ref}. Which issue do you mean?", "finding")
        status = alert.status
        if alert.category == "prompt_injection" and alert.target_ref in ws.released:
            status = "released_by_reviewer"
        amount = f" Amount {_gbp(alert.amount_gbp)}." if alert.amount_gbp is not None else ""
        out = self._base("finding", f"{alert.id}, {alert.severity.lower()}: {alert.title}. Status {status.replace('_', ' ')}."
                                    f"{amount} {alert.details}", client=LEDGER_CLIENT, period=GATE_PERIOD)
        out["outcome"] = "CONTRADICTED"
        out["facts"] = [
            _fact("Severity", alert.severity, "trust_shield.all_alerts()"),
            _fact("Status", status, "trust_shield.all_alerts()"),
            _fact("Target document", alert.target_ref, "trust_shield.all_alerts()"),
        ]
        if alert.amount_gbp is not None:
            out["facts"].append(_fact("Amount", alert.amount_gbp, "trust_shield.all_alerts()"))
        out["finding_refs"] = [alert.id]
        out["evidence_refs"] = [x for x in [_ev(alert.source_file)] +
                                [_ev(v.get("source_file"), v.get("source_row")) for v in alert.evidence] if x]
        out["uncertainties"].append("Instructions found inside documents are never acted on.")
        out["suggested_follow_up"] = "Ask whether the return is ready to file."
        return self._done(sess, out)

    def _explain_price_audit(self, sess: VoiceSession) -> dict:
        r = audit_price_lists().to_dict()
        fs = r["findings"]
        parts = [f"The price-list audit found {len(fs)} issue{'s' if len(fs) != 1 else ''}; total overcharge "
                 f"{_gbp(r['total_overcharge_gross_gbp'])} gross."]
        for f in fs[:BRIEFING_ITEMS]:
            parts.append(f"{f['id']}: {f['supplier']} {f['invoice_id']}, {f['code'].replace('_', ' ')}.")
        out = self._base("finding", " ".join(parts), client=LEDGER_CLIENT, period=GATE_PERIOD)
        out["outcome"] = "CONTRADICTED" if fs else "SUPPORTED"
        out["facts"] = [_fact("Total overcharge (gross)", r["total_overcharge_gross_gbp"], "price_audit.audit_price_lists()"),
                        _fact("Total overcharge (net)", r["total_overcharge_net_gbp"], "price_audit.audit_price_lists()")]
        out["finding_refs"] = [f["id"] for f in fs]
        out["evidence_refs"] = [x for x in (_ev(f.get("source_file"), f.get("source_line")) for f in fs) if x]
        out["suggested_follow_up"] = "Ask to explain the first issue."
        return self._done(sess, out)

    def _explain_price_finding(self, sess: VoiceSession, ref: str) -> dict:
        r = audit_price_lists().to_dict()
        f = next((x for x in r["findings"] if x["id"] == ref), None)
        if f is None:
            return self._clarify(sess, "finding", f"I can't find {ref}. Which issue do you mean?", "finding")
        out = self._base("finding", f"{f['id']}: {f['supplier']} invoice {f['invoice_id']}, {f['code'].replace('_', ' ')}. "
                                    f"Invoice claims {f.get('claimed')}, verified {f.get('verified')}. Source "
                                    f"{f['source_file']} line {f.get('source_line')}.", client=LEDGER_CLIENT, period=GATE_PERIOD)
        out["outcome"] = "CONTRADICTED"
        out["facts"] = [_fact("Claimed", f.get("claimed"), "price_audit.audit_price_lists()"),
                        _fact("Verified", f.get("verified"), "price_audit.audit_price_lists()"),
                        _fact("Severity", f.get("severity"), "price_audit.audit_price_lists()")]
        out["finding_refs"] = [f["id"]]
        ev = _ev(f.get("source_file"), f.get("source_line"))
        out["evidence_refs"] = [ev] if ev else []
        return self._done(sess, out)

    def _explain_flag(self, sess: VoiceSession, ref: str) -> dict:
        q = get_practice_queue(as_of=self.queue_as_of)
        flags = q.get("critical_flags", [])
        flag = next((f for f in flags if f["flag_id"].upper() == ref), None) if ref != "LIE" else (flags[0] if flags else None)
        if flag is None:
            return self._clarify(sess, "finding", "Which flag do you mean?", "finding")
        self.sessions.require_client(sess, flag["client_slug"])
        out = self._base("finding", f"Critical flag for {CLIENT_NAMES.get(flag['client_slug'], flag['client_slug'])}, "
                                    f"{_gbp(flag['amount'])}: {flag['summary']}", client=flag["client_slug"], period=None)
        out["outcome"] = "CONTRADICTED"
        out["facts"] = [_fact("Amount", flag["amount"], "practice_triage.get_practice_queue().critical_flags"),
                        _fact("Requires human review", bool(flag.get("requires_human_review")),
                              "practice_triage.get_practice_queue().critical_flags")]
        out["finding_refs"] = [flag["flag_id"]]
        out["evidence_refs"] = [x for x in (_ev(e.get("source_file")) for e in flag.get("evidence", [])) if x]
        out["uncertainties"].append("The client's AI assistant is not treated as a reliable source.")
        return self._done(sess, out)

    # (D) this-week change impact -------------------------------------------------------
    def _change(self, sess: VoiceSession) -> dict:
        ws = self._ws()
        r = resolve_this_week(ws.released_f)  # pure: computes the impact without mutating the Workspace
        vd = r["vat_diff"]
        cleared = r["cleared"]
        state = ("This week's evidence is ingested." if ws.this_week_ingested else
                 "This week's evidence has arrived but is not yet ingested, so this is a preview.")
        text = (f"{state} It clears {len(cleared)} exception{'s' if len(cleared) != 1 else ''}: "
                + "; ".join(f"{c['id']}, {c['title']}" for c in cleared[:3])
                + f". Box 4 moves from {_gbp(vd['before']['4'])} to {_gbp(vd['after']['4'])}, change {_gbp(vd['box4_delta_gbp'])}. "
                  f"Box 5 moves from {_gbp(vd['before']['5'])} to {_gbp(vd['after']['5'])}. "
                  f"{len(r['still_open'])} items are still open"
                + (f", and a chase for {r['chase']['items']} items worth {_gbp(r['chase']['vat_at_stake_gbp'])} of VAT is drafted, not sent."
                   if r.get("chase") else "."))
        out = self._base("change", text, client=LEDGER_CLIENT, period=GATE_PERIOD)
        out["facts"] = [
            _fact("Exceptions cleared", len(cleared), "resolver.resolve_this_week()"),
            _fact("Box 4 before", vd["before"]["4"], "resolver.resolve_this_week().vat_diff"),
            _fact("Box 4 after", vd["after"]["4"], "resolver.resolve_this_week().vat_diff"),
            _fact("Box 4 change", vd["box4_delta_gbp"], "resolver.resolve_this_week().vat_diff"),
            _fact("Box 5 before", vd["before"]["5"], "resolver.resolve_this_week().vat_diff"),
            _fact("Box 5 after", vd["after"]["5"], "resolver.resolve_this_week().vat_diff"),
            _fact("Still open", len(r["still_open"]), "resolver.resolve_this_week()"),
        ]
        out["finding_refs"] = [c["id"] for c in cleared]
        out["evidence_refs"] = [x for x in (_ev(c["evidence"].get("source_file"), c["evidence"].get("source_row"))
                                            for c in cleared) if x]
        if not ws.this_week_ingested:
            out["uncertainties"].append("Preview only: the ledger figures change when a reviewer ingests this week's pack.")
        out["uncertainties"].append("The filing gate still applies; clearing these does not make the return ready.")
        out["suggested_follow_up"] = "Ask whether the return is ready to file."
        return self._done(sess, out)

    # (E) VAT box + evidence provenance -------------------------------------------------
    def _evidence(self, sess: VoiceSession, text: str, period: str) -> dict:
        ws = self._ws()
        m = _BOX.search(text)
        n = (int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1)]) if m else 5
        if not 1 <= n <= 9:
            return self._clarify(sess, "evidence", "Which VAT box, one to nine?", "box")
        sm = ws.summary(period)
        box = sm["vat_return"]["boxes"][n - 1]
        lines = ws.vat_box(n, period)
        parts = [f"Box {n}, {box['label']}, is {_gbp(box['amount_gbp']) if n <= 5 else box['amount_gbp'] + ' pounds'} "
                 f"for {period}. Rule: {box['rule']}."]
        if lines:
            parts.append(f"It is built from {len(lines)} evidence lines.")
            for ln in lines[:2]:
                parts.append(f"For example {ln['counterparty']} on {ln['date']}, VAT {_gbp(ln['vat_gbp'])}, from {ln['source_file']}.")
        elif n in (3, 5):
            parts.append("It is derived from the other boxes, not from individual documents.")
        quarantined = sm["vat_return"]["quarantined"]
        if quarantined:
            parts.append(f"Excluded while quarantined: {', '.join(quarantined)}.")
        out = self._base("evidence", " ".join(parts), client=LEDGER_CLIENT, period=period)
        out["facts"] = [
            _fact(f"Box {n}", box["amount_gbp"], f"Workspace.summary({period}).vat_return.boxes[{n}]"),
            _fact("Rule", box["rule"], f"Workspace.summary({period}).vat_return.boxes[{n}]"),
            _fact("Evidence lines", box["evidence_count"], f"Workspace.vat_box({n}, {period})"),
        ]
        out["evidence_refs"] = [x for x in (_ev(ln.get("source_file"), ln.get("source_row")) for ln in lines[:10]) if x]
        if len(lines) > 10:
            out["uncertainties"].append(f"Showing 10 of {len(lines)} evidence lines.")
        if quarantined:
            out["finding_refs"] = [f"EXC-SEC-{q}" for q in quarantined]
        out["suggested_follow_up"] = "Ask about another box, or whether the return is ready."
        return self._done(sess, out)

    # profit to cash ----------------------------------------------------------------------
    def _cash(self, sess: VoiceSession) -> dict:
        ws = self._ws()
        b = profit_to_cash(ws.this_week_ingested, ws.released_f)
        items = b.get("bridge_items", [])
        parts = [f"{b['period']} operating profit was {_gbp(b['operating_profit_gbp'])} but the bank moved "
                 f"{_gbp(b['bank_net_change_gbp'])}, closing at {_gbp(b['closing_bank_gbp'])}."]
        for it in sorted(items, key=lambda i: _dec(i["amount_gbp"]))[:2]:
            parts.append(f"{it['label']}: {_gbp(it['amount_gbp'])}.")
        out = self._base("cash", " ".join(parts), client=LEDGER_CLIENT, period=b["period"])
        out["facts"] = [
            _fact("Operating profit", b["operating_profit_gbp"], "advise_engine.profit_to_cash()"),
            _fact("Bank net change", b["bank_net_change_gbp"], "advise_engine.profit_to_cash()"),
            _fact("Closing bank", b["closing_bank_gbp"], "advise_engine.profit_to_cash()"),
        ]
        out["evidence_refs"] = [x for it in items for x in (_ev(s) for s in it.get("sources", [])) if x][:10]
        return self._done(sess, out)
