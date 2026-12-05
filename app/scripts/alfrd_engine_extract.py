"""Run the CloseOS engine (sources/alfrd-hackathon, read-only) and print every figure the pitch datasets use.

Called by build-alfrd-datasets.ts --refresh; its output is saved as app/scripts/alfrd-engine-snapshot.json.
Nothing here does money arithmetic: every amount is a Decimal string produced by the engine itself.
Writes nothing under sources/ (no bytecode, PQC key from an in-memory seed, tests collected on a temp copy).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
SRC = Path(__file__).resolve().parents[2] / "sources" / "alfrd-hackathon"
sys.path.insert(0, str(SRC))
os.chdir(SRC)

from backend.engine import trust_shield as T  # noqa: E402
from backend.engine.advise_engine import profit_to_cash, simulate_steamline  # noqa: E402
from backend.engine.close_engine import compute_close, q2_calibration  # noqa: E402
from backend.engine.workspace import Workspace  # noqa: E402
from backend.ingest.practice_triage import get_practice_queue  # noqa: E402
from backend.ingest.price_audit import audit_price_lists  # noqa: E402
from backend.security.pqc_mldsa import PQCAuditLedger, tamper_test, verify_offline_bundle  # noqa: E402

QUEUE_AS_OF = date(2026, 12, 7)  # backend/api/main.py QUEUE_AS_OF
PQC_SEED = bytes(32)  # fixed demo seed: only sizes/counts/verdicts are exported, never keys or signatures


def boxes(summary: dict) -> dict:
    return {str(b["box"]): {"amount_gbp": b["amount_gbp"], "exact_gbp": b["exact_gbp"], "evidence_count": b["evidence_count"]}
            for b in summary["vat_return"]["boxes"]}


def q3_categories() -> list[dict]:
    res = compute_close("Q3", False, T.quarantined_refs())
    groups: dict[tuple, dict] = {}
    for line in res.lines:
        key = (line.uk_rule, str(line.to_dict()["vat_rate"]))
        g = groups.setdefault(key, {"uk_rule": key[0], "vat_rate": key[1], "lines": [], "channels": set(), "files": set()})
        g["lines"].append(line)
        g["channels"].add(line.channel)
        g["files"].add(line.source_file)
    from backend.engine.money import total
    out = []
    for g in groups.values():
        out.append({
            "uk_rule": g["uk_rule"], "vat_rate": g["vat_rate"], "line_count": len(g["lines"]),
            "net_gbp": str(total(l.net for l in g["lines"])), "vat_gbp": str(total(l.vat for l in g["lines"])),
            "channels": sorted(g["channels"]), "example_files": sorted(g["files"])[:3],
        })
    return sorted(out, key=lambda g: g["uk_rule"])


def pqc(ws: Workspace) -> dict:
    def ledger():
        led = PQCAuditLedger.from_seed(PQC_SEED)
        for ev in ws.audit.events():
            led.append_event(ev.action, ev.to_dict(), actor=ev.actor)
        sm = ws.summary("Q3")
        led.seal_vat_return(sm["vat_return"], period=sm["vat_return"]["period_key"], actor="closeos-engine")
        return led

    events_before = len(ws.audit)
    before = ledger().export_offline_bundle()
    verify_before = verify_offline_bundle(before)
    tamper = tamper_test(before, 0)
    signed, ev = ws.audit.sign_off(reviewer="Fiona Keane, ACA (Engagement Partner)", note="")
    after = ledger().export_offline_bundle()
    verify_after = verify_offline_bundle(after)
    strip = lambda v: {k: v[k] for k in ("valid", "offline_verified", "algorithm", "verified_events", "public_key_bytes", "signature_bytes", "first_failure")}
    return {
        "format": before["format"], "algorithm": before["algorithm"], "hash_algorithm": before["hash_algorithm"],
        "audit_events_before_sign_off": events_before, "verify_before_sign_off": strip(verify_before),
        "tamper_test": {k: tamper[k] for k in ("event_index", "field", "original_amount", "tampered_amount", "sha3_chain_broken",
                                               "signature_invalid", "signature_error", "next_link_broken", "tamper_detected")},
        "tamper_naive_first_failure": tamper["naive_tamper_verification"]["first_failure"],
        "tamper_forged_first_failure": tamper["forged_hash_verification"]["first_failure"],
        "sign_off": {"reviewer": ev.to_dict()["actor"], "action": ev.action, "target_id": ev.target_id,
                     "events_signed": signed, "total_events": len(ws.audit), "rule": ev.rule_or_confidence},
        "verify_after_sign_off": strip(verify_after),
    }


def sim(terms: int) -> dict:
    r = simulate_steamline(payment_terms_days=terms)
    keep = ("inputs", "opening_cash_gbp", "opening_cash_source", "min_cash_gbp", "min_cash_week", "cash_cliff_week",
            "safety_buffer_gbp", "verdict", "unit_economics", "source_file", "recommendation")
    return {**{k: r[k] for k in keep}, "weekly_series": [
        {k: w[k] for k in ("week", "week_commencing", "cash_in", "cash_out", "closing_balance")} for w in r["weekly_series"]]}


def practice() -> dict:
    q = get_practice_queue(as_of=QUEUE_AS_OF)
    rows = q.get("queue", q.get("clients", []))
    flag = q["critical_flags"][0]
    return {
        "as_of": q["as_of"], "client_count": q["client_count"], "risk_counts": q["risk_counts"],
        "open_decisions_total": q["open_decisions_total"],
        "clients": [{k: r.get(k) for k in ("client_slug", "client_name", "next_deadline", "days_to_deadline", "filing_type",
                                           "deadline_status", "deadline_owner", "risk_level", "risk_reasons", "open_decisions_count",
                                           "headline")} | {"deadline_source": r["deadline_source"],
                                                           "bank_net_gbp": (r.get("bank") or {}).get("net")} for r in rows],
        "lie_detector": {k: flag[k] for k in ("flag_id", "severity", "rule", "client_slug", "amount", "currency", "transaction_date",
                                              "requires_human_review", "reviewer", "summary", "bank_line")}
        | {"evidence": [{k: e[k] for k in ("role", "source_file", "quote", "classification")} for e in flag["evidence"]]},
    }


def collect_tests() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "alfrd-hackathon"
        shutil.copytree(SRC, copy, symlinks=True, ignore=shutil.ignore_patterns("node_modules", ".venv", "__pycache__", "frontend", "ios"))
        out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"], cwd=copy,
                             capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    m = re.search(r"(\d+) tests? collected", out.stdout)
    files = sorted({line.split("::")[0] for line in out.stdout.splitlines() if "::" in line})
    return {"command": "python -m pytest --collect-only -q (temp copy of sources/alfrd-hackathon)",
            "collected": int(m.group(1)) if m else None, "suites": files}


def main() -> None:
    ws = Workspace()
    alerts = [a.to_dict() for a in T.all_alerts()]
    price = audit_price_lists().to_dict()
    q3_before = ws.summary("Q3", False)
    exceptions_before = ws.exceptions(False)
    p2c = profit_to_cash(False)
    ingest, _ = ws.ingest_this_week()
    q3_after = ws.summary("Q3", True)
    snapshot = {
        "generator": "app/scripts/alfrd_engine_extract.py",
        "engine": "sources/alfrd-hackathon/backend (CloseOS Decimal engine, ROUND_HALF_UP)",
        "q2_calibration": q2_calibration(),
        "q2_boxes": boxes(ws.summary("Q2")),
        "q3": {"period_key": q3_before["vat_return"]["period_key"], "kpis": q3_before["kpis"], "boxes": boxes(q3_before),
               "quarantined": q3_before["vat_return"]["quarantined"], "categories": q3_categories()},
        "this_week": {
            "kpis_after": q3_after["kpis"], "boxes_after": boxes(q3_after),
            "exceptions_before": [{k: e[k] for k in ("id", "code", "status", "amount_gbp", "title")} for e in exceptions_before],
            "cleared": [{k: c[k] for k in ("id", "title", "amount_gbp", "resolution")} | {"evidence_file": c["evidence"]["source_file"]}
                        for c in ingest["cleared_exceptions"]],
            "remaining": ingest["remaining_exceptions"], "vat_diff": ingest["vat_diff"],
            "voice_note": ingest["voice_note_transcript"],
            "chase": {k: ingest["draft_whatsapp_chase"][k] for k in ("channel", "to", "items", "vat_at_stake_gbp")},
            "ingested_files": [f["source_file"] for f in ingest["ingested_files"]],
        },
        "trust_shield": {
            "alerts": [{k: a.get(k) for k in ("id", "severity", "category", "title", "source_file", "status", "amount_gbp", "target_ref", "comparison")}
                       for a in alerts],
            "price_findings": [{k: f.get(k) for k in ("id", "code", "severity", "supplier", "invoice_id", "quantity", "claimed", "verified", "delta_net_gbp", "delta_vat_gbp", "delta_gross_gbp", "title", "source_file", "price_list_file")}
                               for f in price.get("findings", [])],
        },
        "pocket_fd": {"profit_to_cash": p2c, "steamline": {str(t): sim(t) for t in (60, 34, 30)}},
        "practice_queue": practice(),
        "pqc": pqc(ws),
        "tests": collect_tests(),
    }
    json.dump(snapshot, sys.stdout, indent=2, ensure_ascii=False, default=str)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
