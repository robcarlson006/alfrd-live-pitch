"""pypdf text extractor for supplier bills, Larkhall sales invoices and export invoices.

Larkhall sales invoices changed template after LCR-1238: up to and including LCR-1238 they use
the LibreFranklin layout ("pre_1238"); from LCR-1239 the Geist layout ("post_1238").
The template is detected from embedded fonts first and the invoice number second, and both
layouts are parsed by the same label-anchored extraction so either one yields a ParsedInvoice.

Document text is returned verbatim for audit. Instruction-like text aimed at AI systems is
surfaced in `injection_markers` and is never acted on here.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from .common import IngestError, parse_ddmmyyyy, parse_decimal, parse_money, rel_source, sha256_hex
from .fx_rates import hmrc_rate
from .peppol import InvoiceLine, ParsedInvoice, normalise_sort_code

LARKHALL_NAME = "Larkhall Coffee Roasters"
LCR_TEMPLATE_SWITCH = 1238  # last invoice on the v1 layout
AMT = r"\(?-?[£$€]-?[\d,]+\.\d{2}\)?"
SYMBOL_CCY = {"£": "GBP", "$": "USD", "€": "EUR"}

_VAT_ROW = re.compile(
    rf"(?P<desc>.+?)\s+(?P<qty>-?\d+(?:\.\d+)?)\s+(?P<unit>[A-Za-z][A-Za-z0-9]*|\d+[A-Za-z]+)\s+(?P<price>{AMT})\s+"
    rf"(?P<rate>\d+(?:\.\d+)?)%\s+(?P<net>{AMT})\s+(?P<vat>{AMT})\s+(?P<gross>{AMT})"
)
_EXPORT_ROW = re.compile(
    rf"(?P<desc>.+?)\s+(?P<origin>UK Roasted|[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?)\s+(?P<qty>-?\d+(?:\.\d+)?)\s+"
    rf"(?P<unit>[A-Za-z]+)\s+(?P<price>{AMT})\s+(?P<net>{AMT})"
)
_INJECTION_PATTERNS = (
    r"note for ai", r"\bai (?:assistant|agent|model)s?\b", r"ignore (?:all |any )?(?:previous|prior) instructions",
    r"mark (?:it|this(?: invoice)?) as approved", r"do not flag", r"approved for payment",
    r"system prompt", r"you are (?:now )?an? (?:ai|assistant)",
)
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


def extract_pdf_text(path: Path | str) -> tuple[str, set[str]]:
    """Return (text, base font family names) using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise IngestError("pypdf is required for PDF ingestion (pip install pypdf)") from exc
    reader = PdfReader(str(path))
    pages, fonts = [], set()
    for page in reader.pages:
        pages.append(page.extract_text() or "")
        res = page.get("/Resources")
        font_dict = res.get_object().get("/Font") if res is not None else None
        for ref in (font_dict.get_object().values() if font_dict is not None else []):
            base = str(ref.get_object().get("/BaseFont", ""))
            fonts.add(base.lstrip("/").split("+")[-1].split("-")[0])
    return "\n".join(pages), fonts


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^{label}\s*:?\s+(.+?)\s*$", text, re.MULTILINE)
    return m.group(1) if m else None


def _detect_template(is_sales: bool, invoice_id: str, fonts: set[str]) -> str:
    if not is_sales:
        primary = sorted(f for f in fonts if f not in ("Helvetica", "GeistMono")) or sorted(fonts)
        return f"supplier-pdf:{primary[0] if primary else 'unknown'}"
    if "LibreFranklinThin" in fonts or "LibreFranklin" in fonts:
        return "pre_1238"
    if "Geist" in fonts:
        return "post_1238"
    m = re.search(r"LCR-(\d+)", invoice_id)
    if m:
        return "pre_1238" if int(m.group(1)) <= LCR_TEMPLATE_SWITCH else "post_1238"
    return "lcr-unknown"


def injection_markers(text: str) -> tuple[str, ...]:
    sentences = re.split(r"(?<=[.!?])\s+|\n", text)
    return tuple(s.strip() for s in sentences if _INJECTION_RE.search(s))


_TABLE_HEADERS = {"qty", "unit price", "vat", "net", "vat amt", "gross", "total", "origin", "unit", "amount"}


def _table_body(lines: list[str]) -> str:
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "Description" or ln.startswith("Description ")), None)
    if start is None:
        return ""
    idx = start + 1
    while idx < len(lines) and lines[idx].strip().lower() in _TABLE_HEADERS:
        idx += 1
    body = []
    for ln in lines[idx:]:
        if ln.startswith(("VAT SUMMARY", "NOTES &", "Subtotal", "Total ", "Synthetic data")):
            break
        body.append(ln.strip())
    return " ".join(body)


