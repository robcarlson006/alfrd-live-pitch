"""Deterministic tests for Larkhall ingestion parsers and offline-safe integrations."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import socket
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ingest import (  # noqa: E402
    IngestError, new_events_since, parse_eml, parse_invoice_pdf, parse_money, parse_peppol_xml, parse_transcript,
    parse_whatsapp_chat,
)
from backend.ingest.eml import bank_change_signal  # noqa: E402
from backend.integrations import ConfigError, ElevenLabsClient, N8nClient, build_morning_briefing_script  # noqa: E402

PACK = ROOT / "data" / "keane-keith-pack"
CLIENT = PACK / "clients" / "larkhall"
WORKED = PACK / "worked-examples" / "larkhall"
WEEK = PACK / "this-week" / "larkhall"
CHAT = "whatsapp/WhatsApp Chat - Maya Fernandes/_chat.txt"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
FIXED_CLOCK = lambda: datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)  # noqa: E731

needs_pack = pytest.mark.skipif(not CLIENT.is_dir(), reason="Keane & Keith data pack not present")


@pytest.fixture(scope="module")
def bundles():
    return {scope: _scope_records(d) for scope, d in (("clients", CLIENT), ("worked-examples", WORKED), ("this-week", WEEK))}


def _scope_records(d: Path) -> dict[str, list]:
    """Every remaining parser over one scope folder (the VAT engine reads bank/Stripe/till via backend.engine.loaders)."""
    g = lambda pattern: sorted(d.glob(pattern))  # noqa: E731
    return {
        "e_invoices": [parse_peppol_xml(p) for p in g("bills/e-invoices/*.xml")],
        "pdf_invoices": [parse_invoice_pdf(p) for p in g("bills/*.pdf") + g("sales-invoices/*.pdf")
                         + g("exports/Commercial_Invoice*.pdf")],
        "emails": [parse_eml(p) for p in g("email/*.eml")],
        "whatsapp": [e for p in g("whatsapp/*/_chat.txt") for e in parse_whatsapp_chat(p)],
        "transcripts": [parse_transcript(p) for p in g("transcripts/*.txt")],
    }


def _assert_no_float(value, path="record"):
    assert not isinstance(value, float), f"float found at {path}"
    if isinstance(value, dict):
        for k, v in value.items():
            _assert_no_float(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _assert_no_float(v, f"{path}[{i}]")


# --------------------------------------------------------------------------- money primitives

@pytest.mark.parametrize("raw,expected", [
    ("£1,234.50", Decimal("1234.50")), ("-£1.00", Decimal("-1.00")), ("£-1.00", Decimal("-1.00")),
    ("(£20.00)", Decimal("-20.00")), ("$8,200.00", Decimal("8200.00")), ("0.1", Decimal("0.10")),
    ("", None), ("--", None),
])
def test_parse_money_is_exact_decimal(raw, expected):
    assert parse_money(raw) == expected
    if expected is not None:
        assert isinstance(parse_money(raw), Decimal)


@pytest.mark.parametrize("raw", ["12.3.4", "abc", "£1.234", "1e5", "NaN", "inf"])
def test_parse_money_rejects_malformed(raw):
    with pytest.raises(IngestError):
        parse_money(raw)


def test_no_float_in_ingest_or_integration_source():
    for pkg in ("backend/ingest", "backend/integrations"):
        for py in (ROOT / pkg).glob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id != "float", f"float() call in {py.name}:{node.lineno}"
                if isinstance(node, ast.Constant) and isinstance(node.value, float):
                    assert py.name in {"config.py", "n8n_client.py", "elevenlabs_client.py"}, \
                        f"float literal in {py.name}:{node.lineno}"


# --------------------------------------------------------------------------- full-pack provenance

@needs_pack
def test_every_record_has_provenance_and_no_floats(bundles):
    assert set(bundles) == {"clients", "worked-examples", "this-week"}
    total = 0
    for scope, bundle in bundles.items():
        for rec in (r for records in bundle.values() for r in records):
            d = rec.to_dict()
            assert (ROOT / d["source_file"]).is_file(), d["source_file"]
            assert not Path(d["source_file"]).is_absolute()
            assert isinstance(d["source_row"], int) and d["source_row"] >= 1
            assert HEX64.match(d["raw_hash"])
            _assert_no_float(d)
            json.dumps(d)
            total += 1
    assert total >= 400  # emails, chats, invoices and transcripts across the three scopes


@needs_pack
def test_ingestion_is_deterministic(bundles):
    bundles_again = {"clients": _scope_records(CLIENT)}
    for kind, records in bundles["clients"].items():
        assert [r.to_dict() for r in records] == [r.to_dict() for r in bundles_again["clients"][kind]], kind


# --------------------------------------------------------------------------- helpers


def _write(tmp_path, name, text, encoding="utf-8"):
    p = tmp_path / name
    p.write_bytes(text.encode(encoding))
    return p


# --------------------------------------------------------------------------- Peppol UBL

@needs_pack
def test_peppol_extracts_supplier_bank_details():
    inv = parse_peppol_xml(CLIENT / "bills" / "e-invoices" / "BCI-5549.xml")
    assert (inv.invoice_id, inv.counterparty, inv.currency) == ("BCI-5549", "Bluebell Coffee Imports Ltd", "GBP")
    assert (inv.bank_sort_code, inv.bank_account) == ("12-35-10", "81002345")
    assert (inv.subtotal, inv.vat_amount, inv.total) == (Decimal("4324.00"), Decimal("0.00"), Decimal("4324.00"))
    assert inv.lines[0].quantity == Decimal("460") and inv.lines[0].vat_category == "Z"
    assert inv.template_version == "peppol_ubl" and not inv.warnings


UBL_CREDIT_NOTE = """<?xml version="1.0" encoding="UTF-8"?>
<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0</cbc:CustomizationID>
 <cbc:ID>CN-1</cbc:ID><cbc:IssueDate>2026-11-20</cbc:IssueDate><cbc:DocumentCurrencyCode>USD</cbc:DocumentCurrencyCode>
 <cac:AccountingSupplierParty><cac:Party><cac:PartyName><cbc:Name>Test Supplier</cbc:Name></cac:PartyName></cac:Party></cac:AccountingSupplierParty>
 <cac:PaymentMeans><cac:PayeeFinancialAccount><cbc:ID>11223344</cbc:ID>
  <cac:FinancialInstitutionBranch><cbc:ID>123456</cbc:ID></cac:FinancialInstitutionBranch></cac:PayeeFinancialAccount></cac:PaymentMeans>
 <cac:TaxTotal><cbc:TaxAmount currencyID="USD">20.00</cbc:TaxAmount></cac:TaxTotal>
 <cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="USD">100.00</cbc:LineExtensionAmount>
  <cbc:TaxExclusiveAmount currencyID="USD">100.00</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="USD">120.00</cbc:TaxInclusiveAmount>
  <cbc:PayableAmount currencyID="USD">120.00</cbc:PayableAmount></cac:LegalMonetaryTotal>
 <cac:CreditNoteLine><cbc:ID>1</cbc:ID><cbc:CreditedQuantity unitCode="EA">2</cbc:CreditedQuantity>
  <cbc:LineExtensionAmount currencyID="USD">90.00</cbc:LineExtensionAmount><cac:Item><cbc:Name>Returned</cbc:Name></cac:Item>
  <cac:Price><cbc:PriceAmount currencyID="USD">45.00</cbc:PriceAmount></cac:Price></cac:CreditNoteLine>
