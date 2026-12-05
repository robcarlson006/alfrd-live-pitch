"""Tests for the H2 price-list variance auditor and the Q3 Tom Harlow working papers exporter."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import openpyxl  # noqa: E402

from backend.engine.loaders import read_bank_file  # noqa: E402
from backend.ingest.price_audit import (  # noqa: E402
    audit_price_lists, findings_as_queries, match_item, parse_price_list,
)
from backend.ingest.working_papers_export import (  # noqa: E402
    HEADER_FILL, SHEETS, WorkingPapersError, build_working_papers, default_filename, export_working_papers,
    load_summary, money, query_rows, vat_boxes,
)

PACK = ROOT / "data" / "keane-keith-pack"
CLIENT = PACK / "clients" / "larkhall"
PRICE_LISTS = CLIENT / "price-lists"
Q2_XLSX = PACK / "worked-examples" / "larkhall" / "tom-working-papers" / "Larkhall Working Papers Q2 Aug 2026.xlsx"
FIXED_CLOCK = lambda: datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)  # noqa: E731
D = Decimal

needs_pack = pytest.mark.skipif(not CLIENT.is_dir(), reason="Keane & Keith data pack not present")


# --------------------------------------------------------------------------- price lists

@needs_pack
def test_bluebell_price_list_parsed_exactly():
    pl = parse_price_list(PRICE_LISTS / "Bluebell_Price_List_2026_H2.pdf", "bluebell")
    assert pl.supplier == "Bluebell Coffee Imports Ltd"
    assert (pl.valid_from, pl.valid_to, pl.issued) == (date(2026, 7, 1), date(2026, 12, 31), date(2026, 6, 24))
    assert pl.vat_rate == D("0")
    assert {i.code: i.unit_price for i in pl.items} == {
        "BB-BRA-NAT": D("7.20"), "BB-COL-WSH": D("8.00"), "BB-ETH-GUJ": D("9.40"), "BB-DEC-SW": D("9.10")}
    for item in pl.items:
        assert isinstance(item.unit_price, Decimal)
        assert item.basis == "per kg"
        assert item.source_file == "data/keane-keith-pack/clients/larkhall/price-lists/Bluebell_Price_List_2026_H2.pdf"
        assert item.line_text.startswith(item.code) and item.line_text.endswith(f"£{item.unit_price}")


@needs_pack
def test_pressmark_price_list_parsed_exactly():
    pl = parse_price_list(PRICE_LISTS / "Pressmark_Price_List_2026_H2.pdf", "pressmark")
    assert pl.supplier == "Pressmark Packaging Ltd"
    assert (pl.valid_from, pl.valid_to) == (date(2026, 7, 1), date(2026, 12, 31))  # window wraps a line break
    assert pl.vat_rate == D("20")
    assert {i.code: (i.unit_price, i.basis) for i in pl.items} == {
        "PM-1KG-VLV": (D("182.00"), "per 1,000"), "PM-250G-VLV": (D("118.00"), "per 1,000"),
        "PM-SHIP-100": (D("84.00"), "per 100")}
    assert [i.source_line for i in pl.items] == sorted(i.source_line for i in pl.items)


@needs_pack
def test_item_matching_is_unambiguous():
    pm = parse_price_list(PRICE_LISTS / "Pressmark_Price_List_2026_H2.pdf")
    bb = parse_price_list(PRICE_LISTS / "Bluebell_Price_List_2026_H2.pdf")
    assert match_item(pm, "1 kg Matte Kraft Valve Coffee Bags (per 1,000)").code == "PM-1KG-VLV"
    assert match_item(pm, "250 g Matte Kraft Valve Coffee Bags - Christmas Run (per 1,000)").code == "PM-250G-VLV"
    assert match_item(pm, "Corrugated Wholesale Shipping Cartons (per 100)").code == "PM-SHIP-100"
    assert match_item(pm, "Corrugated Wholesale Shipping Cartons (per 1,000)") is None  # basis mismatch
    assert match_item(bb, "Colombia Huila Washed Excelso Green Coffee").code == "BB-COL-WSH"
    assert match_item(bb, "Colombia Swiss Water Decaf Green Coffee").code == "BB-DEC-SW"
    assert match_item(bb, "Kenya AA Green Coffee") is None


# --------------------------------------------------------------------------- audit

@pytest.fixture(scope="module")
def report():
    if not CLIENT.is_dir():
        pytest.skip("Keane & Keith data pack not present")
    return audit_price_lists(CLIENT, clock=FIXED_CLOCK)


def test_every_q3_bluebell_and_pressmark_bill_audited(report):
    pdfs = sorted(d.invoice_id for d in report.documents if d.document_kind == "pdf")
    xmls = sorted(d.invoice_id for d in report.documents if d.document_kind == "peppol_ubl")
    assert pdfs == ["BCI-5478", "BCI-5512", "BCI-5549", "PM-2026-0912", "PM-2026-1018", "PM-2026-1104",
                    "PM-2026-1120"]
    assert xmls == ["BCI-5478", "BCI-5512", "BCI-5549"]
    assert all(date(2026, 9, 1) <= d.issue_date <= date(2026, 11, 30) for d in report.documents)
    assert all(d.lines_checked >= 1 for d in report.documents)
    assert all(not d.source_file.startswith("/") for d in report.documents)


def test_pressmark_overcharge_flagged_with_line_evidence(report):
    [f] = [f for f in report.findings if f.code == "price_variance"]
    assert f.invoice_id == "PM-2026-1018"
    assert f.source_file == "data/keane-keith-pack/clients/larkhall/bills/pressmark_packaging_PM-2026-1018.pdf"
    assert isinstance(f.source_line, int) and f.source_line > 0
    assert "1 kg Matte Kraft Valve Coffee Bags" in f.line_text and "£214.00" in f.line_text
    assert (f.claimed, f.verified, f.quantity) == (D("214.00"), D("182.00"), D("5"))
    assert (f.delta_net_gbp, f.delta_vat_gbp, f.delta_gross_gbp) == (D("160.00"), D("32.00"), D("192.00"))
    assert f.price_list_code == "PM-1KG-VLV" and f.price_list_line is not None
    assert f.price_list_file.endswith("Pressmark_Price_List_2026_H2.pdf")
    assert f.severity == "HIGH"


def test_bluebell_vat_charged_on_zero_rated_green_coffee(report):
    [vat] = [f for f in report.findings if f.code == "vat_rate_mismatch"]
    assert vat.invoice_id == "BCI-5512"
    assert vat.source_file.endswith("bills/bluebell_coffee_imports_BCI-5512.pdf")
    assert "20%" in vat.line_text and "£720.00" in vat.line_text
    assert (vat.claimed, vat.verified, vat.delta_vat_gbp, vat.delta_net_gbp) == (
        D("720.00"), D("0.00"), D("720.00"), D("0.00"))
    [mis] = [f for f in report.findings if f.code == "einvoice_mismatch"]
    assert mis.invoice_id == "BCI-5512" and (mis.claimed, mis.verified) == (D("4320.00"), D("3600.00"))
    assert mis.line_text == "Total Payable £4,320.00" and mis.source_line is not None
    assert "e-invoices/BCI-5512.xml" in mis.details


def test_clean_bills_have_no_findings(report):
    flagged = {f.invoice_id for f in report.findings}
    assert flagged == {"BCI-5512", "PM-2026-1018"}
    for d in report.documents:
        if d.invoice_id in ("BCI-5478", "BCI-5549", "PM-2026-0912", "PM-2026-1104", "PM-2026-1120") or \
                d.document_kind == "peppol_ubl":
            assert d.finding_ids == ()


def test_totals_are_exact_decimals(report):
    assert report.total_overcharge_net_gbp == D("160.00")
    assert report.total_overcharge_vat_gbp == D("752.00")
    assert report.total_overcharge_gross_gbp == D("912.00")
    for f in report.findings:
        for v in (f.delta_net_gbp, f.delta_vat_gbp, f.delta_gross_gbp):
            assert isinstance(v, Decimal) and v.as_tuple().exponent == -2


def test_alerts_and_audit_events_follow_spec_contracts(report):
    alerts = report.security_alerts()
    assert len(alerts) == len(report.findings) == len(report.audit_events) == 3
    for a in alerts:
        assert set(a) == {"id", "severity", "category", "title", "source_file", "status", "details", "comparison"}
        assert a["category"] == "price_variance" and a["status"] == "review"
        assert "Evidence: data/keane-keith-pack/clients/larkhall/bills/" in a["details"]
        assert all(v is None or isinstance(v, str) for v in a["comparison"].values())
    for e in report.audit_events:
        assert set(e) == {"event_id", "timestamp", "actor", "action", "target_id", "rule_or_confidence",
                          "delta_gbp", "note"}
        assert e["timestamp"] == "2026-12-05T09:00:00+00:00" and e["actor"] == "devin.price_audit"
        D(e["delta_gbp"])
    blob = json.loads(report.to_json())
    assert blob["total_overcharge_gross_gbp"] == "912.00"


def test_audit_is_deterministic(report):
    again = audit_price_lists(CLIENT, clock=FIXED_CLOCK)
    assert again.to_json() == report.to_json()


def test_q2_window_excludes_q3_bills():
    if not CLIENT.is_dir():
        pytest.skip("Keane & Keith data pack not present")
    r = audit_price_lists(CLIENT, start=date(2026, 6, 1), end=date(2026, 8, 31), clock=FIXED_CLOCK)
    assert r.documents == () and r.findings == ()


def test_findings_as_queries(report):
    rows = findings_as_queries(report.findings, "05/12/2026")
    assert len(rows) == 3 and all("Evidence: data/keane-keith-pack/" in r["resolution"] for r in rows)


# --------------------------------------------------------------------------- working papers

def _bank_months() -> list[dict]:
    months = []
    for m in ("2026-09", "2026-10", "2026-11"):
        txns = read_bank_file(str(CLIENT / "bank" / f"{m}.csv"))
        first, last = txns[0], txns[-1]
        money_in = sum((t.credit for t in txns), D("0.00"))
        money_out = sum((t.debit for t in txns), D("0.00"))
        months.append({"month": m, "opening_gbp": str(first.balance - first.amount),
                       "money_in_gbp": str(money_in), "money_out_gbp": str(money_out),
                       "ledger_balance_gbp": str(last.balance)})
    return months


@pytest.fixture(scope="module")
def summary(report):
    return {
        "period": "Q3", "period_key": "26A3", "period_start": "2026-09-01", "period_end": "2026-11-30",
        "prepared_by": "Tom Harlow, AAT", "prepared_on": "2026-12-05",
        "kpis": {"total_volume_gbp": "250000.00", "auto_matched_pct": "94.2", "open_exceptions": 4,
                 "net_vat_due_gbp": "1250.40", "bank_closing_gbp": "30000.00"},
        "bank": {"account": "Thameside Bank 12-34-56 / 12345678", "months": _bank_months()},
        "sales_channels": [
            {"channel": "Wholesale UK Cafes (beans 0%, rental & cups 20%)", "gross_gbp": "60000.00",
             "net_gbp": "57800.00", "vat_gbp": "2200.00", "notes": "Per sales invoices"},
            {"channel": "Saturday Market - Hot Drinks (20% VAT, 1/6)", "gross_gbp": "7200.00",
             "net_gbp": "6000.00", "vat_gbp": "1200.00", "notes": "TillPoint items"},
        ],
        "purchases": [
            {"category": "Green Coffee Imports (Meridian, Altiplano, Bluebell)", "net_gbp": "40000.00",
             "vat_gbp": "0", "treatment": "0% Zero-rated food"},
            {"category": "Standard-Rated UK Supplier Bills", "net_gbp": "10749.80", "vat_gbp": "2149.60",
             "treatment": "20% Standard-rated"},
        ],
        "vat_return": {"period_key": "26A3", "boxes": [
            {"box": 1, "label": "VAT due on sales and other outputs", "amount_gbp": "3400.00", "rule": "VFOOD4220",
             "evidence_count": 80},
            {"box": 2, "label": "VAT due on acquisitions", "amount_gbp": "0.00"},
            {"box": 3, "label": "Total VAT due", "amount_gbp": "3400.00"},
            {"box": 4, "label": "VAT reclaimed", "amount_gbp": "2149.60", "evidence_count": 55},
            {"box": 5, "label": "Net VAT", "amount_gbp": "1250.40"},
            {"box": 6, "label": "Sales ex VAT", "amount_gbp": "105000.75"},
            {"box": 7, "label": "Purchases ex VAT", "amount_gbp": "64000.00"},
            {"box": 8, "label": "EU supplies", "amount_gbp": "0"},
            {"box": 9, "label": "EU acquisitions", "amount_gbp": "0"},
        ]},
        "queries": [{"raised": "2026-12-02", "item": "GBP 300.00 ATM withdrawal", "asked_how": "WhatsApp (Fiona)",
                     "answered": "2026-12-03", "resolution": "Market stall cash float."}],
        "exceptions": [{"id": "EX-1", "code": "Q2", "title": "LONDON DIRECT ONLINE", "amount_gbp": "84.00",
                        "status": "open", "evidence": "bank/2026-10.csv:41", "suggested_action": "Chase Maya"}],
        "price_audit": report.to_dict(),
    }


@pytest.fixture(scope="module")
def workbook_path(summary, tmp_path_factory):
    return export_working_papers(summary, tmp_path_factory.mktemp("wp"))


@pytest.fixture(scope="module")
def wb(workbook_path):
    return openpyxl.load_workbook(workbook_path)


@pytest.fixture(scope="module")
def q2():
    if not Q2_XLSX.is_file():
        pytest.skip("Q2 working papers template not present")
    return openpyxl.load_workbook(Q2_XLSX)


def test_export_filename_and_sheet_order(workbook_path, wb, summary):
    assert workbook_path.name == "Larkhall Working Papers Q3 Nov 2026.xlsx" == default_filename(summary)
    assert wb.sheetnames == list(SHEETS) == ["W0 Index", "W1 Bank", "W2 Sales", "W3 Purchases", "W4 VAT Return",
                                             "W5 Queries"]
    assert wb.properties.creator == "Tom Harlow"
    assert wb.properties.title == "Larkhall Coffee Roasters Ltd - Working Papers Q3 Nov 2026"


def test_structure_mirrors_q2_template(wb, q2):
    pairs = [("W1 Bank", "W1 Bank"), ("W2 Sales", "W2 Sales"), ("W3 Purchases", "W3 Purchases"),
             ("W4 VAT Return", "W4 VAT return"), ("W5 Queries", "W5 Queries")]
    for ours, theirs in pairs:
        a, b = wb[ours], q2[theirs]
        hdr = lambda ws: [c.value for c in ws[3] if c.value is not None]  # noqa: E731
        assert hdr(a) == hdr(b), ours
        assert a["A3"].fill.fgColor.rgb == b["A3"].fill.fgColor.rgb == HEADER_FILL
        assert a["A3"].font.b and a["A1"].font.b
        assert a["A1"].value.split(" - ")[0] == b["A1"].value.split(" - ")[0]
    q2_labels = [q2["W0 Index"].cell(row=r, column=1).value for r in range(3, 11)]
    assert [wb["W0 Index"].cell(row=r, column=1).value for r in range(3, 11)] == q2_labels
    q2_boxes = [(q2["W4 VAT return"].cell(row=r, column=1).value, q2["W4 VAT return"].cell(row=r, column=2).value)
                for r in range(4, 13)]
    ours = [(wb["W4 VAT Return"].cell(row=r, column=1).value, wb["W4 VAT Return"].cell(row=r, column=2).value)
            for r in range(4, 13)]
    assert [a for a, _ in ours] == [a for a, _ in q2_boxes]


def test_w0_index(wb):
    ws = wb["W0 Index"]
    assert ws["A1"].value == "Keane & Keith - Working Papers Q3 (1 September to 30 November 2026)"
    vals = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value for r in range(3, ws.max_row + 1)}
    assert vals["Client"] == "Larkhall Coffee Roasters Ltd"
    assert vals["VAT Registration"] == "GB901234511"
    assert vals["Quarter Covered"] == "01/09/2026 to 30/11/2026 (VAT Period 26A3)"
    assert vals["Prepared By"] == "Tom Harlow, AAT (05/12/2026)"
    assert vals["Open Exceptions"] == 4


def test_w1_bank_uses_formulas_and_real_bank_balances(wb, summary):
    ws = wb["W1 Bank"]
    assert ws["A1"].value == "W1 - Bank Reconciliations (Thameside Bank 12-34-56 / 12345678)"
    assert [ws.cell(row=r, column=1).value for r in (4, 5, 6)] == ["2026-09", "2026-10", "2026-11"]
    for r in (4, 5, 6):
        assert ws[f"E{r}"].value == f"=B{r}+C{r}-D{r}" and ws[f"G{r}"].value == f"=E{r}-F{r}"
        assert ws[f"B{r}"].number_format == "#,##0.00"
    for m in summary["bank"]["months"]:  # statement arithmetic reconciles exactly in Decimal
        assert D(m["opening_gbp"]) + D(m["money_in_gbp"]) - D(m["money_out_gbp"]) == D(m["ledger_balance_gbp"])
    months = summary["bank"]["months"]
    assert months[1]["opening_gbp"] == months[0]["ledger_balance_gbp"]


def test_w2_w3_totals_are_formulas(wb):
    w2, w3 = wb["W2 Sales"], wb["W3 Purchases"]
    assert w2["A1"].value == "W2 - Sales Summary by Channel (Sep - Nov 2026)"
    assert (w2["A6"].value, w2["B6"].value, w2["D6"].value) == ("TOTAL", "=SUM(B4:B5)", "=SUM(D4:D5)")
    assert w3["A1"].value == "W3 - Purchases & Input VAT Summary (Sep - Nov 2026)"
    assert (w3["A6"].value, w3["C6"].value) == ("TOTAL", "=SUM(C4:C5)")


def test_w4_vat_return(wb):
    ws = wb["W4 VAT Return"]
    assert ws["A1"].value == "W4 - UK VAT Return (Period 26A3: 01/09/2026 to 30/11/2026)"
    assert D(str(ws["C4"].value)) == D("3400") and D(str(ws["C7"].value)) == D("2149.60")
    assert ws["C6"].value == "=C4+C5" and ws["C8"].value == "=ABS(C6-C7)"
    assert ws["C9"].value == 105000 and ws["C9"].number_format == "#,##0"
    assert "exact 105000.75" in ws["D9"].value
    assert ws["D4"].value == "80 ledger entries; VFOOD4220"


def test_w5_queries_include_exceptions_and_price_audit(wb):
    ws = wb["W5 Queries"]
    assert ws["A1"].value == "W5 - Quarter 3 Queries & Resolutions"
    items = [ws.cell(row=r, column=3).value for r in range(4, ws.max_row + 1)]
    assert len(items) == 1 + 1 + 3
    assert items[0] == "GBP 300.00 ATM withdrawal" and ws["B4"].value == "02/12/2026" and ws["E4"].value == "03/12/2026"
    assert items[1] == "Q2: LONDON DIRECT ONLINE (GBP 84.00)" and ws["E5"].value == "Open"
    joined = " ".join(ws.cell(row=r, column=6).value for r in range(4, ws.max_row + 1))
    assert "pressmark_packaging_PM-2026-1018.pdf:" in joined and "Gross delta GBP 192.00" in joined
    assert "bluebell_coffee_imports_BCI-5512.pdf:" in joined
    assert [ws.cell(row=r, column=1).value for r in range(4, ws.max_row + 1)] == [1, 2, 3, 4, 5]


def test_money_values_are_written_as_exact_decimals(workbook_path):
    import zipfile
    with zipfile.ZipFile(workbook_path) as z:
        names = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
        w4 = z.read(names[4]).decode()
    assert "<v>2149.6</v>" in w4 and "<v>3400</v>" in w4  # Decimal str(), never a binary float repr


def test_floats_rejected_and_vat_arithmetic_checked(summary):
    with pytest.raises(WorkingPapersError):
        money(1532.17, "x")
    bad = json.loads(json.dumps(summary, default=str))
    bad["vat_return"]["boxes"][4]["amount_gbp"] = "1250.41"
    with pytest.raises(WorkingPapersError, match="Box 5"):
        build_working_papers(bad)
    bad["vat_return"]["boxes"][4]["amount_gbp"] = 1250.40
    with pytest.raises(WorkingPapersError, match="float"):
        build_working_papers(bad)
    assert vat_boxes(summary)[5]["amount"] == D("1250.40")


def test_minimal_summary_and_json_loader(tmp_path):
    src = tmp_path / "summary.json"
    src.write_text(json.dumps({"vat_return": {"period_key": "26A3", "boxes": [
        {"box": 1, "amount_gbp": 100.10}, {"box": 4, "amount_gbp": "40.05"}]}}))
    s = load_summary(src)
    assert s["vat_return"]["boxes"][0]["amount_gbp"] == D("100.10")
    out = export_working_papers(s, tmp_path / "out" / "wp.xlsx")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == list(SHEETS)
    assert wb["W2 Sales"]["A4"].value == "TOTAL"
    assert vat_boxes(s)[5]["amount"] == D("60.05")


def test_summary_text_is_never_written_as_formula(tmp_path):
    s = {"queries": [{"item": "=HYPERLINK(\"http://x\",\"y\")", "resolution": "=1+1"}],
         "purchases": [{"category": "=cmd", "net_gbp": "1.00"}]}
    out = export_working_papers(s, tmp_path / "wp.xlsx")
    wb = openpyxl.load_workbook(out)
    for cell in (wb["W5 Queries"]["C4"], wb["W5 Queries"]["F4"], wb["W3 Purchases"]["A4"]):
        assert cell.data_type == "s" and cell.value.startswith("=")
    assert wb["W3 Purchases"]["B5"].data_type == "f"


def test_default_filename_cannot_escape_export_dir(tmp_path):
    s = {"period": "../../evil/Q3"}
    name = default_filename(s)
    assert "/" not in name and "\\" not in name and ".." not in name
    out = export_working_papers(s, tmp_path)
    assert out.parent == tmp_path


def test_box5_label_reflects_repayment():
    s = {"vat_return": {"boxes": [{"box": 1, "amount_gbp": "100.00"}, {"box": 4, "amount_gbp": "250.00"}]}}
    b5 = vat_boxes(s)[5]
    assert b5["amount"] == D("150.00") and "reclaim" in b5["label"]
    s["vat_return"]["boxes"][1]["amount_gbp"] = "40.00"
    assert "to pay" in vat_boxes(s)[5]["label"]


def test_resolved_exception_without_date_is_not_given_one():
    rows = query_rows({"exceptions": [{"id": "EX-9", "title": "T", "status": "approved"}]}, "05/12/2026")
    assert rows[0]["answered"] == "Resolved (date not recorded)"


def test_overcharge_shown_on_pdf_and_peppol_counted_once(report):
    import dataclasses
    from backend.ingest.price_audit import _overcharges
    [f] = [f for f in report.findings if f.code == "price_variance"]
    twin = dataclasses.replace(f, id="PRICE-999", source_file="bills/e-invoices/PM-2026-1018.xml")
    assert _overcharges([f, twin]) == [f]
    repeat = dataclasses.replace(f, id="PRICE-998", source_line=(f.source_line or 0) + 1)
    assert _overcharges([f, twin, repeat]) == [f, repeat]


def test_pdf_document_links_einvoice_mismatch(report):
    [mis] = [f for f in report.findings if f.code == "einvoice_mismatch"]
    [doc] = [d for d in report.documents if d.invoice_id == "BCI-5512" and d.document_kind == "pdf"]
    assert mis.id in doc.finding_ids


def test_mismatch_does_not_instruct_payment(report):
    [mis] = [f for f in report.findings if f.code == "einvoice_mismatch"]
    assert "Pay the" not in mis.details and "verified liability" in mis.details


def test_default_box5_label_follows_box_values_in_excel(tmp_path):
    s = {"vat_return": {"boxes": [{"box": 1, "amount_gbp": "100.00"}, {"box": 4, "amount_gbp": "250.00"}]}}
    ws = openpyxl.load_workbook(export_working_papers(s, tmp_path / "wp.xlsx"))["W4 VAT Return"]
    assert ws["B8"].data_type == "f" and ws["B8"].value.startswith("=IF(C7>C6,")
