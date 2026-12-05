"""Tom Harlow-style quarterly working papers (Excel) generated from a CloseOS summary dict.

Mirrors `worked-examples/larkhall/tom-working-papers/Larkhall Working Papers Q2 Aug 2026.xlsx`:
same sheet naming, title row 1, navy header row 3, data from row 4, live Excel formulas for derived
cells (statement closing, variances, totals, VAT Box 3 / Box 5) and `#,##0.00` money formats.

Input summary dict (all money as decimal strings, ints or Decimal; floats are rejected):

    {
      "period": "Q3", "period_key": "26A3", "period_start": "2026-09-01", "period_end": "2026-11-30",
      "prepared_by": "Tom Harlow, AAT", "prepared_on": "2026-12-05", "reviewed_by": ..., "reviewed_on": ...,
      "submitted": "...", "status": "...",
      "kpis": {...},                                    # SPEC.md /api/close/summary kpis (optional)
      "bank": {"account": "Thameside Bank 12-34-56 / 12345678",
               "months": [{"month", "opening_gbp", "money_in_gbp", "money_out_gbp", "ledger_balance_gbp"}]},
      "sales_channels": [{"channel", "gross_gbp", "net_gbp", "vat_gbp", "notes"}],
      "purchases": [{"category", "net_gbp", "vat_gbp", "treatment"}],
      "vat_return": {"period_key", "boxes": [{"box", "label", "amount_gbp", "rule", "evidence_count"}]},
      "queries": [{"raised", "item", "asked_how", "answered", "resolution"}],
      "exceptions": [{"id", "code", "title", "amount_gbp", "status", "evidence", "suggested_action"}],
      "price_audit": PriceAuditReport.to_dict()          # optional; findings become W5 queries
    }
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping

from .common import IngestError

TWO_DP = Decimal("0.01")
MONEY_FMT = "#,##0.00"
POUNDS_FMT = "#,##0"
HEADER_FILL = "FF1B2A4A"
HEADER_FONT_COLOR = "FFFFFFFF"
TITLE_FONT = "Geist"

CLIENT = {
    "name": "Larkhall Coffee Roasters Ltd", "vat_registration": "GB901234511", "company_number": "98412031",
    "bank_account": "Thameside Bank 12-34-56 / 12345678",
}
SHEETS = ("W0 Index", "W1 Bank", "W2 Sales", "W3 Purchases", "W4 VAT Return", "W5 Queries")
HEADERS = {
    "W1 Bank": ("Month", "Opening Balance", "Money In", "Money Out", "Statement Closing", "Ledger 1200 Balance",
                "Variance"),
    "W2 Sales": ("Channel", "Gross Takings", "Net Sales (ex VAT)", "Output VAT", "Notes / Basis"),
    "W3 Purchases": ("Category", "Net (GBP)", "Input VAT (Box 4)", "VAT Treatment"),
    "W4 VAT Return": ("Box", "Description", "Value", "Record Count / Source"),
    "W5 Queries": ("#", "Raised", "Item", "Asked How", "Answered", "Resolution / Journal"),
}
WIDTHS = {
    "W0 Index": {"A": 56, "B": 72},
    "W1 Bank": {"A": 56, "B": 18, "C": 12, "D": 12, "E": 20, "F": 22, "G": 12},
    "W2 Sales": {"A": 51, "B": 16, "C": 21, "D": 14, "E": 56},
    "W3 Purchases": {"A": 56, "B": 14, "C": 20, "D": 47},
    "W4 VAT Return": {"A": 56, "B": 49, "C": 14, "D": 47},
    "W5 Queries": {"A": 39, "B": 13, "C": 56, "D": 21, "E": 13, "F": 56},
}
VAT_BOX_LABELS = {
    1: "VAT due on sales and other outputs", 2: "VAT due on acquisitions",
    3: "Total VAT due (Box 1 + Box 2)", 4: "VAT reclaimed on purchases and other inputs",
    5: "Net VAT to pay to HMRC (Box 3 - Box 4)", 6: "Total value of sales ex VAT (whole pounds)",
    7: "Total value of purchases ex VAT (whole pounds)", 8: "Total value of EU supplies ex VAT",
    9: "Total value of EU acquisitions ex VAT",
}
BOX5_RECLAIM_LABEL = "Net VAT to reclaim from HMRC (Box 4 - Box 3)"
WHOLE_POUND_BOXES = {6, 7, 8, 9}


class WorkingPapersError(IngestError):
    """Summary dict cannot be rendered into deterministic working papers."""


def money(value: Any, field: str) -> Decimal:
    """Exact Decimal (2 dp, ROUND_HALF_UP) from str/int/Decimal. Floats are refused."""
    if isinstance(value, (bool, float)):
        raise WorkingPapersError(f"{field}: float/bool not allowed for money ({value!r}); use a decimal string")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, int):
        d = Decimal(value)
    elif isinstance(value, str):
        try:
            d = Decimal(value.strip().replace(",", "").replace("£", ""))
        except InvalidOperation as exc:
            raise WorkingPapersError(f"{field}: not a decimal amount: {value!r}") from exc
    else:
        raise WorkingPapersError(f"{field}: expected decimal string, got {type(value).__name__}")
    return d.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _opt_money(row: Mapping[str, Any], key: str, field: str) -> Decimal:
    return money(row.get(key, "0"), field)


def _uk(raw: Any) -> str:
    """ISO date -> DD/MM/YYYY (Tom's format); other strings pass through."""
    if raw is None or raw == "":
        return ""
    if isinstance(raw, date):
        return raw.strftime("%d/%m/%Y")
    try:
        return date.fromisoformat(str(raw)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(raw)


def _period(summary: Mapping[str, Any]) -> tuple[str, str, date, date]:
    label = str(summary.get("period", "Q3"))
    start = date.fromisoformat(str(summary.get("period_start", "2026-09-01")))
    end = date.fromisoformat(str(summary.get("period_end", "2026-11-30")))
    key = str(summary.get("period_key") or (summary.get("vat_return") or {}).get("period_key") or "26A3")
    if end < start:
        raise WorkingPapersError(f"period_end {end} before period_start {start}")
    return label, key, start, end


def _span(start: date, end: date) -> str:
    return f"{start.strftime('%b')} - {end.strftime('%b %Y')}"


def _style(ws, widths: Mapping[str, float], title: str, headers: Iterable[str] | None, title_size: float = 10):
    from openpyxl.styles import Font, PatternFill

    ws["A1"] = title
    ws["A1"].font = Font(name=TITLE_FONT, size=title_size, bold=True)
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    if headers:
        fill = PatternFill(fill_type="solid", fgColor=HEADER_FILL)
        for i, h in enumerate(headers, start=1):
            c = ws.cell(row=3, column=i, value=h)
            c.font = Font(name=TITLE_FONT, size=10, bold=True, color=HEADER_FONT_COLOR)
            c.fill = fill


def _num(cell, value, fmt: str = MONEY_FMT) -> None:
    cell.value = value
    cell.number_format = fmt


def _text(cell, value: Any):
    """Write summary-supplied text as a literal string, never as an Excel formula."""
    cell.value = value
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"
    return cell


def _bold_row(ws, row: int, ncols: int) -> None:
    from openpyxl.styles import Font

    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).font = Font(bold=True)


def _w0(ws, s: Mapping[str, Any], label: str, key: str, start: date, end: date) -> None:
    from openpyxl.styles import Font

    _style(ws, WIDTHS["W0 Index"],
           f"Keane & Keith - Working Papers {label} ({start.day} {start:%B} to {end.day} {end:%B %Y})", None, 13)
    client = {**CLIENT, **(s.get("client") or {})}
    prepared = s.get("prepared_by", "Tom Harlow, AAT")
    reviewed = s.get("reviewed_by", "Fiona Keane, ACA")
    rows = [
        ("Client", client["name"]),
        ("VAT Registration", client["vat_registration"]),
        ("Company Number", client["company_number"]),
        ("Quarter Covered", f"{_uk(start)} to {_uk(end)} (VAT Period {key})"),
        ("Prepared By", f"{prepared} ({_uk(s['prepared_on'])})" if s.get("prepared_on") else prepared),
        ("Reviewed By", f"{reviewed} ({_uk(s['reviewed_on'])})" if s.get("reviewed_on") else f"{reviewed} (pending)"),
        ("Submitted to HMRC", s.get("submitted", "Not yet submitted")),
        ("Status", s.get("status", "Prepared - awaiting partner review")),
    ]
    kpis = s.get("kpis") or {}
    if kpis:
        if "net_vat_due_gbp" in kpis:
            rows.append(("Net VAT Due (CloseOS)", money(kpis["net_vat_due_gbp"], "kpis.net_vat_due_gbp")))
        if "bank_closing_gbp" in kpis:
            rows.append(("Bank Closing Balance (CloseOS)", money(kpis["bank_closing_gbp"], "kpis.bank_closing_gbp")))
        if "open_exceptions" in kpis:
            rows.append(("Open Exceptions", int(kpis["open_exceptions"])))
        if "auto_matched_pct" in kpis:
            rows.append(("Auto-Matched (%)", str(kpis["auto_matched_pct"])))
    rows.append(("Sheets", ", ".join(SHEETS[1:])))
    for i, (k, v) in enumerate(rows, start=3):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        c = ws.cell(row=i, column=2)
        if isinstance(v, Decimal):
            _num(c, v)
        else:
            _text(c, v)
    ws.title = SHEETS[0]


def _w1(ws, s: Mapping[str, Any]) -> None:
    bank = s.get("bank") or {}
    _style(ws, WIDTHS["W1 Bank"], f"W1 - Bank Reconciliations ({bank.get('account', CLIENT['bank_account'])})",
           HEADERS["W1 Bank"])
    for r, m in enumerate(bank.get("months") or [], start=4):
        f = f"bank.months[{r - 4}]"
        _text(ws.cell(row=r, column=1), str(m["month"]))
        _num(ws.cell(row=r, column=2), money(m["opening_gbp"], f + ".opening_gbp"))
        _num(ws.cell(row=r, column=3), money(m["money_in_gbp"], f + ".money_in_gbp"))
        _num(ws.cell(row=r, column=4), money(m["money_out_gbp"], f + ".money_out_gbp"))
        _num(ws.cell(row=r, column=5), f"=B{r}+C{r}-D{r}")
        _num(ws.cell(row=r, column=6), money(m["ledger_balance_gbp"], f + ".ledger_balance_gbp"))
        _num(ws.cell(row=r, column=7), f"=E{r}-F{r}")


def _w2(ws, s: Mapping[str, Any], start: date, end: date) -> None:
    _style(ws, WIDTHS["W2 Sales"], f"W2 - Sales Summary by Channel ({_span(start, end)})", HEADERS["W2 Sales"])
    rows = s.get("sales_channels") or []
    r = 4
    for i, ch in enumerate(rows):
        f = f"sales_channels[{i}]"
        _text(ws.cell(row=r, column=1), ch["channel"])
        _num(ws.cell(row=r, column=2), money(ch["gross_gbp"], f + ".gross_gbp"))
        _num(ws.cell(row=r, column=3), money(ch["net_gbp"], f + ".net_gbp"))
        _num(ws.cell(row=r, column=4), _opt_money(ch, "vat_gbp", f + ".vat_gbp"))
        _text(ws.cell(row=r, column=5), ch.get("notes", ""))
        r += 1
    ws.cell(row=r, column=1, value="TOTAL")
    for col in "BCD":
        _num(ws[f"{col}{r}"], f"=SUM({col}4:{col}{r - 1})" if rows else 0)
    _bold_row(ws, r, 4)


def _w3(ws, s: Mapping[str, Any], start: date, end: date) -> None:
    _style(ws, WIDTHS["W3 Purchases"], f"W3 - Purchases & Input VAT Summary ({_span(start, end)})",
           HEADERS["W3 Purchases"])
    rows = s.get("purchases") or []
    r = 4
    for i, p in enumerate(rows):
        f = f"purchases[{i}]"
        _text(ws.cell(row=r, column=1), p["category"])
        _num(ws.cell(row=r, column=2), money(p["net_gbp"], f + ".net_gbp"))
        _num(ws.cell(row=r, column=3), _opt_money(p, "vat_gbp", f + ".vat_gbp"))
        _text(ws.cell(row=r, column=4), p.get("treatment", ""))
        r += 1
    ws.cell(row=r, column=1, value="TOTAL")
    for col in "BC":
        _num(ws[f"{col}{r}"], f"=SUM({col}4:{col}{r - 1})" if rows else 0)
    _bold_row(ws, r, 3)


def vat_boxes(summary: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    """Box number -> {amount (Decimal), label, source}; checks Box 3 and Box 5 arithmetic exactly."""
    vr = summary.get("vat_return") or {}
    boxes: dict[int, dict[str, Any]] = {}
    for i, b in enumerate(vr.get("boxes") or []):
        n = int(b["box"])
        if n not in VAT_BOX_LABELS:
            raise WorkingPapersError(f"vat_return.boxes[{i}]: unknown box {b['box']!r}")
        amount = money(b["amount_gbp"], f"vat_return.boxes[{i}].amount_gbp")
        parts = []
        if b.get("evidence_count") is not None:
            parts.append(f"{int(b['evidence_count'])} ledger entries")
        if b.get("rule"):
            parts.append(str(b["rule"]))
        boxes[n] = {"amount": amount, "label": b.get("label") or VAT_BOX_LABELS[n],
                    "source": "; ".join(parts)}
    zero = Decimal("0.00")
    for n in (1, 2, 4, 6, 7, 8, 9):
        boxes.setdefault(n, {"amount": zero, "label": VAT_BOX_LABELS[n], "source": "None"})
    box3 = boxes[1]["amount"] + boxes[2]["amount"]
    box5 = abs(box3 - boxes[4]["amount"])
    if 3 in boxes and boxes[3]["amount"] != box3:
        raise WorkingPapersError(f"Box 3 {boxes[3]['amount']} != Box 1 + Box 2 = {box3}")
    if 5 in boxes and boxes[5]["amount"] != box5:
        raise WorkingPapersError(f"Box 5 {boxes[5]['amount']} != |Box 3 - Box 4| = {box5}")
    boxes.setdefault(3, {"amount": box3, "label": VAT_BOX_LABELS[3], "source": "Calculated"})
    boxes.setdefault(5, {"amount": box5, "label": VAT_BOX_LABELS[5], "source": "Calculated"})
    if boxes[4]["amount"] > box3 and boxes[5]["label"] == VAT_BOX_LABELS[5]:
        boxes[5]["label"] = BOX5_RECLAIM_LABEL
    for n in WHOLE_POUND_BOXES:
        exact = boxes[n]["amount"]
        whole = exact.to_integral_value(rounding=ROUND_DOWN)
        boxes[n]["whole"] = whole
        if exact != whole:
            boxes[n]["source"] = f"{boxes[n]['source']} (exact {exact})".strip()
    return boxes


def _w4(ws, s: Mapping[str, Any], key: str, start: date, end: date) -> None:
    _style(ws, WIDTHS["W4 VAT Return"],
           f"W4 - UK VAT Return (Period {key}: {_uk(start)} to {_uk(end)})", HEADERS["W4 VAT Return"])
    boxes = vat_boxes(s)
    for n in range(1, 10):
        r = n + 3
        b = boxes[n]
        ws.cell(row=r, column=1, value=f"Box {n}")
        if n == 5 and b["label"] in (VAT_BOX_LABELS[5], BOX5_RECLAIM_LABEL):
            ws.cell(row=r, column=2).value = f'=IF(C7>C6,"{BOX5_RECLAIM_LABEL}","{VAT_BOX_LABELS[5]}")'
        else:
            _text(ws.cell(row=r, column=2), b["label"])
        if n == 3:
            _num(ws.cell(row=r, column=3), "=C4+C5")
        elif n == 5:
            _num(ws.cell(row=r, column=3), "=ABS(C6-C7)")
        elif n in WHOLE_POUND_BOXES:
            _num(ws.cell(row=r, column=3), b["whole"], POUNDS_FMT)
        else:
            _num(ws.cell(row=r, column=3), b["amount"])
        _text(ws.cell(row=r, column=4), b["source"] or ("Calculated" if n in (3, 5) else ""))


def query_rows(s: Mapping[str, Any], raised_default: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [dict(q) for q in s.get("queries") or []]
    for e in s.get("exceptions") or []:
        amount = e.get("amount_gbp")
        amt = f" (GBP {money(amount, 'exceptions.amount_gbp'):,})" if amount not in (None, "") else ""
        answered = e.get("status") in ("auto_resolved", "approved")
        rows.append({
            "raised": e.get("raised", raised_default), "item": f"{e.get('code', e.get('id', ''))}: {e['title']}{amt}",
            "asked_how": e.get("asked_how", "CloseOS exception queue"),
            "answered": e.get("answered") or ("Resolved (date not recorded)" if answered else None),
            "resolution": "; ".join(str(x) for x in (f"Status: {e.get('status', 'open')}", e.get("evidence"),
                                                      e.get("suggested_action")) if x),
        })
    for f in (s.get("price_audit") or {}).get("findings") or []:
        ev = f"{f['source_file']}:{f['source_line']}" if f.get("source_line") else f["source_file"]
        rows.append({
            "raised": raised_default, "item": f["title"], "asked_how": "Price-list audit (CloseOS)",
            "answered": None,
            "resolution": f"{f['details']} Evidence: {ev}. Gross delta GBP "
                          f"{money(f['delta_gross_gbp'], 'price_audit.delta_gross_gbp')}.",
        })
    return rows


def _w5(ws, s: Mapping[str, Any], label: str, end: date) -> None:
    from openpyxl.styles import Alignment

    q_word = f"Quarter {label.lstrip('Qq')}" if label.upper().startswith("Q") else label
    _style(ws, WIDTHS["W5 Queries"], f"W5 - {q_word} Queries & Resolutions", HEADERS["W5 Queries"])
    raised_default = _uk(s.get("prepared_on") or end)
    for i, q in enumerate(query_rows(s, raised_default), start=1):
        r = i + 3
        ws.cell(row=r, column=1, value=i)
        _text(ws.cell(row=r, column=2), _uk(q.get("raised")))
        _text(ws.cell(row=r, column=3), q.get("item", ""))
        _text(ws.cell(row=r, column=4), q.get("asked_how", ""))
        _text(ws.cell(row=r, column=5), _uk(q.get("answered")) or "Open")
        _text(ws.cell(row=r, column=6), q.get("resolution", "")).alignment = Alignment(wrap_text=True)


def build_working_papers(summary: Mapping[str, Any]):
    """Return an openpyxl Workbook with sheets W0..W5 for the summary's quarter."""
    try:
        from openpyxl import Workbook
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise WorkingPapersError("openpyxl is required for working papers export (pip install openpyxl)") from exc
    label, key, start, end = _period(summary)
    wb = Workbook()
    ws0 = wb.active
    _w0(ws0, summary, label, key, start, end)
    _w1(wb.create_sheet(SHEETS[1]), summary)
    _w2(wb.create_sheet(SHEETS[2]), summary, start, end)
    _w3(wb.create_sheet(SHEETS[3]), summary, start, end)
    _w4(wb.create_sheet(SHEETS[4]), summary, key, start, end)
    _w5(wb.create_sheet(SHEETS[5]), summary, label, end)
    client = (summary.get("client") or {}).get("name", CLIENT["name"])
    wb.properties.creator = str(summary.get("prepared_by", "Tom Harlow, AAT")).split(",")[0]
    wb.properties.title = f"{client} - Working Papers {label} {end:%b %Y}"
    return wb


def default_filename(summary: Mapping[str, Any]) -> str:
    label, _, _, end = _period(summary)
    safe = re.sub(r"[^A-Za-z0-9 _-]", "_", label).strip() or "Q"
    return f"Larkhall Working Papers {safe} {end:%b %Y}.xlsx"


def export_working_papers(summary: Mapping[str, Any], out_path: Path | str) -> Path:
    """Write the workbook. `out_path` may be a directory (default Tom-style filename is used)."""
    out = Path(out_path)
    if out.is_dir():
        out = out / default_filename(summary)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_working_papers(summary).save(out)
    return out


def load_summary(path: Path | str) -> dict[str, Any]:
    """Load a CloseOS summary JSON, parsing any non-integer numbers as Decimal (never float)."""
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_float=Decimal)


if __name__ == "__main__":  # pragma: no cover
    if len(sys.argv) != 3:
        sys.exit("usage: python -m backend.ingest.working_papers_export <summary.json> <out.xlsx|dir>")
    print(export_working_papers(load_summary(sys.argv[1]), sys.argv[2]))
