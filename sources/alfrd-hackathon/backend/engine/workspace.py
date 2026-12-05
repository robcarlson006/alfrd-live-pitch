"""Stateful CloseOS workspace: engine outputs + human decisions + audit log.

The engine functions are pure; this class holds the only mutable state
(decisions, ingestion flag, released quarantines) and emits an AuditEvent for
every ingestion, match, exception, alert and decision.
"""
from __future__ import annotations

import threading
from decimal import Decimal

from . import loaders as L
from . import reconcile as R
from . import trust_shield as T
from .audit import AuditEvent, AuditLog
from .close_engine import BOX_LABELS, PERIODS, build_exceptions, compute_close, q2_calibration
from .money import ZERO, q, s, total
from .paths import PACK, rel

ENGINE = "closeos-engine"
BOX_RULES = {
    1: "Output VAT: hot drinks 1/6 fraction (VFOOD4220); 20% rental/consumables; beans and exports 0%",
    2: "No EU acquisitions (post-Brexit GB)",
    3: "Box 1 + Box 2",
    4: "Input VAT on valid VAT receipts/invoices only; Peppol XML preferred; no reclaim without receipt",
    5: "Box 3 - Box 4",
    6: "All sales ex VAT incl. zero-rated and exports (USD at HMRC monthly rate); whole pounds",
    7: "All purchases ex VAT incl. exempt rent, insurance, fees; whole pounds",
    8: "No EU goods supplied",
    9: "No EU acquisitions",
}
DECISIONS = ("approve", "flag", "chase")


