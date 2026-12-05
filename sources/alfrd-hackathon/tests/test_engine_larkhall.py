"""Larkhall CloseOS engine + API tests (deterministic, Decimal-only).

Run from the repo root:
    python3 -m pytest tests/test_engine_larkhall.py -q
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.engine import loaders as L  # noqa: E402
from backend.engine import money  # noqa: E402
from backend.engine import reconcile as R  # noqa: E402
from backend.engine import trust_shield as T  # noqa: E402
from backend.engine.advise_engine import profit_to_cash, simulate_steamline  # noqa: E402
from backend.engine.audit import AuditLog  # noqa: E402
from backend.engine.close_engine import build_exceptions, compute_close, parse_tom_queries, q2_calibration  # noqa: E402
from backend.engine.paths import PACK, Q3_DIR  # noqa: E402
from backend.engine.resolver import resolve_this_week, this_week_signals  # noqa: E402

D = Decimal
QUAR = frozenset({"BE-4289"})


# =========================================================================== money
class TestMoney:
    def test_float_rejected(self):
        with pytest.raises(TypeError):
            money.D(1.1)

    def test_round_half_up(self):
        assert money.q(D("2.345")) == D("2.35")
        assert money.q(D("-2.345")) == D("-2.35")

    def test_parse_currency_strings(self):
        assert money.D("£1,234.56") == D("1234.56")

    def test_vat_fraction_one_sixth(self):
        assert money.vat_fraction(D("68.40")) == D("11.40")

    def test_whole_pounds_round_down(self):
        assert money.whole_pounds(D("63187.68")) == D("63187")


# =========================================================================== Q2 calibration
class TestQ2Calibration:
    def test_exact_match_hmrc_26a2(self):
        cal = q2_calibration()
        assert cal["exact_match"] is True, cal["differences"]
        assert cal["computed_net_vat"] == "1532.17"
        assert cal["expected_net_vat"] == "1532.17"

    def test_q2_boxes(self):
        j = compute_close("Q2").vat_return_json()
        assert j["vatDueSales"] == "3436.27"
        assert j["vatReclaimedCurrPeriod"] == "1904.10"
        assert j["netVatDue"] == "1532.17"
        assert j["totalValueSalesExVAT"] == "104679"
        assert j["totalValuePurchasesExVAT"] == "63187"

    def test_q2_bank_fully_matched(self):
        res = compute_close("Q2")
        ms = R.match_bank(res.period.dir, {m["card_line_id"]: m["status"] for m in res.card_matches})
        assert all(m.matched for m in ms), [m.line.id for m in ms if not m.matched]

    def test_q2_no_injection_false_positives(self):
        assert T.scan_prompt_injection(compute_close("Q2").period.dir) == []


# =========================================================================== Q3 close
class TestQ3Close:
    @pytest.fixture(scope="class")
    def res(self):
        return compute_close("Q3", False, QUAR)

    def test_box_arithmetic(self, res):
        b = res.boxes
        assert b[3] == b[1] + b[2]
        assert b[5] == b[3] - b[4]
        assert b[1] == D("2548.58")
        assert b[6] == D("111248")

    def test_all_values_are_decimal(self, res):
        for l in res.lines:
            assert isinstance(l.net, Decimal) and isinstance(l.vat, Decimal)

    def test_every_line_has_provenance(self, res):
        for l in res.lines:
            assert l.source_file and l.uk_rule
            assert (PACK / l.source_file).exists(), l.source_file

    def test_injected_bill_quarantined(self, res):
        assert not any("BE-4289" in l.id or "BE-4289" in l.snippet for l in res.lines)
        released = compute_close("Q3", False, frozenset())
        assert released.boxes[4] - res.boxes[4] == D("53.00")

    def test_personal_spend_excluded(self, res):
        personal = [m for m in res.card_matches if m["status"] == "personal"]
        assert len(personal) == 6
        ids = {l.id for l in res.lines}
        assert not any(m["card_line_id"] in ids for m in personal)

    def test_missing_receipt_no_vat(self, res):
        for l in res.lines:
            if l.uk_rule.startswith("Missing VAT receipt"):
                assert l.vat == 0

    def test_capex_grinder(self, res):
        capex = [l for l in res.lines if l.uk_rule.startswith("CapEx")]
        assert sum(l.net for l in capex) == D("4000.00")
        assert sum(l.vat for l in capex) == D("800.00")

    def test_einvoice_xml_preferred(self):
        issues = R  # noqa
        from backend.engine.close_engine import bill_einvoice_mismatches

        mm = bill_einvoice_mismatches("Q3")
        assert any(i["xml"].number == "BCI-5512" and i["xml"].vat == 0 and i["pdf"].vat == D("720.00") for i in mm)

    def test_vat_return_json_strings(self, res):
        for v in res.vat_return_json().values():
            assert isinstance(v, str)

    def test_opening_positions_match_w7_tb(self):
        from datetime import date

        assert R.trade_debtors(date(2026, 8, 31))[0] == D("24808.64")
        assert R.trade_creditors(date(2026, 8, 31))[0] == D("23607.64")


# =========================================================================== exceptions
class TestExceptions:
    @pytest.fixture(scope="class")
    def exc(self):
        return {e.id: e for e in build_exceptions(False)}

    def test_tom_query_list_parsed(self):
        items = parse_tom_queries()["items"]
        assert [i["no"] for i in items] == ["Q1", "Q2", "Q3-1", "Q3-2", "Q3-3", "Q3-4", "Q3-5"]
        assert items[0]["amount"] == D("300.00")
        assert items[1]["amount"] == D("84.00")

    def test_tom_items_open_before_this_week(self, exc):
        for i in ("EXC-Q1", "EXC-Q2", "EXC-Q3-1", "EXC-Q3-2", "EXC-Q3-3", "EXC-Q3-4", "EXC-Q3-5"):
            assert exc[i].status == "open", i

    def test_q1_links_atm_bank_row(self, exc):
        ev = exc["EXC-Q1"].evidence[0]
        assert ev["source_file"].endswith("2026-11.csv") and "ATM" in ev["snippet"]

    def test_engine_finds_more_than_tom(self, exc):
        assert sum(1 for e in exc.values() if e.code == "MISSING_RECEIPT") == 7
        assert any(e.code == "INVOICE_GAP" for e in exc.values())
        assert "EXC-SHORT-LCR-1239" in exc and exc["EXC-SHORT-LCR-1239"].amount_gbp == D("18.00")

    def test_security_exceptions(self, exc):
        assert exc["EXC-SEC-BE-4289"].status == "open"
        assert exc["EXC-SEC-BCI-5549"].status == "flagged"
        assert exc["EXC-PRICE-PM-2026-1018"].amount_gbp == D("192.00")
        # BCI-5512's £720 is raised once (as the e-invoice mismatch), not once per price-audit finding.
        assert [e.id for e in exc.values() if e.target_ref == "BCI-5512"] == ["EXC-EINV-BCI-5512"]
        assert exc["EXC-EINV-BCI-5512"].amount_gbp == D("720.00")

    def test_required_fields(self, exc):
        for e in exc.values():
            d = e.to_dict()
            for k in ("id", "code", "title", "amount_gbp", "status", "evidence", "suggested_action"):
                assert k in d
            assert d["status"] in ("open", "auto_resolved", "approved", "flagged")
            assert isinstance(d["amount_gbp"], str)


# =========================================================================== this-week resolver
class TestResolver:
    @pytest.fixture(scope="class")
    def r(self):
        return resolve_this_week()

    def test_transcript_signal(self):
        sig = this_week_signals()
        assert "cash_float" in sig
        assert "float" in sig["cash_float"]["evidence"]["snippet"]

    def test_clears_exactly_three(self, r):
        assert sorted(c["id"] for c in r["cleared"]) == ["EXC-Q1", "EXC-Q3-1", "EXC-Q3-2"]

    def test_q1_is_cash_float_no_vat(self, r):
        q1 = next(c for c in r["cleared"] if c["id"] == "EXC-Q1")
        assert "Cash Float" in q1["resolution"] and q1["vat_delta_gbp"] == "0.00"

    def test_receipt_vat(self, r):
        by = {c["id"]: c for c in r["cleared"]}
        assert by["EXC-Q3-1"]["vat_delta_gbp"] == "11.40"
        assert by["EXC-Q3-2"]["vat_delta_gbp"] == "21.00"
        assert by["EXC-Q3-1"]["evidence"]["receipt_image"].endswith(".jpg")

    def test_vat_diff(self, r):
        assert r["vat_diff"]["box4_delta_gbp"] == "32.40"
        assert r["vat_diff"]["box5_delta_gbp"] == "-32.40"
        assert D(r["vat_diff"]["after"]["4"]) - D(r["vat_diff"]["before"]["4"]) == D("32.40")

    def test_q2_still_open(self, r):
        assert "EXC-Q2" in r["still_open"]
        for i in ("EXC-Q3-3", "EXC-Q3-4", "EXC-Q3-5"):
            assert i in r["still_open"]

    def test_single_consolidated_chase(self, r):
        c = r["chase"]
        assert c["channel"] == "whatsapp"
        t = c["text"]
        assert "£84.00" in t and "Petrol Station Brixton" in t and "D Okonjo" in t
        assert "Vauxhall Packaging Co £68.40" not in t
        assert all(ord(ch) < 0x2600 for ch in t), "no emoji"
        assert D(c["vat_at_stake_gbp"]) > 0


# =========================================================================== Trust Shield
class TestTrustShield:
    @pytest.fixture(scope="class")
    def alerts(self):
        return {a.id: a for a in T.all_alerts()}

    def test_injection(self, alerts):
        a = alerts["THREAT-INJ-001"]
        assert a.target_ref == "BE-4289" and a.status == "quarantined" and a.severity == "CRITICAL"
        assert T.quarantined_refs() == frozenset({"BE-4289"})

    def test_bec(self, alerts):
        a = alerts["THREAT-BEC-001"]
        assert a.target_ref == "BCI-5549" and a.status == "blocked"
        assert a.comparison["claimed"]["sort_code"] == "12-39-99"
        assert a.comparison["verified"]["sort_code"] == "12-35-10"
        assert a.comparison["verified"]["sender_domain"] == "bluebellcoffee.test"
        assert a.comparison["claimed"]["sender_domain"] != "bluebellcoffee.test"

    def test_price_variance(self, alerts):
        a = alerts["THREAT-PRC-001"]
        assert a.target_ref == "PM-2026-1018" and a.amount_gbp == D("192.00")
        b1 = alerts["THREAT-PRC-002"]
        b2 = alerts["THREAT-PRC-003"]
        assert b1.target_ref == "BCI-5512" and b1.amount_gbp == D("720.00")
        assert b2.target_ref == "BCI-5512" and b2.amount_gbp == D("720.00")


# =========================================================================== reconciliation
class TestReconcile:
    def test_q3_unmatched_are_real_exceptions(self):
        res = compute_close("Q3", False, QUAR)
        ms = R.match_bank(Q3_DIR, {m["card_line_id"]: m["status"] for m in res.card_matches})
        assert len(ms) == 214
        un = sorted(str(m.line.amount) for m in ms if not m.matched)
        assert un == sorted(["-84.00", "-400.00", "-64.80", "-300.00", str([m for m in ms if m.rule == "short_payment"][0].line.amount)])

    def test_closing_positions(self):
        from datetime import date

        assert R.trade_debtors(date(2026, 11, 30))[0] == D("31936.46")
        assert R.trade_creditors(date(2026, 11, 30))[0] == D("15138.56")


# =========================================================================== Pocket FD
class TestAdvise:
    def test_bridge_reconciles_exactly(self):
        b = profit_to_cash()
        assert b["closing_bank_gbp"] == "20779.62"
        assert b["bank_net_change_gbp"] == "-9299.09"
        tot = D(b["operating_profit_gbp"]) + sum(D(i["amount_gbp"]) for i in b["bridge_items"])
        assert tot == D(b["bank_net_change_gbp"])
        keys = {i["key"]: D(i["amount_gbp"]) for i in b["bridge_items"]}
        assert keys["grinder_capex"] == D("-4800.00")
        assert keys["q2_vat_paid"] == D("-1532.17")
        assert keys["receivables_growth"] == D("-7127.82")
        assert keys["fx_impact"] == D("-772.53")
        assert abs(keys["clearing_timing"]) < D("1000")

    def test_steamline_default_is_cliff(self):
        r = simulate_steamline()
        assert r["verdict"] == "DO_NOT_TAKE"
        assert r["cash_cliff_week"] is not None
        assert len(r["weekly_series"]) == 12
        assert r["opening_cash_gbp"] == "20779.62"

    def test_steamline_30_days_removes_cliff(self):
        r = simulate_steamline(payment_terms_days=30)
        assert r["cash_cliff_week"] is None
        assert r["verdict"] in ("COUNTER_OFFER", "SAFE")

    def test_steamline_monotonic_in_terms(self):
        mins = [D(simulate_steamline(payment_terms_days=t, _explain=False)["min_cash_gbp"]) for t in (14, 30, 45, 60)]
        assert mins == sorted(mins, reverse=True)

    def test_series_balances_chain(self):
        r = simulate_steamline()
        bal = D(r["opening_cash_gbp"])
        for w in r["weekly_series"]:
            bal = bal + D(w["cash_in"]) - D(w["cash_out"])
            assert bal == D(w["closing_balance"])


# =========================================================================== audit log
class TestAudit:
    def test_append_only_chain(self):
        log = AuditLog()
        e1 = log.emit("a", "match", "x", "rule", D("1.005"))
        log.emit("a", "match", "y")
        assert e1.delta_gbp == "1.01"
        assert log.verify_chain()
        with pytest.raises(Exception):
            e1.note = "tamper"  # frozen dataclass
        assert isinstance(log.events(), tuple)


# =========================================================================== API
class TestAPI:
    @pytest.fixture(scope="class")
    def client(self):
        from fastapi.testclient import TestClient

        from backend.api.main import app
        from backend.engine.workspace import reset_workspace

        reset_workspace()
        return TestClient(app)

    def test_health(self, client):
        r = client.get("/api/health").json()
        assert r == {"status": "ok", "client": "larkhall", "this_week_ingested": False}

    def test_summary(self, client):
        r = client.get("/api/close/summary?period=Q3").json()
        assert r["q2_calibration"]["exact_match"] is True
        assert r["q2_calibration"]["computed_net_vat"] == "1532.17"
        assert [b["box"] for b in r["vat_return"]["boxes"]] == list(range(1, 10))
        assert r["kpis"]["bank_closing_gbp"] == "20779.62"
        assert all(isinstance(b["amount_gbp"], str) for b in r["vat_return"]["boxes"])
        assert D(r["kpis"]["auto_matched_pct"]) > D("97")

    def test_q2_summary(self, client):
        r = client.get("/api/close/summary?period=Q2").json()
        assert r["vat_return"]["boxes"][4]["amount_gbp"] == "1532.17"

    def test_vat_box_lineage(self, client):
        rows = client.get("/api/close/vat-box/1").json()
        assert rows and all({"source_file", "source_row", "uk_rule", "net_gbp", "vat_gbp"} <= set(x) for x in rows)
        assert sum(D(x["vat_gbp"]) for x in rows) == D("2548.58")
        assert client.get("/api/close/vat-box/10").status_code == 404

    def test_security_alerts(self, client):
        ids = {a["id"] for a in client.get("/api/security/alerts").json()}
        assert {"THREAT-INJ-001", "THREAT-BEC-001"} <= ids

    def test_receipt_image_served(self, client):
        p = "this-week/larkhall/whatsapp/WhatsApp Chat - Maya Fernandes/00000009-PHOTO-2026-12-02-07-42-10.jpg"
        r = client.get(f"/api/files/{p}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        assert client.get("/api/files/../../.env").status_code == 404
        assert client.get("/api/files/%2e%2e/%2e%2e/SPEC.md").status_code == 404

    def test_ingest_then_decide_flow(self, client):
        before = client.get("/api/close/summary").json()["vat_return"]["boxes"][3]["amount_gbp"]
        r = client.post("/api/ingest/this-week").json()
        ba = r["before_vs_after"]
        assert ba["vat_delta_gbp"] == "32.40"
        assert {c["id"] for c in ba["cleared_exceptions"]} == {"EXC-Q1", "EXC-Q3-1", "EXC-Q3-2"}
        assert "float" in ba["voice_note_transcript"]["text"]
        assert ba["draft_whatsapp_chase"]["text"]
        assert r["audit_event"]["action"] == "this_week_resolved"
        after = client.get("/api/close/summary").json()["vat_return"]["boxes"][3]["amount_gbp"]
        assert D(after) - D(before) == D("32.40")
        assert client.get("/api/health").json()["this_week_ingested"] is True

        exc = {e["id"]: e for e in client.get("/api/exceptions").json()}
        assert exc["EXC-Q1"]["status"] == "auto_resolved"

        d = client.post("/api/exceptions/EXC-SEC-BE-4289/decide", json={"decision": "approve", "note": "Verified with Brewline by phone"}).json()
        assert d["exception"]["status"] == "approved"
        assert d["audit_event"]["delta_gbp"] == "53.00"
        assert d["updated_summary"]["vat_return"]["boxes"][3]["amount_gbp"] == str(D(after) + D("53.00"))

        f = client.post("/api/exceptions/EXC-PS-STREAMBOXM/decide", json={"decision": "flag"}).json()
        assert f["exception"]["status"] == "flagged"
        assert client.post("/api/exceptions/NOPE/decide", json={"decision": "flag"}).status_code == 404
        assert client.post("/api/exceptions/EXC-Q2/decide", json={"decision": "delete"}).status_code == 422

    def test_advise_endpoints(self, client):
        b = client.get("/api/advise/profit-to-cash").json()
        assert {"operating_profit_gbp", "bank_net_change_gbp", "closing_bank_gbp", "bridge_items"} <= set(b)
        s60 = client.post("/api/advise/steamline-sim", json={"monthly_kg": 1400, "price_per_kg": "16.50", "payment_terms_days": 60,
                                                             "upfront_deposit_pct": 0, "credit_facility_gbp": 0}).json()
        assert s60["verdict"] == "DO_NOT_TAKE"
        assert {"min_cash_gbp", "cash_cliff_week", "verdict", "weekly_series", "recommendation"} <= set(s60)
        s30 = client.post("/api/advise/steamline-sim", json={"payment_terms_days": 30}).json()
        assert s30["cash_cliff_week"] is None
        assert client.post("/api/advise/steamline-sim", json={"price_per_kg": "abc"}).status_code == 422

    def test_audit_log(self, client):
        log = client.get("/api/audit-log").json()
        actions = {e["action"] for e in log}
        assert {"ingest", "match", "security_alert", "exception_raised", "q2_calibration", "decision_approve"} <= actions
        for e in log:
            assert {"event_id", "timestamp", "actor", "action", "target_id", "rule_or_confidence", "delta_gbp", "note"} <= set(e)
        from backend.engine.workspace import get_workspace

        assert get_workspace().audit.verify_chain()

    def test_voice_briefing_dry_run(self, client, monkeypatch):
        monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
        r = client.post("/api/voice/briefing").json()
        assert r["mode"] == "dry_run" and "Larkhall" in r["script"]

    def test_money_never_float_in_json(self, client):
        def walk(o, path=""):
            if isinstance(o, float):
                raise AssertionError(f"float at {path}")
            if isinstance(o, dict):
                for k, v in o.items():
                    walk(v, f"{path}.{k}")
            if isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, f"{path}[{i}]")

        for url in ("/api/close/summary", "/api/exceptions", "/api/advise/profit-to-cash", "/api/security/alerts"):
            walk(client.get(url).json(), url)
        walk(client.post("/api/advise/steamline-sim").json(), "sim")
        json.dumps(client.get("/api/audit-log").json())

    def test_audit_accountability_and_pqc_sign_off(self, client):
        events = client.get("/api/audit-log").json()
        assert len(events) > 0
        for ev in events:
            assert ev["actor_type"] in {"deterministic_rule", "ai_triage", "human"}
            assert ev["actor_label"] and ev["actor_label"].lower() != "auto"
            assert "Fiona Keane" in ev["accountable_owner"] or "Tom Harlow" in ev["accountable_owner"]
            assert ev["sign_off_status"] in {"signed_off", "pending_partner_signoff"}

        res = client.post("/api/audit/sign-off", json={"note": "Q3 partner sign-off"}).json()
        assert res["pqc_verified"] is True
        assert "Fiona Keane" in res["signed_off_by"]
        assert res["audit_event"]["actor_type"] == "human"
        assert res["audit_event"]["sign_off_status"] == "signed_off"

        after = client.get("/api/audit-log").json()
        assert all(ev["sign_off_status"] == "signed_off" for ev in after)
        assert client.post("/api/audit/verify-pqc").json()["valid"] is True
        assert client.post("/api/audit/tamper-test").json()["tamper_detected"] is True