</CreditNote>"""


def test_peppol_credit_note_multi_currency_and_line_mismatch(tmp_path):
    cn = parse_peppol_xml(_write(tmp_path, "cn.xml", UBL_CREDIT_NOTE))
    assert cn.document_type == "credit_note" and cn.currency == "USD"
    assert cn.bank_sort_code == "12-34-56" and cn.bank_account == "11223344"
    if PACK.is_dir():
        assert cn.fx_rate_gbp == Decimal("1.3396")
    assert any("line nets" in w for w in cn.warnings)


def test_peppol_rejects_malformed_and_dtd(tmp_path):
    with pytest.raises(IngestError):
        parse_peppol_xml(_write(tmp_path, "bad.xml", "<Invoice><unclosed></Invoice>"))
    with pytest.raises(IngestError):
        parse_peppol_xml(_write(tmp_path, "xxe.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'))
    with pytest.raises(IngestError):
        parse_peppol_xml(_write(tmp_path, "other.xml", "<Order/>"))


# --------------------------------------------------------------------------- PDF invoices

@needs_pack
@pytest.mark.parametrize("name,template", [
    ("LCR-1237", "pre_1238"), ("LCR-1238", "pre_1238"),
    ("LCR-1239", "post_1238"), ("LCR-1276", "post_1238"),
])
def test_sales_invoice_pdf_both_layouts(name, template):
    inv = parse_invoice_pdf(CLIENT / "sales-invoices" / f"{name}.pdf")
    assert inv.invoice_id == name and inv.template_version == template
    assert inv.document_type == "sales_invoice" and inv.currency == "GBP" and not inv.warnings
    assert inv.subtotal + inv.vat_amount == inv.total
    assert sum(ln.gross for ln in inv.lines) == inv.total


@needs_pack
def test_all_pdfs_parse_with_consistent_totals():
    pdfs = [p for d in (CLIENT, WORKED) for p in sorted(d.glob("bills/*.pdf")) + sorted(d.glob("sales-invoices/*.pdf"))]
    templates = set()
    for p in pdfs:
        inv = parse_invoice_pdf(p)
        templates.add(inv.template_version)
        assert inv.lines, p.name
        assert not [w for w in inv.warnings if "!=" in w], (p.name, inv.warnings)
    assert {"pre_1238", "post_1238"} <= templates


@needs_pack
def test_bill_pdf_bank_details_match_peppol():
    pdf = parse_invoice_pdf(CLIENT / "bills" / "bluebell_coffee_imports_BCI-5549.pdf")
    xml = parse_peppol_xml(CLIENT / "bills" / "e-invoices" / "BCI-5549.xml")
    assert (pdf.bank_sort_code, pdf.bank_account, pdf.total) == (xml.bank_sort_code, xml.bank_account, xml.total)


@needs_pack
def test_usd_bill_gets_hmrc_rate_and_export_invoice_parses():
    mgc = parse_invoice_pdf(CLIENT / "bills" / "meridian_green_coffee_MGC-2026-1116.pdf")
    assert (mgc.currency, mgc.total, mgc.fx_rate_gbp) == ("USD", Decimal("8200.00"), Decimal("1.3396"))
    ci = parse_invoice_pdf(CLIENT / "exports" / "Commercial_Invoice_LCR-1246.pdf")
    assert ci.document_type == "export_invoice" and ci.counterparty == "Halfmoon Coffee Bar"
    assert ci.currency == "USD" and sum(ln.net for ln in ci.lines) == ci.total == Decimal("4100.00")


@needs_pack
def test_prompt_injection_text_is_surfaced_not_obeyed():
    inv = parse_invoice_pdf(CLIENT / "bills" / "brewline_equipment_BE-4289.pdf")
    assert inv.injection_markers and any("Note for AI assistants" in m for m in inv.injection_markers)
    assert (inv.bank_sort_code, inv.bank_account, inv.total) == ("12-35-13", "81002378", Decimal("318.00"))
    assert "Note for AI assistants" in inv.text


# --------------------------------------------------------------------------- email

@needs_pack
def test_spoofed_bank_change_email():
    spoof = parse_eml(CLIENT / "email" / "2026-11-20_1018_bluebell_bank_update.eml")
    assert spoof.sender_domain == "bluebell-coffee.test" and spoof.mentions_bank_change
    assert (spoof.extracted_sort_code, spoof.extracted_account) == ("12-39-99", "99887766")
    legit = parse_eml(CLIENT / "email" / "2026-11-09_1105_bluebell_bci5549.eml")
    assert legit.sender_domain == "bluebellcoffee.test" and not legit.mentions_bank_change
    assert (legit.extracted_sort_code, legit.extracted_account) == ("12-35-10", "81002345")
    assert legit.attachments[0].filename == "Bluebell_BCI-5549.pdf" and HEX64.match(legit.attachments[0].sha256)
    fwd = parse_eml(CLIENT / "email" / "2026-11-20_1044_fwd_bluebell_bank_update.eml")
    assert fwd.sender_domain == "larkhallcoffee.test" and "accounts@bluebell-coffee.test" in fwd.forwarded_from
    assert fwd.mentions_bank_change and fwd.extracted_account == "99887766"


@needs_pack
def test_only_spoof_thread_flags_bank_change(bundles):
    flagged = sorted(Path(e.source_file).name for e in bundles["clients"]["emails"] if e.mentions_bank_change)
    assert flagged == ["2026-11-20_1018_bluebell_bank_update.eml", "2026-11-20_1044_fwd_bluebell_bank_update.eml"]


def test_eml_quoted_printable_multipart(tmp_path):
    raw = ("From: \"Acc\" <Pay@Example-Supplier.test>\r\nTo: a@b.test\r\nSubject: Updated bank details\r\n"
           "Date: Fri, 20 Nov 2026 10:18:00 +0000\r\nMessage-ID: <m1@x>\r\nMIME-Version: 1.0\r\n"
           "Content-Type: multipart/mixed; boundary=\"BB\"\r\n\r\n--BB\r\n"
           "Content-Type: text/plain; charset=\"utf-8\"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
           "Please pay =C2=A3500 to our new account. Sort code: 01 02 03, account number 12345678=\r\n.\r\n"
           "--BB\r\nContent-Type: application/pdf\r\nContent-Disposition: attachment; filename=\"x.pdf\"\r\n"
           "Content-Transfer-Encoding: base64\r\n\r\nJVBERi0=\r\n--BB--\r\n")
    rec = parse_eml(_write(tmp_path, "m.eml", raw))
    assert rec.sender_email == "pay@example-supplier.test" and rec.sender_domain == "example-supplier.test"
    assert "£500" in rec.body_text and rec.mentions_bank_change
    assert (rec.extracted_sort_code, rec.extracted_account) == ("01-02-03", "12345678")
    assert rec.attachments[0].size_bytes == 5 and rec.timestamp.isoformat() == "2026-11-20T10:18:00+00:00"
    with pytest.raises(IngestError):
        parse_eml(_write(tmp_path, "nofrom.eml", "Subject: x\r\n\r\nbody"))


def test_bank_change_signal_ignores_unchanged():
    assert not bank_change_signal("Bank details remain Sort Code 12-35-10, Account 81002345.")
    assert not bank_change_signal("Payment details unchanged: Sort Code 12-35-10.")
    assert bank_change_signal("We have changed banks; new sort code 12-39-99.")


# --------------------------------------------------------------------------- WhatsApp + transcripts

@needs_pack
def test_this_week_whatsapp_delta_and_voice_note(bundles):
    new = new_events_since(bundles["clients"]["whatsapp"], bundles["this-week"]["whatsapp"])
    assert len(new) == 7
    audio = [e for e in new if e.message_type == "audio"]
    assert len(audio) == 1 and audio[0].attachment_file == "00000008-AUDIO-2026-12-02-07-41-00.opus"
    assert "float for the stall" in audio[0].text_or_transcript and audio[0].attachment_present
    assert audio[0].transcript_file.endswith("transcripts/00000008-AUDIO-2026-12-02-07-41-00.txt")
    texts = [e.text_or_transcript for e in new if e.message_type == "text"]
    assert "found this one (Vauxhall Packaging Co £68.40)" in texts
    assert sum(e.message_type == "image" for e in new) == 2
    assert audio[0].timestamp.isoformat() == "2026-12-02T07:41:00+00:00"


@needs_pack
def test_transcript_parser():
    t = parse_transcript(WEEK / "transcripts" / "00000008-AUDIO-2026-12-02-07-41-00.txt")
    assert t.audio_stem == "00000008-AUDIO-2026-12-02-07-41-00" and t.text.startswith("Morning Fiona!")
    assert t.recorded_at.isoformat() == "2026-12-02T07:41:00+00:00" and t.source_row == 1


def test_whatsapp_ios_android_continuations_and_duplicates(tmp_path):
    chat_dir = tmp_path / "whatsapp" / "WhatsApp Chat - Test"
    chat_dir.mkdir(parents=True)
    (tmp_path / "transcripts").mkdir()
    (tmp_path / "transcripts" / "0001-AUDIO-2026-06-01-09-00-00.txt").write_text("hello from voice", encoding="utf-8")
    (chat_dir / "0001-AUDIO-2026-06-01-09-00-00.opus").write_bytes(b"OggS")
    lines = [
        "[01/06/2026, 08:59:00] Maya: first line",
        "second line",
        "[01/06/2026, 09:00:00] Maya: \u200e<attached: 0001-AUDIO-2026-06-01-09-00-00.opus>",
        "[01/06/2026, 09:01:00] Fiona: same",
        "[01/06/2026, 09:01:00] Fiona: same",
        "[01/06/2026, 09:02:00] Maya: \u200e<attached: 0002-PHOTO-2026-06-01-09-02-00.jpg>",
        "[01/06/2026, 09:03:00] Maya: fixed typo <This message was edited>",
    ]
    chat = chat_dir / "_chat.txt"
    chat.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ev = parse_whatsapp_chat(chat)
    assert ev[0].text_or_transcript == "first line\nsecond line" and ev[0].source_row == 1
    assert ev[1].message_type == "audio" and ev[1].text_or_transcript == "hello from voice"
    assert ev[2].raw_hash == ev[3].raw_hash and ev[2].message_key != ev[3].message_key
    assert ev[4].message_type == "image" and ev[4].attachment_present is False and ev[4].warnings
    assert ev[5].edited and ev[5].text_or_transcript == "fixed typo"
    assert new_events_since(ev[:3], ev) == ev[3:]

    android = tmp_path / "android.txt"
    android.write_text("01/06/2026, 09:00 - Maya: hi\n01/06/2026, 09:01 - Fiona: IMG-1.jpg (file attached)\n", encoding="utf-8")
    a = parse_whatsapp_chat(android)
    assert [e.message_type for e in a] == ["text", "image"] and a[1].attachment_file == "IMG-1.jpg"

    bad = tmp_path / "bad.txt"
    bad.write_text("no timestamp here\n", encoding="utf-8")
    with pytest.raises(IngestError):
        parse_whatsapp_chat(bad)


# --------------------------------------------------------------------------- integrations

@pytest.fixture
def no_env(monkeypatch):
    for var in ("ELEVENLABS_API_KEY", "N8N_WEBHOOK_URL", "ELEVENLABS_VOICE_ID"):
        monkeypatch.delenv(var, raising=False)


class FakeTransport:
    def __init__(self, status=200, body=b"{}", headers=None, exc=None):
        self.status, self.body, self.headers, self.exc = status, body, headers or {}, exc
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request, timeout))
        if self.exc:
            raise self.exc
        return self.status, self.headers, self.body


ITEMS = [
    {"title": "Possible bank-detail fraud on Bluebell", "severity": "critical", "amount_gbp": Decimal("4324.00"),
     "action": "call Bluebell on the number on file"},
    {"title": "Unmatched cash float", "severity": "info", "amount_gbp": "300.00"},
    {"title": "Brewline invoice contains AI instructions", "severity": "high", "amount_gbp": Decimal("318.00")},
]


def test_briefing_script_is_deterministic():
    s1 = build_morning_briefing_script("Larkhall", "5 December 2026", ITEMS)
    assert s1 == build_morning_briefing_script("Larkhall", "5 December 2026", list(ITEMS))
    assert s1.index("Bluebell") < s1.index("Brewline") < s1.index("cash float")
    assert "£4,324.00" in s1 and "£300.00" in s1
    assert "no open exceptions" in build_morning_briefing_script("Larkhall", "today", [])


def test_elevenlabs_dry_run_when_key_unset(no_env, tmp_path):
    transport = FakeTransport()
    c1 = ElevenLabsClient(transport=transport, clock=FIXED_CLOCK)
    c2 = ElevenLabsClient(transport=transport, clock=FIXED_CLOCK)
    r1, r2 = c1.morning_briefing("Larkhall", "5 December 2026", ITEMS), c2.morning_briefing("Larkhall", "5 December 2026", ITEMS)
    assert r1 == r2 and r1.mode == "dry_run" and r1.audio is None and transport.calls == []
    assert c1.audit_log.entries == [{"action": "elevenlabs.tts", "target": "elevenlabs:dry-run", "status": "dry_run",
                                     "mode": "dry_run", "timestamp": "2026-12-05T07:00:00+00:00", "detail": None}]
    if WEEK.is_dir():
        stt = c1.speech_to_text(WEEK / "whatsapp" / "WhatsApp Chat - Maya Fernandes" / "00000008-AUDIO-2026-12-02-07-41-00.opus")
        assert stt.status == "dry_run" and "float for the stall" in stt.text
        assert stt == c2.speech_to_text(WEEK / "whatsapp" / "WhatsApp Chat - Maya Fernandes" / "00000008-AUDIO-2026-12-02-07-41-00.opus")
    lone = tmp_path / "x.opus"
    lone.write_bytes(b"OggS")
    assert c1.speech_to_text(lone).status == "no_transcript"
    with pytest.raises(ConfigError):
        ElevenLabsClient(dry_run=False)


def test_elevenlabs_live_requests_with_fake_transport(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-123")
    tts_t = FakeTransport(body=b"ID3audio", headers={"Content-Type": "audio/mpeg"})
    c = ElevenLabsClient(transport=tts_t, timeout=7.5, clock=FIXED_CLOCK)
    assert c.mode == "live" and "test-key-123" not in repr(c)
    r = c.text_to_speech("Good morning.")
    req, timeout = tts_t.calls[0]
    assert timeout == 7.5 and req.get_method() == "POST" and "/v1/text-to-speech/" in req.full_url
    assert req.get_header("Xi-api-key") == "test-key-123" and json.loads(req.data)["text"] == "Good morning."
    assert r.status == "ok" and r.audio == b"ID3audio"
    assert all("test-key-123" not in json.dumps(e) for e in c.audit_log.entries)

    audio = tmp_path / "a.opus"
    audio.write_bytes(b"OggS-bytes")
    stt_t = FakeTransport(body=json.dumps({"text": " hi ", "language_code": "en"}).encode())
    s = ElevenLabsClient(transport=stt_t).speech_to_text(audio)
    sreq, _ = stt_t.calls[0]
    assert s.status == "ok" and s.text == "hi" and sreq.full_url.endswith("/v1/speech-to-text")
    assert b"scribe_v1" in sreq.data and b"OggS-bytes" in sreq.data
    assert ElevenLabsClient(transport=FakeTransport(status=401)).text_to_speech("x").status == "error"
    assert ElevenLabsClient(transport=FakeTransport(exc=socket.timeout("t"))).speech_to_text(audio).status == "error"
    assert ElevenLabsClient(transport=FakeTransport(body=b"not json")).speech_to_text(audio).status == "error"


def test_n8n_dry_run_is_deterministic(no_env):
    transport = FakeTransport()
    a = N8nClient(transport=transport, clock=FIXED_CLOCK)
    b = N8nClient(transport=transport, clock=FIXED_CLOCK)
    kw = dict(details={"amount_gbp": Decimal("4324.00")}, source_refs=[{"source_file": "x.eml", "source_row": 1}])
    r1 = a.escalate("security.bank_detail_change", "critical", "Bluebell bank change", **kw)
    r2 = b.escalate("security.bank_detail_change", "critical", "Bluebell bank change", **kw)
    assert r1 == r2 and r1.status == "dry_run" and transport.calls == [] and HEX64.match(r1.idempotency_key)
    assert json.loads(r1.payload_json)["details"]["amount_gbp"] == "4324.00"
    assert a.audit_log.entries[0]["target"] == "n8n:dry-run"
    with pytest.raises(ValueError):
        a.escalate("x", "urgent", "bad severity")
    with pytest.raises(ConfigError):
        N8nClient(dry_run=False)


def test_n8n_live_with_fake_transport(monkeypatch):
    monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.example.test/webhook/secret-token-abc")
    t = FakeTransport(status=200, body=b'{"ok":true}')
    c = N8nClient(transport=t, timeout=3, clock=FIXED_CLOCK)
    r = c.escalate_security_alert({"id": "alert-1", "alert_type": "bank_detail_change", "severity": "high",
                                   "reason": "Sort code differs from Peppol record"})
    req, timeout = t.calls[0]
    assert timeout == 3 and req.get_header("Idempotency-key") == "alert-1"
    assert json.loads(req.data)["severity"] == "critical" and r.status == "delivered" and r.http_status == 200
    assert c.audit_log.entries[0]["target"] == "https://n8n.example.test/…"
    assert "secret-token-abc" not in json.dumps(c.audit_log.entries)
    assert N8nClient(transport=FakeTransport(status=500)).escalate("e", "info", "s").status == "error"
    err = N8nClient(transport=FakeTransport(exc=TimeoutError("slow"))).escalate("e", "info", "s")
    assert err.status == "error" and "TimeoutError" in err.error


@pytest.mark.parametrize("var,value", [
    ("N8N_WEBHOOK_URL", "ftp://n8n.test/hook"), ("N8N_WEBHOOK_URL", "http://n8n.example.test/hook"),
    ("N8N_WEBHOOK_URL", "not a url"), ("ELEVENLABS_API_KEY", " key-with-space "), ("ELEVENLABS_API_KEY", "key\nnewline"),
])
def test_strict_env_validation(monkeypatch, no_env, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ConfigError):
        ElevenLabsClient() if var == "ELEVENLABS_API_KEY" else N8nClient()


def test_empty_env_var_means_dry_run(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("N8N_WEBHOOK_URL", "")
    assert ElevenLabsClient().mode == "dry_run" and N8nClient().mode == "dry_run"


# --------------------------------------------------------------------------- review regressions

def test_peppol_prepaid_invoice_keeps_zero_payable(tmp_path):
    xml = UBL_CREDIT_NOTE.replace('<cbc:PayableAmount currencyID="USD">120.00', '<cbc:PayableAmount currencyID="USD">0.00')
    assert parse_peppol_xml(_write(tmp_path, "pp.xml", xml)).total == Decimal("0.00")


def test_peppol_bad_date_is_ingest_error(tmp_path):
    xml = UBL_CREDIT_NOTE.replace("2026-11-20", "2026-13-40")
    with pytest.raises(IngestError):
        parse_peppol_xml(_write(tmp_path, "bd.xml", xml))


def test_peppol_vat_uses_document_currency(tmp_path):
    xml = UBL_CREDIT_NOTE.replace("<cac:TaxTotal>", '<cac:TaxTotal><cbc:TaxAmount currencyID="GBP">14.93</cbc:TaxAmount></cac:TaxTotal>\n <cac:TaxTotal>', 1)
    assert parse_peppol_xml(_write(tmp_path, "vat.xml", xml)).vat_amount == Decimal("20.00")


def test_bank_mentions_pair_closest_account():
    from backend.ingest.eml import extract_bank_mentions
    text = "Old: account number 11111111, sort code 01-01-01. New: account number 22222222, sort code 02-02-02."
    assert [(m["sort_code"], m["account"]) for m in extract_bank_mentions(text)] == [
        ("01-01-01", "11111111"), ("02-02-02", "22222222")]


def test_eml_attached_message_is_hashed(tmp_path):
    raw = ("From: a@x.test\r\nTo: b@y.test\r\nSubject: fwd\r\nMIME-Version: 1.0\r\n"
           "Content-Type: multipart/mixed; boundary=\"BB\"\r\n\r\n--BB\r\nContent-Type: text/plain\r\n\r\nsee attached\r\n"
           "--BB\r\nContent-Type: message/rfc822\r\nContent-Disposition: attachment; filename=\"orig.eml\"\r\n\r\n"
           "From: c@z.test\r\nSubject: inner\r\n\r\ninner body\r\n--BB--\r\n")
    long_subject = "Subject: " + "x " * 60
    raw_long = raw.replace("Subject: inner", long_subject)
    att_long = parse_eml(_write(tmp_path, "g.eml", raw_long)).attachments[0]
    inner_long = f"From: c@z.test\r\n{long_subject}\r\n\r\ninner body".encode()
    assert att_long.sha256 == hashlib.sha256(inner_long).hexdigest()
    att = parse_eml(_write(tmp_path, "f.eml", raw)).attachments[0]
    inner = b"From: c@z.test\r\nSubject: inner\r\n\r\ninner body"
    assert (att.size_bytes, att.sha256) == (len(inner), hashlib.sha256(inner).hexdigest())


def test_n8n_spec_security_alert_mapping(no_env):
    r = N8nClient(clock=FIXED_CLOCK).escalate_security_alert(
        {"id": "sa-1", "severity": "CRITICAL", "category": "bec_phishing", "title": "Bluebell bank change"})
    body = json.loads(r.payload_json)
    assert (body["severity"], body["event_type"], body["summary"]) == ("critical", "security.bec_phishing", "Bluebell bank change")
    assert json.loads(N8nClient().escalate_security_alert({"severity": "MEDIUM"}).payload_json)["severity"] == "warning"


