"""API contract tests: every /api route returns 200 and no JSON float anywhere.

Integrations are exercised in dry_run (env unset) and in live mode against a
fake in-process transport, so no network call is ever made.

Run from the repo root:
    python3 -m pytest tests/test_api_contracts.py -q
"""
from __future__ import annotations

import base64
import json
import sys
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.api.main import app  # noqa: E402
from backend.engine.workspace import reset_workspace  # noqa: E402

RECEIPT = "this-week/larkhall/whatsapp/WhatsApp Chat - Maya Fernandes/00000009-PHOTO-2026-12-02-07-42-10.jpg"
SPEC_SIM_BODY = {"monthly_kg": 1400, "price_per_kg": "16.50", "payment_terms_days": 60, "upfront_deposit_pct": 0, "credit_facility_gbp": 0}

# (method, url, json body, route path template). Every /api route must appear here.
CASES = [
    ("GET", "/api/health", None, "/api/health"),
    ("GET", "/api/close/summary?period=Q3", None, "/api/close/summary"),
    ("GET", "/api/close/summary?period=Q2", None, "/api/close/summary"),
    ("GET", "/api/close/summary?period=Q3&include_this_week=true", None, "/api/close/summary"),
    *[("GET", f"/api/close/vat-box/{n}", None, "/api/close/vat-box/{box_num}") for n in range(1, 10)],
    ("GET", "/api/close/vat-box/4?period=Q2", None, "/api/close/vat-box/{box_num}"),
    ("GET", "/api/exceptions", None, "/api/exceptions"),
    ("GET", "/api/exceptions?include_this_week=true", None, "/api/exceptions"),
    ("POST", "/api/exceptions/EXC-PS-STREAMBOXM/decide", {"decision": "flag"}, "/api/exceptions/{exc_id}/decide"),
    ("POST", "/api/exceptions/EXC-Q2/decide", {"decision": "chase", "note": "WhatsApp Maya"}, "/api/exceptions/{exc_id}/decide"),
    ("POST", "/api/exceptions/EXC-SEC-BE-4289/decide", {"decision": "approve", "note": "Verified with Brewline"}, "/api/exceptions/{exc_id}/decide"),
    ("POST", "/api/ingest/this-week", None, "/api/ingest/this-week"),
    ("GET", "/api/security/alerts", None, "/api/security/alerts"),
    ("GET", "/api/security/price-audit", None, "/api/security/price-audit"),
    ("GET", "/api/advise/profit-to-cash", None, "/api/advise/profit-to-cash"),
    ("POST", "/api/advise/steamline-sim", SPEC_SIM_BODY, "/api/advise/steamline-sim"),
    ("POST", "/api/advise/steamline-sim", {"payment_terms_days": 30}, "/api/advise/steamline-sim"),
    ("GET", "/api/audit-log", None, "/api/audit-log"),
    ("POST", "/api/voice/briefing", None, "/api/voice/briefing"),
    ("GET", "/api/practice/queue", None, "/api/practice/queue"),
    ("GET", f"/api/files/{quote(RECEIPT)}", None, "/api/files/{file_path:path}"),
    ("GET", "/api/exports/working-papers.xlsx", None, "/api/exports/working-papers.xlsx"),
    ("GET", "/api/audit/pqc-bundle.json", None, "/api/audit/pqc-bundle.json"),
    ("POST", "/api/audit/verify-pqc", None, "/api/audit/verify-pqc"),
    ("POST", "/api/audit/tamper-test", None, "/api/audit/tamper-test"),
    ("POST", "/api/audit/sign-off", {"note": "Q3 reviewed"}, "/api/audit/sign-off"),
    ("GET", "/api/close/filing-gate", None, "/api/close/filing-gate"),
    ("GET", "/api/voice/status", None, "/api/voice/status"),
]

# Authenticated / signed ASSURE Voice routes cannot return 200 anonymously; covered in tests/test_voice_assure.py.
VOICE_AUTH_ROUTES = {
    ("POST", "/api/voice/sessions"),
    ("POST", "/api/voice/query"),
    ("POST", "/api/voice/ask"),
    ("POST", "/api/voice/sessions/{session_id}/end"),
    ("GET", "/api/voice/sessions/{session_id}/transcript"),
    ("POST", "/api/voice/telephony/inbound"),
    ("POST", "/api/voice/telephony/status"),
}


