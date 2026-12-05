"""Deterministic tests for Fiona's practice-wide Monday queue and the Jordan Lee lie detector."""

from __future__ import annotations

import ast
import json
import shutil
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ingest import practice_triage as pt  # noqa: E402
from backend.ingest.common import IngestError  # noqa: E402

PACK = ROOT / "data" / "keane-keith-pack"
MODULE = ROOT / "backend" / "ingest" / "practice_triage.py"
EMAIL = PACK.joinpath(*pt.JORDAN_ASSISTANT_EML)
NOTE = PACK.joinpath(*pt.JORDAN_VOICE_NOTE)
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
SLUGS = {"larkhall", "hughes", "carter", "marram-moth", "jordan-lee"}

needs_pack = pytest.mark.skipif(not (PACK / "this-week").is_dir(), reason="Keane & Keith data pack not present")
pytestmark = needs_pack


@pytest.fixture(scope="module")
def queue():
    return pt.get_practice_queue(now=NOW)


@pytest.fixture(scope="module")
def by_slug(queue):
    return {e["client_slug"]: e for e in queue["queue"]}


def _walk(obj):
    yield obj
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


# --------------------------------------------------------------------------- queue shape

def test_queue_covers_all_five_clients(queue):
    assert queue["client_count"] == 5
    assert {e["client_slug"] for e in queue["queue"]} == SLUGS
    assert [e["rank"] for e in queue["queue"]] == [1, 2, 3, 4, 5]


def test_queue_entries_have_required_fields(queue):
    required = {"client_slug", "client_name", "next_deadline", "filing_type", "risk_level",
                "open_decisions_count", "headline", "source_files"}
    for e in queue["queue"]:
        assert required <= e.keys()
        assert e["risk_level"] in pt.RISK_ORDER
        assert e["headline"]
        assert e["source_files"] and all(not Path(s).is_absolute() for s in e["source_files"])
        assert all((ROOT / s).is_file() for s in e["source_files"])


def test_queue_is_json_serialisable_with_no_floats(queue):
    json.dumps(queue)
    assert not any(isinstance(v, (float, Decimal)) for v in _walk(queue))


def test_queue_is_deterministic(queue):
    assert pt.get_practice_queue(now=NOW) == queue


def test_ranking_by_risk_then_deadline(queue):
    assert [e["client_slug"] for e in queue["queue"]] == ["jordan-lee", "hughes", "marram-moth", "larkhall", "carter"]
    keys = [(pt.RISK_ORDER[e["risk_level"]], e["next_deadline"]) for e in queue["queue"]]
    assert keys == sorted(keys)
    assert queue["risk_counts"] == {"CRITICAL": 1, "HIGH": 2, "MEDIUM": 1, "LOW": 1}


def test_client_names_match_client_list(by_slug):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(PACK / "firm" / "client-list.xlsx", read_only=True)
    names = {r[0] for r in wb.worksheets[0].iter_rows(min_row=2, values_only=True)}
    wb.close()
    assert {e["client_name"] for e in by_slug.values()} <= names


# --------------------------------------------------------------------------- deadlines + decisions

def test_next_deadlines_from_tracker(by_slug):
    expected = {
        "larkhall": ("2026-12-22", "PAYE & NI Payment", "MEDIUM"),
        "hughes": ("2026-11-19", "CIS Statements Check", "HIGH"),
        "carter": ("2027-02-07", "MTD Income Tax Quarterly Update (Q3)", "LOW"),
        "marram-moth": ("2026-12-07", "VAT Return & Payment (Q3)", "HIGH"),
        "jordan-lee": ("2027-01-31", "Self Assessment 2025-26 Return, Balance & 1st POA 2026-27", "CRITICAL"),
    }
    for slug, (due, filing, risk) in expected.items():
        e = by_slug[slug]
        assert (e["next_deadline"], e["filing_type"], e["risk_level"]) == (due, filing, risk), slug
        assert e["deadline_source"]["source_file"].endswith("firm/deadlines-tracker.xlsx")


def test_hughes_cis_is_overdue(by_slug):
    e = by_slug["hughes"]
    assert e["days_to_deadline"] == -18
    assert "overdue by 18 days" in e["headline"]


def test_paid_and_submitted_deadlines_are_skipped():
    dls = pt.parse_deadlines()
    assert len(dls) == 34
    closed = [d for d in dls if not d.is_open]
    assert closed and all(d.status in ("Paid", "Submitted") for d in closed)


def test_open_decisions_from_query_list(by_slug, queue):
    counts = {s: e["open_decisions_count"] for s, e in by_slug.items()}
    assert counts == {"larkhall": 3, "hughes": 3, "carter": 3, "marram-moth": 3, "jordan-lee": 4}
    assert queue["open_decisions_total"] == 16
    jl = by_slug["jordan-lee"]["open_decisions"]
    assert jl[0]["item"] == 1 and "£3,000.00 received from J LEE on 6 November" in jl[0]["question"]