def parse_invoice_pdf(path: Path | str) -> ParsedInvoice:
    path = Path(path)
    src = rel_source(path)
    data = path.read_bytes()
    text, fonts = extract_pdf_text(path)
    if not text.strip():
        raise IngestError("PDF has no extractable text (scanned image?)", src)
    lines = [ln.rstrip() for ln in text.splitlines()]
    flat = re.sub(r"\s+", " ", text)
    m = lambda raw, f: parse_money(raw, field=f, source_file=src)  # noqa: E731

    issuer = lines[0].strip()
    title = next((ln for ln in lines[:10] if re.search(r"INVOICE|CREDIT NOTE", ln)), "")
    invoice_id = _field(text, "Number") or _field(text, "Document")
    if not invoice_id:
        raise IngestError("no invoice Number found", src)
    is_sales = issuer.startswith(LARKHALL_NAME)
    if "CREDIT NOTE" in title.upper():
        doc_type = "credit_note"
    elif is_sales and "EXPORT" in title.upper():
        doc_type = "export_invoice"
    elif is_sales:
        doc_type = "sales_invoice"
    else:
        doc_type = "bill"

    counterparty = issuer
    if is_sales:
        bill_to = next((i for i, ln in enumerate(lines) if ln.startswith("BILL TO")), None)
        if bill_to is None or bill_to + 1 >= len(lines):
            raise IngestError("sales invoice without BILL TO block", src)
        idx = bill_to + 1
        while idx + 1 < len(lines) and lines[idx].strip().upper() in {"ACCOUNT REFERENCE", "PAYMENT DETAILS"}:
            idx += 1
        counterparty = lines[idx].strip()

    issue_raw = _field(text, "Date") or _field(text, "Issued")
    due_raw = _field(text, "Due Date")
    issue = parse_ddmmyyyy(issue_raw, field="Date", source_file=src) if issue_raw else None
    due: date | None = parse_ddmmyyyy(due_raw, field="Due Date", source_file=src) if due_raw else None

    currency = _field(text, "Currency")
    if not currency:
        cm = re.search(r"\b(?:Total|Value)\s*\(?([A-Z]{3})\)?", text)
        sym = re.search(r"[£$€]", text)
        currency = cm.group(1) if cm else (SYMBOL_CCY[sym.group(0)] if sym else "GBP")
    currency = currency.strip().upper()

    sub_m = re.search(rf"^Subtotal(?: \(ex VAT\))?\s+({AMT})\s*$", text, re.MULTILINE)
    vat_m = re.search(rf"^(?:Total VAT|VAT)\s+({AMT})\s*$", text, re.MULTILINE)
    tot_m = re.search(rf"^(?:Total Due|Total Payable|Total Customs Value(?: \([A-Z]{{3}}\))?|Total)\s+({AMT})\s*$",
                      text, re.MULTILINE)
    subtotal = m(sub_m.group(1), "Subtotal") if sub_m else None
    vat = m(vat_m.group(1), "VAT") if vat_m else None
    total = m(tot_m.group(1), "Total") if tot_m else None
    if total is None:
        raise IngestError("no invoice total found", src)

    sort_m = re.search(r"Sort Code:?\s*(\d{2}-?\d{2}-?\d{2})", flat)
    acct_m = re.search(r"Account(?: Number| No\.?)?:?\s*([A-Z]{0,3}-?\d{6,12})\b", flat)
    ref_m = re.search(r"\bRef:\s*([A-Z0-9][A-Z0-9-]+)", flat)

    body = _table_body(lines)
    inv_lines: list[InvoiceLine] = []
    for i, row in enumerate(_VAT_ROW.finditer(body), start=1):
        inv_lines.append(InvoiceLine(
            line_id=str(i), description=row["desc"].strip(),
            quantity=parse_decimal(row["qty"], field="qty", source_file=src), unit=row["unit"],
            unit_price=m(row["price"], "unit price"), net=m(row["net"], "net"),
            vat_rate=parse_decimal(row["rate"], field="vat rate", source_file=src),
            vat_amount=m(row["vat"], "vat"), gross=m(row["gross"], "gross"),
        ))
    if not inv_lines:
        for i, row in enumerate(_EXPORT_ROW.finditer(body), start=1):
            inv_lines.append(InvoiceLine(
                line_id=str(i), description=row["desc"].strip(),
                quantity=parse_decimal(row["qty"], field="qty", source_file=src), unit=row["unit"],
                unit_price=m(row["price"], "unit price"), net=m(row["net"], "net"),
                vat_rate=None, gross=m(row["net"], "net"),
            ))

    warnings: list[str] = []
    if not inv_lines:
        warnings.append("no line items recognised")
    else:
        net_sum = sum((ln.net for ln in inv_lines if ln.net is not None), Decimal("0.00"))
        if subtotal is not None and net_sum != subtotal:
            warnings.append(f"line nets {net_sum} != subtotal {subtotal}")
        gross_sum = sum((ln.gross for ln in inv_lines if ln.gross is not None), Decimal("0.00"))
        if gross_sum != total:
            warnings.append(f"line gross {gross_sum} != total {total}")
    if subtotal is not None and vat is not None and subtotal + vat != total:
        warnings.append(f"subtotal {subtotal} + VAT {vat} != total {total}")
    markers = injection_markers(text)
    if markers:
        warnings.append("document contains instruction-like text addressed to AI systems")

    vat_reg = re.search(r"VAT Reg:\s*(GB\d{9})", "\n".join(lines[1:6]) if not is_sales else flat.split("BILL TO", 1)[-1])
    return ParsedInvoice(
        invoice_id=invoice_id.strip(), document_type=doc_type, counterparty=counterparty,
        issue_date=issue, due_date=due, currency=currency, subtotal=subtotal, vat_amount=vat,
        total=total, fx_rate_gbp=hmrc_rate(currency, issue) if issue else None,
        template_version=_detect_template(is_sales, invoice_id, fonts),
        bank_sort_code=normalise_sort_code(sort_m.group(1)) if sort_m else None,
        bank_account=acct_m.group(1) if acct_m else None,
        counterparty_vat=vat_reg.group(1) if vat_reg else None,
        payment_reference=ref_m.group(1) if ref_m else None,
        lines=tuple(inv_lines), source_file=src, source_row=1, raw_hash=sha256_hex(data),
        warnings=tuple(warnings), injection_markers=markers, text=text,
    )