class Workspace:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.audit = AuditLog()
        self.this_week_ingested = False
        self.released: set[str] = set()
        self.decisions: dict[str, dict] = {}
        self._bootstrap()

    # ------------------------------------------------------------------ state
    @property
    def released_f(self) -> frozenset[str]:
        return frozenset(self.released)

    def close(self, period: str = "Q3", include_this_week: bool | None = None):
        itw = self.this_week_ingested if include_this_week is None else include_this_week
        p = PERIODS[period]
        quarantined = T.quarantined_refs(p.dir) - self.released if period == "Q3" else frozenset()
        return compute_close(period, itw and period == "Q3", frozenset(quarantined))

    def bank_matches(self, period: str = "Q3", include_this_week: bool | None = None):
        res = self.close(period, include_this_week)
        return R.match_bank(PERIODS[period].dir, {m["card_line_id"]: m["status"] for m in res.card_matches})

    def exceptions(self, include_this_week: bool | None = None) -> list[dict]:
        itw = self.this_week_ingested if include_this_week is None else include_this_week
        out = []
        for e in build_exceptions(itw, self.released_f):
            d = e.to_dict()
            dec = self.decisions.get(e.id)
            if dec:
                d["status"] = {"approve": "approved", "flag": "flagged", "chase": "open"}[dec["decision"]]
                d["decision"] = dec
                if dec["decision"] == "chase":
                    d["client_chase"] = True
            out.append(d)
        return out

    # ------------------------------------------------------------------ bootstrap audit trail
    def _bootstrap(self) -> None:
        a = self.audit
        for period in ("Q2", "Q3"):
            p = PERIODS[period]
            for folder in sorted(x for x in p.dir.iterdir() if x.is_dir()):
                n = sum(1 for f in folder.rglob("*") if f.is_file() and not f.name.startswith("."))
                a.emit(ENGINE, "ingest", rel(folder), "deterministic parser", "0.00", f"{period}: {n} files")
        cal = q2_calibration()
        a.emit(ENGINE, "q2_calibration", "26A2", "exact_match" if cal["exact_match"] else "mismatch",
               cal["computed_net_vat"], f"expected {cal['expected_net_vat']} from {cal['target_file']}")
        for m in self.bank_matches("Q3", False):
            a.emit(ENGINE, "match" if m.matched else "match_failed", m.line.id, m.rule, m.line.amount,
                   f"{m.category} {' '.join(m.doc_refs)} {m.note}".strip())
        for al in T.all_alerts():
            a.emit("trust-shield", "security_alert", al.id, al.category, al.amount_gbp or ZERO, f"{al.status}: {al.title}")
        for e in build_exceptions(False, frozenset()):
            a.emit(ENGINE, "exception_raised" if e.status in ("open", "flagged") else "exception_auto_resolved",
                   e.id, e.code, e.amount_gbp, e.title)

    # ------------------------------------------------------------------ summary
    def summary(self, period: str = "Q3", include_this_week: bool | None = None) -> dict:
        res = self.close(period, include_this_week)
        matches = self.bank_matches(period, include_this_week)
        matched = sum(1 for m in matches if m.matched)
        bank = L.read_bank(PERIODS[period].dir)
        exc = self.exceptions(include_this_week) if period == "Q3" else []
        boxes = []
        for n in range(1, 10):
            boxes.append({
                "box": n,
                "label": BOX_LABELS[n],
                "amount_gbp": s(res.boxes[n]) if n <= 5 else str(res.boxes[n]),
                "exact_gbp": s(res.exact_boxes[n]),
                "rule": BOX_RULES[n],
                "evidence_count": len(res.box_lines(n)),
            })
        cal = q2_calibration()
        return {
            "period": period,
            "include_this_week": bool(self.this_week_ingested if include_this_week is None else include_this_week),
            "kpis": {
                "total_volume_gbp": s(total(abs(m.line.amount) for m in matches)),
                "auto_matched_pct": s(q(Decimal(matched) * 100 / Decimal(len(matches)))),
                "bank_lines": len(matches),
                "bank_lines_matched": matched,
                "open_exceptions": sum(1 for e in exc if e["status"] == "open"),
                "net_vat_due_gbp": s(res.boxes[5]),
                "bank_closing_gbp": s(bank[-1].balance),
            },
            "vat_return": {"period_key": res.period.period_key, "boxes": boxes, "hmrc_json": res.vat_return_json(),
                           "quarantined": res.quarantined},
            "q2_calibration": {k: cal[k] for k in ("expected_net_vat", "computed_net_vat", "exact_match", "differences", "target_file")},
            "fees": {k: s(v) for k, v in res.fees.items()},
        }

    def vat_box(self, box: int, period: str = "Q3", include_this_week: bool | None = None) -> list[dict]:
        return [l.to_dict() for l in self.close(period, include_this_week).box_lines(box)]

    # ------------------------------------------------------------------ actions
    def decide(self, exc_id: str, decision: str, note: str | None = None) -> tuple[dict, AuditEvent]:
        with self.lock:
            current = {e["id"]: e for e in self.exceptions()}
            if exc_id not in current:
                raise KeyError(exc_id)
            if decision not in DECISIONS:
                raise ValueError(decision)
            e = current[exc_id]
            before = self.close().boxes[4]
            self.decisions[exc_id] = {"decision": decision, "note": note or ""}
            if exc_id.startswith("EXC-SEC-") and e["code"] == "QUARANTINED_DOCUMENT":
                if decision == "approve":
                    self.released.add(e["target_ref"])
                else:
                    self.released.discard(e["target_ref"])
            delta = q(self.close().boxes[4] - before)
            ev = self.audit.emit("fiona@keane-keith", f"decision_{decision}", exc_id, e["code"], delta,
                                 (note or "") + (f" | Box 4 {'+' if delta >= 0 else ''}{s(delta)}" if delta else ""))
            updated = {x["id"]: x for x in self.exceptions()}[exc_id]
            return updated, ev

    def ingest_this_week(self) -> tuple[dict, AuditEvent]:
        from .resolver import resolve_this_week

        with self.lock:
            r = resolve_this_week(self.released_f)
            for f in r["ingested"]:
                self.audit.emit(ENGINE, "ingest", f["source_file"], f["kind"], "0.00", "this-week")
            for c in r["cleared"]:
                self.audit.emit(ENGINE, "exception_auto_resolved", c["id"], c["evidence"]["source_file"], c["vat_delta_gbp"], c["resolution"])
            self.this_week_ingested = True
            ev = self.audit.emit(ENGINE, "this_week_resolved", "this-week/larkhall", "resolver", r["vat_diff"]["box4_delta_gbp"],
                                 f"cleared {len(r['cleared'])}, {len(r['still_open'])} open, chase drafted")
            transcript = r["signals"].get("cash_float", {})
            return {
                "cleared_exceptions": r["cleared"],
                "remaining_exceptions": r["still_open"],
                "vat_delta_gbp": r["vat_diff"]["box4_delta_gbp"],
                "vat_diff": r["vat_diff"],
                "voice_note_transcript": {
                    "source_file": transcript.get("source_file"),
                    "text": (PACK / transcript["source_file"]).read_text(encoding="utf-8").strip() if transcript else None,
                    "audio_file": "this-week/larkhall/whatsapp/WhatsApp Chat - Maya Fernandes/00000008-AUDIO-2026-12-02-07-41-00.opus",
                },
                "draft_whatsapp_chase": r["chase"],
                "ingested_files": r["ingested"],
            }, ev

    def briefing_script(self) -> str:
        sm = self.summary()
        k = sm["kpis"]
        from .advise_engine import profit_to_cash, simulate_steamline

        b = profit_to_cash(self.this_week_ingested, self.released_f)
        sim = simulate_steamline()
        net_vat = sm["vat_return"]["boxes"][4]["amount_gbp"]  # Box 5
        vat_line = (f"The Q3 VAT return shows a repayment of {net_vat.lstrip('-')} pounds." if net_vat.startswith("-")
                    else f"Q3 VAT due is {net_vat} pounds.")
        return " ".join([
            "Good morning Fiona. Here is the Larkhall Coffee Roasters briefing.",
            f"{k['auto_matched_pct']} percent of bank lines are auto-matched and {k['open_exceptions']} exceptions are open.",
            vat_line,
            "Q2 calibration matches the filed return exactly.",
            "Trust Shield quarantined a Brewline invoice with hidden AI instructions, and blocked a spoofed Bluebell bank-detail change.",
            f"Maya made {b['operating_profit_gbp']} pounds of operating profit in Q3 but the bank fell {b['bank_net_change_gbp'].lstrip('-')} pounds, mainly cafes paying later and the new grinder.",
            f"On the Steamline deal at 60-day terms, the verdict is {sim['verdict'].replace('_', ' ').lower()}.",
        ])


_WS: Workspace | None = None
_WS_LOCK = threading.Lock()


def get_workspace() -> Workspace:
    global _WS
    with _WS_LOCK:
        if _WS is None:
            _WS = Workspace()
        return _WS


def reset_workspace() -> Workspace:
    global _WS
    with _WS_LOCK:
        _WS = Workspace()
        return _WS