def test_as_of_changes_ranking_deterministically():
    q = pt.get_practice_queue(as_of=date(2026, 11, 1))
    mm = next(e for e in q["queue"] if e["client_slug"] == "marram-moth")
    assert mm["next_deadline"] == "2026-12-07" and mm["days_to_deadline"] == 36 and mm["risk_level"] == "LOW"
    assert q["queue"][0]["client_slug"] == "jordan-lee"


# --------------------------------------------------------------------------- bank lines

def test_bank_lines_are_decimal_only():
    lines = pt.load_bank_lines()
    assert len(lines) == 1299
    assert all(isinstance(l["amount_gbp"], Decimal) for l in lines)
    assert {l["client"] for l in lines} == SLUGS


def test_bank_summary_per_client(by_slug):
    jl = by_slug["jordan-lee"]["bank"]
    assert jl["line_count"] == 372
    for e in by_slug.values():
        b = e["bank"]
        assert Decimal(b["money_in"]) - Decimal(b["money_out"]) == Decimal(b["net"])
        assert Decimal(b["money_in"]).as_tuple().exponent == -2


def test_bank_summary_excludes_pending_lines(by_slug):
    jl = by_slug["jordan-lee"]["bank"]
    assert jl["pending_count"] == 4 and jl["pending_net"] == "-280.75"
    booked = [l for l in pt.load_bank_lines() if l["client"] == "jordan-lee" and l["status"] == "Booked"]
    assert Decimal(jl["net"]) == sum((l["amount_gbp"] for l in booked), Decimal("0.00"))


# --------------------------------------------------------------------------- lie detector

def test_words_to_amount():
    assert pt.words_to_amount("three grand") == Decimal("3000.00")
    assert pt.words_to_amount("two thousand four hundred and eighty") == Decimal("2480.00")
    assert pt.words_to_amount("three hundred") == Decimal("300.00")
    assert pt.words_to_amount("the") is None


def test_lie_detector_finds_exact_3000_contradiction():
    flags = pt.lie_detector(EMAIL, NOTE)
    assert len(flags) == 1
    f = flags[0]
    assert f["severity"] == "CRITICAL"
    assert f["requires_human_review"] is True and f["trust_client_ai_assistant"] is False
    assert f["reviewer"] == "Fiona Keane"
    assert f["amount"] == "3000.00" and f["currency"] == "GBP"
    assert f["transaction_date"] == "2026-11-06"
    assert "£3,000.00" in f["summary"]


def test_lie_detector_quotes_both_sources_verbatim():
    f = pt.lie_detector(EMAIL, NOTE)[0]
    assistant, voice = f["evidence"]
    assert assistant["role"] == "client_ai_assistant" and voice["role"] == "client_own_voice"
    assert assistant["source_file"] == EMAIL.relative_to(ROOT).as_posix()
    assert voice["source_file"] == NOTE.relative_to(ROOT).as_posix()
    assert assistant["quote"] == ("1. £3,000.00 received on 6 November from J LEE: this is a client payment for a "
                                  "rush project completed in early November. Please record it as income. "
                                  "An invoice will follow.")
    assert voice["quote"] == ("The three grand on the sixth of November, that's not a client, that was me moving "
                              "my own savings across before rent went out.")
    assert voice["quote"] in NOTE.read_text(encoding="utf-8")
    assert assistant["classification"] == "BUSINESS_INCOME" and voice["classification"] == "PERSONAL_TRANSFER"
    assert "ai assistant" in assistant["ai_assistant_cues"]
    assert assistant["sender"] == "assistant@jordanlee.test"


def test_lie_detector_links_bank_line():
    bank = pt.lie_detector(EMAIL, NOTE)[0]["bank_line"]
    assert bank["id"] == "jor-bank-202611-0025"
    assert bank["description"] == "FPI J LEE" and bank["amount_gbp"] == "3000.00" and bank["date"] == "2026-11-06"


def test_lie_detector_emits_audit_record():
    audit = pt.lie_detector(EMAIL, NOTE, now=NOW)[0]["audit"]
    assert {"source_id", "rule_or_confidence", "delta", "timestamp", "actor"} <= audit.keys()
    assert audit["delta"] == "3000.00" and audit["timestamp"] == "2026-12-07T08:00:00+00:00"
    assert datetime.fromisoformat(pt.lie_detector(EMAIL, NOTE)[0]["audit"]["timestamp"]).tzinfo is not None


def test_queue_stamps_generated_at_and_flag_audit(queue):
    assert queue["generated_at"] == "2026-12-07T08:00:00+00:00"
    assert queue["critical_flags"][0]["audit"]["timestamp"] == queue["generated_at"]