def find_floats(obj, path="$"):
    """Yield (json_path, value) for every float in a parsed JSON document."""
    if isinstance(obj, float):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from find_floats(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from find_floats(v, f"{path}[{i}]")


def parse_strict(text: str):
    """Parse JSON, turning any JSON number with a fraction/exponent into a marker float."""
    return json.loads(text, parse_float=float)


@pytest.fixture(autouse=True)
def _offline_integrations(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.delenv("N8N_WEBHOOK_URL", raising=False)


@pytest.fixture(scope="module")
def client():
    reset_workspace()
    yield TestClient(app)
    reset_workspace()


def _call(client, method, url, body):
    return client.request(method, url, json=body) if body is not None else client.request(method, url)


# =========================================================================== coverage + 200 + zero floats
def test_every_api_route_is_covered():
    routes = {(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api") for m in r.methods}
    covered = {(m, p) for m, _, _, p in CASES} | VOICE_AUTH_ROUTES
    assert routes - covered == set(), f"untested routes: {sorted(routes - covered)}"


@pytest.mark.parametrize("method,url,body,route", CASES, ids=[f"{c[0]} {c[1][:70]}" for c in CASES])
def test_endpoint_200_and_no_floats(client, method, url, body, route):
    r = _call(client, method, url, body)
    assert r.status_code == 200, f"{method} {url} -> {r.status_code}: {r.text[:300]}"
    ctype = r.headers["content-type"]
    if ctype.startswith("application/json"):
        floats = list(find_floats(parse_strict(r.text)))
        assert floats == [], f"raw float values in {method} {url}: {floats[:5]}"
    elif url.endswith(".xlsx"):
        assert ctype.startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        assert r.content[:2] == b"PK"
    else:
        assert ctype == "image/jpeg" and len(r.content) > 1000


def test_float_detector_works():
    assert list(find_floats(parse_strict('{"a": {"amount_gbp": 1.5}, "b": ["1.50", 2]}'))) == [("$.a.amount_gbp", 1.5)]


# =========================================================================== money contracts
MONEY_SUFFIXES = ("_gbp",)


def _money_fields(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.endswith(MONEY_SUFFIXES) and not isinstance(v, (dict, list)):
                yield f"{path}.{k}", v
            yield from _money_fields(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _money_fields(v, f"{path}[{i}]")


@pytest.mark.parametrize("url", ["/api/close/summary", "/api/exceptions", "/api/advise/profit-to-cash", "/api/practice/queue"])
def test_money_fields_are_decimal_strings(client, url):
    fields = list(_money_fields(client.get(url).json()))
    assert fields, f"no *_gbp fields found in {url}"
    for path, v in fields:
        if v is None:
            continue
        assert isinstance(v, str), f"{path} is {type(v).__name__}"
        Decimal(v)  # parses as a decimal string


def test_steamline_money_strings(client):
    r = client.post("/api/advise/steamline-sim", json=SPEC_SIM_BODY).json()
    for w in r["weekly_series"]:
        for k in ("cash_in", "cash_out", "closing_balance"):
            assert isinstance(w[k], str)
            Decimal(w[k])


def test_float_money_input_rejected(client):
    assert client.post("/api/advise/steamline-sim", json={"price_per_kg": 16.5}).status_code == 422


# =========================================================================== audit: sign-off / PQC / tamper
class TestAuditSeal:
    def test_sign_off(self, client):
        before = len(client.get("/api/audit-log").json())
        r = client.post("/api/audit/sign-off", json={"note": "Q3 close reviewed"}).json()
        assert r["signed_off_by"].startswith("Fiona Keane")
        assert r["pqc_verified"] is True
        assert r["total_events"] == before + 1
        ev = r["audit_event"]
        assert ev["action"] == "partner_sign_off" and ev["actor_type"] == "human"
        log = client.get("/api/audit-log").json()
        assert log[-1]["event_id"] == ev["event_id"]
        assert not any(e["sign_off_status"] == "pending_partner_signoff" for e in log[:-1])

    def test_sign_off_custom_reviewer(self, client):
        r = client.post("/api/audit/sign-off", json={"reviewer": "Tom Harlow, AAT"}).json()
        assert r["signed_off_by"] == "Tom Harlow, AAT"

    def test_verify_pqc(self, client):
        r = client.post("/api/audit/verify-pqc").json()
        assert r["valid"] is True and r["offline_verified"] is True
        assert r["algorithm"] == "FIPS-204-ML-DSA-65"
        assert r["first_failure"] is None
        # every audit event plus the sealed Q3 VAT return entry
        assert r["verified_events"] == len(client.get("/api/audit-log").json()) + 1

    def test_tamper_test_detects_one_penny(self, client):
        r = client.post("/api/audit/tamper-test").json()
        assert r["original_amount"] == "0.00" and r["tampered_amount"] == "0.01"
        assert r["sha3_chain_broken"] is True
        assert r["signature_invalid"] is True and r["signature_error"] == "InvalidSignature"
        assert r["original_event_sha3_256"] != r["tampered_event_sha3_256"]

    def test_tamper_test_index_out_of_range(self, client):
        assert client.post("/api/audit/tamper-test?event_index=999999").status_code == 422

    def test_tamper_test_does_not_mutate_live_log(self, client):
        client.post("/api/audit/tamper-test?event_index=1")
        assert client.post("/api/audit/verify-pqc").json()["valid"] is True

    def test_pqc_bundle_offline(self, client):
        b = client.get("/api/audit/pqc-bundle.json").json()
        assert isinstance(b, dict) and b

    def test_pqc_seed_file_and_pubkey_fp(self, client, tmp_path, monkeypatch):
        seed_file = tmp_path / "pqc_seed.bin"
        monkeypatch.setenv("CLOSEOS_PQC_SEED_PATH", str(seed_file))
        r = client.post("/api/audit/verify-pqc").json()
        assert r["valid"] is True
        assert seed_file.exists() and len(seed_file.read_bytes()) == 32
        assert (seed_file.stat().st_mode & 0o777) == 0o600
        monkeypatch.setenv("CLOSEOS_PQC_PUBKEY_FP", "0" * 64)
        r_bad = client.post("/api/audit/verify-pqc").json()
        assert r_bad["valid"] is False


# =========================================================================== ElevenLabs voice briefing
class FakeTransport:
    def __init__(self, status=200, body=b"ID3fake-mp3", headers=None, exc=None):
        self.status, self.body, self.headers, self.exc = status, body, headers or {"Content-Type": "audio/mpeg"}, exc
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append(req)
        if self.exc:
            raise self.exc
        return self.status, self.headers, self.body


class TestVoiceBriefing:
    def test_dry_run_without_key(self, client):
        r = client.post("/api/voice/briefing").json()
        assert r["mode"] == "dry_run" and r["status"] == "dry_run"
        assert r["audio_base64"] is None and "Larkhall" in r["script"]
        log = client.get("/api/audit-log").json()
        assert log[-1]["action"] == "voice_briefing" and log[-1]["rule_or_confidence"] == "tts:dry_run:dry_run"

    def test_live_with_key(self, client, monkeypatch):
        import backend.integrations.elevenlabs_client as el

        fake = FakeTransport()
        monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
        monkeypatch.setattr(el, "urllib_transport", fake)
        r = client.post("/api/voice/briefing").json()
        assert r["mode"] == "elevenlabs" and r["status"] == "ok"
        assert base64.b64decode(r["audio_base64"]) == b"ID3fake-mp3"
        assert len(fake.requests) == 1
        assert fake.requests[0].full_url.startswith("https://api.elevenlabs.io/v1/text-to-speech/")
        assert "test-key-not-real" not in json.dumps(r)

    def test_live_failure_degrades_to_dry_run(self, client, monkeypatch):
        import backend.integrations.elevenlabs_client as el

        monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
        monkeypatch.setattr(el, "urllib_transport", FakeTransport(exc=TimeoutError("slow")))
        r = client.post("/api/voice/briefing")
        assert r.status_code == 200
        j = r.json()
        assert j["mode"] == "dry_run" and j["status"] == "error" and j["audio_base64"] is None
        assert j["script"]

    def test_invalid_key_config_degrades(self, client, monkeypatch):
        monkeypatch.setenv("ELEVENLABS_API_KEY", "bad key with spaces")
        r = client.post("/api/voice/briefing")
        assert r.status_code == 200 and r.json()["mode"] == "dry_run"


# =========================================================================== n8n chase escalation
class TestN8nChase:
    def test_chase_dry_run_audited(self, client):
        r = client.post("/api/exceptions/EXC-Q3-3/decide", json={"decision": "chase", "note": "receipt please"}).json()
        esc = r["escalation"]
        assert esc["mode"] == "dry_run" and esc["status"] == "dry_run"
        assert esc["audit_event"]["action"] == "n8n_chase_dry_run"
        assert esc["audit_event"]["target_id"] == "EXC-Q3-3"
        assert esc["idempotency_key"] == f"chase:EXC-Q3-3:{r['audit_event']['event_id']}"
        assert client.get("/api/audit-log").json()[-1]["event_id"] == esc["audit_event"]["event_id"]

    def test_chase_live_webhook(self, client, monkeypatch):
        import backend.integrations.n8n_client as n8

        fake = FakeTransport(body=b'{"ok": true}', headers={"Content-Type": "application/json"})
        monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.test/webhook/secret-token")
        monkeypatch.setattr(n8, "urllib_transport", fake)
        r = client.post("/api/exceptions/EXC-Q3-4/decide", json={"decision": "chase"}).json()
        esc = r["escalation"]
        assert esc["mode"] == "live" and esc["status"] == "delivered" and esc["http_status"] == 200
        assert esc["audit_event"]["action"] == "n8n_chase_delivered"
        sent = json.loads(fake.requests[0].data)
        assert sent["event_type"] == "closeos.client_chase"
        assert sent["details"]["exception_id"] == "EXC-Q3-4"
        assert sent["details"]["amount_gbp"] == "144.00"
        assert fake.requests[0].headers["Idempotency-key"] == esc["idempotency_key"]
        assert not list(find_floats(sent))

    def test_chase_webhook_error_is_audited_not_500(self, client, monkeypatch):
        import backend.integrations.n8n_client as n8

        monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.test/webhook/x")
        monkeypatch.setattr(n8, "urllib_transport", FakeTransport(status=502, body=b"bad gateway"))
        r = client.post("/api/exceptions/EXC-Q3-5/decide", json={"decision": "chase"})
        assert r.status_code == 200
        assert r.json()["escalation"]["audit_event"]["action"] == "n8n_chase_failed"

    def test_non_chase_decisions_do_not_escalate(self, client, monkeypatch):
        import backend.integrations.n8n_client as n8

        fake = FakeTransport()
        monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.test/webhook/x")
        monkeypatch.setattr(n8, "urllib_transport", fake)
        r = client.post("/api/exceptions/EXC-MR-01/decide", json={"decision": "flag"}).json()
        assert "escalation" not in r and fake.requests == []

    def test_bad_webhook_config_degrades(self, client, monkeypatch):
        monkeypatch.setenv("N8N_WEBHOOK_URL", "http://not-local.example/hook")
        r = client.post("/api/exceptions/EXC-MR-02/decide", json={"decision": "chase"})
        assert r.status_code == 200 and r.json()["escalation"]["mode"] == "dry_run"


# =========================================================================== practice queue
class TestPracticeQueue:
    def test_practice_queue_five_clients(self, client):
        r = client.get("/api/practice/queue").json()
        assert r["source"] == "practice_triage"
        assert r["as_of"] == "2026-12-07"
        queue = r["queue"]
        assert len(queue) == 5
        assert sorted(c["client_slug"] for c in queue) == sorted(["larkhall", "hughes", "carter", "marram-moth", "jordan-lee"])
        assert [c["rank"] for c in queue] == [1, 2, 3, 4, 5]
        for row in queue:
            if row.get("filing_type"):
                assert row["obligation"] == row["filing_type"]
        by = {c["client_slug"]: c for c in queue}
        assert by["jordan-lee"]["risk_level"] == "CRITICAL" and len(by["jordan-lee"]["flags"]) >= 1
        assert by["hughes"]["risk_level"] == "HIGH"

    def test_practice_queue_as_of_forwarded(self, client):
        r_default = client.get("/api/practice/queue").json()
        r_earlier = client.get("/api/practice/queue?as_of=2026-12-01").json()
        assert r_earlier["as_of"] == "2026-12-01"
        by_def = {c["client_slug"]: c for c in r_default["queue"]}
        by_ear = {c["client_slug"]: c for c in r_earlier["queue"]}
        assert by_ear["larkhall"]["days_to_deadline"] - by_def["larkhall"]["days_to_deadline"] == 6


def test_price_audit_lines_only_price_variance(client):
    r = client.get("/api/security/price-audit").json()
    assert len(r["lines"]) == 1
    assert r["lines"][0]["code"] == "price_variance"
    assert r["lines"][0]["invoice_id"] == "PM-2026-1018"
    assert Decimal(r["lines"][0]["variance_gbp"]) > 0
    assert {f["code"] for f in r["findings"]} == {"price_variance", "vat_rate_mismatch", "einvoice_mismatch"}
    assert r["total_overcharge_vat_gbp"] == "752.00"
    assert r["total_overcharge_gross_gbp"] == "912.00"


# =========================================================================== error contracts
@pytest.mark.parametrize("method,url,body,status", [
    ("GET", "/api/close/vat-box/0", None, 404),
    ("GET", "/api/close/vat-box/10", None, 404),
    ("GET", "/api/close/summary?period=Q9", None, 422),
    ("POST", "/api/exceptions/NOPE/decide", {"decision": "flag"}, 404),
    ("POST", "/api/exceptions/EXC-Q2/decide", {"decision": "delete"}, 422),
    ("GET", "/api/files/..%2F..%2FSPEC.md", None, 404),
    ("GET", "/api/files/does-not-exist.pdf", None, 404),
    ("GET", f"/api/receipts/{quote(RECEIPT)}", None, 404),
])
def test_error_contracts(client, method, url, body, status):
    assert _call(client, method, url, body).status_code == status