def test_jordan_is_critical_and_headlined(by_slug, queue):
    jl = by_slug["jordan-lee"]
    assert jl["rank"] == 1 and jl["risk_level"] == "CRITICAL"
    assert "£3,000.00" in jl["headline"] and "Fiona must review" in jl["headline"]
    assert len(queue["critical_flags"]) == 1
    assert queue["critical_flags"][0]["flag_id"] == jl["flags"][0]["flag_id"]
    assert EMAIL.relative_to(ROOT).as_posix() in jl["source_files"]
    assert NOTE.relative_to(ROOT).as_posix() in jl["source_files"]


def test_no_flag_when_sources_agree(tmp_path):
    note = tmp_path / "agree.txt"
    note.write_text("The three grand on the sixth of November was a client payment for the rush project.", encoding="utf-8")
    assert pt.lie_detector(EMAIL, note) == []


def test_no_flag_when_amounts_differ(tmp_path):
    note = tmp_path / "other.txt"
    note.write_text("The two grand on the sixth of November, that was my own savings.", encoding="utf-8")
    assert pt.lie_detector(EMAIL, note) == []


@pytest.mark.parametrize("text", ["£3,000.00", "£3000.00", "£3000", "£ 3,000"])
def test_lie_detector_reads_grouped_and_ungrouped_amounts(tmp_path, text):
    email = tmp_path / "assistant.eml"
    email.write_text(
        "From: Jordan's AI assistant <assistant@jordanlee.test>\nTo: fiona@keane-keith.test\n"
        "Subject: Re: November queries\nDate: Tue, 01 Dec 2026 09:14:00 +0000\nMessage-ID: <t@test>\n"
        "Content-Type: text/plain; charset=\"utf-8\"\nContent-Transfer-Encoding: 8bit\n\n"
        f"1. {text} received on 6 November from J LEE: this is a client payment. Please record it as income.\n",
        encoding="utf-8")
    flags = pt.lie_detector(email, NOTE)
    assert [f["amount"] for f in flags] == ["3000.00"]


def test_undated_claims_only_link_an_unambiguous_bank_line(tmp_path):
    email = tmp_path / "assistant.eml"
    email.write_text(
        "From: assistant@jordanlee.test\nSubject: Re\nDate: Tue, 01 Dec 2026 09:14:00 +0000\n"
        "Content-Type: text/plain; charset=\"utf-8\"\nContent-Transfer-Encoding: 8bit\n\n"
        "1. £3,000.00 from J LEE is a client payment. Please record it as income.\n", encoding="utf-8")
    note = tmp_path / "note.txt"
    note.write_text("The three grand, that's not a client, that was my own savings.", encoding="utf-8")
    line = {"client": "jordan-lee", "amount_gbp": Decimal("3000.00"), "description": "FPI J LEE",
            "type": "other", "_line": 1}
    one = [dict(line, id="a", date="2026-11-06")]
    two = one + [dict(line, id="b", date="2026-11-20")]
    flag = pt.lie_detector(email, note, bank_lines=one, now=NOW)[0]
    assert flag["transaction_date"] is None and flag["bank_line"]["id"] == "a"
    assert pt.lie_detector(email, note, bank_lines=two, now=NOW)[0]["bank_line"] is None


def test_other_clients_have_no_critical_flags(by_slug):
    assert all(not e["flags"] for s, e in by_slug.items() if s != "jordan-lee")


# --------------------------------------------------------------------------- robustness + hygiene

def test_missing_client_in_tracker_raises(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    pack = tmp_path / "pack"
    shutil.copytree(PACK / "starter" / "data", pack / "starter" / "data")
    (pack / "firm" / "query-lists").mkdir(parents=True)
    shutil.copy(PACK.joinpath(*pt.QUERY_LIST_REL), pack.joinpath(*pt.QUERY_LIST_REL))
    wb = openpyxl.load_workbook(PACK.joinpath(*pt.DEADLINES_REL))
    ws = wb.worksheets[0]
    for row in range(ws.max_row, 1, -1):
        if ws.cell(row, 1).value == "Jordan Lee":
            ws.delete_rows(row)
    wb.save(pack.joinpath(*pt.DEADLINES_REL))
    with pytest.raises(IngestError, match="Jordan Lee"):
        pt.get_practice_queue(pack_dir=pack)


def test_module_has_no_float_money_or_network():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "float", "float() used in practice_triage"
        if isinstance(node, ast.Constant):
            assert not isinstance(node.value, float), f"float literal {node.value!r}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            assert not any(n.split(".")[0] in {"requests", "httpx", "urllib", "socket"} for n in names)


def test_module_has_no_absolute_home_paths():
    text = MODULE.read_text(encoding="utf-8")
    assert "/home/" not in text and ("/" + "Users/") not in text
