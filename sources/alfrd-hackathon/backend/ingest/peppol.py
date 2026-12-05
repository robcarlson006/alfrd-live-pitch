"""Peppol BIS Billing 3.0 (UBL 2.1 Invoice / CreditNote) XML parser."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from .common import IngestError, RecordMixin, parse_decimal, parse_money, rel_source, sha256_hex
from .fx_rates import hmrc_rate

NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}
ROOTS = {
    "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice": ("invoice", "InvoiceLine", "InvoicedQuantity"),
    "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote": ("credit_note", "CreditNoteLine", "CreditedQuantity"),
}
_SORT_RE = re.compile(r"^\D*(\d{2})\D?(\d{2})\D?(\d{2})\D*$")


def normalise_sort_code(raw: str | None) -> str | None:
    if not raw:
        return None
    m = _SORT_RE.match(raw.strip())
    return "-".join(m.groups()) if m else raw.strip()


@dataclass(frozen=True)
class InvoiceLine(RecordMixin):
    line_id: str
    description: str
    quantity: Decimal | None
    unit: str | None
    unit_price: Decimal | None
    net: Decimal | None
    vat_rate: Decimal | None
    vat_category: str | None = None
    vat_amount: Decimal | None = None
    gross: Decimal | None = None


@dataclass(frozen=True)
class ParsedInvoice(RecordMixin):
    invoice_id: str
    document_type: str  # invoice | credit_note | sales_invoice | bill | export_invoice ...
    counterparty: str
    issue_date: date | None
    due_date: date | None
    currency: str
    subtotal: Decimal | None
    vat_amount: Decimal | None
    total: Decimal | None
    fx_rate_gbp: Decimal | None  # HMRC currency units per £1 for the issue month
    template_version: str
    bank_sort_code: str | None
    bank_account: str | None
    counterparty_vat: str | None
    payment_reference: str | None
    lines: tuple[InvoiceLine, ...]
    source_file: str
    source_row: int
    raw_hash: str
    warnings: tuple[str, ...] = field(default_factory=tuple)
    injection_markers: tuple[str, ...] = field(default_factory=tuple)
    text: str | None = None


def _t(el: ET.Element | None, path: str) -> str | None:
    if el is None:
        return None
    found = el.find(path, NS)
    return found.text.strip() if found is not None and found.text else None


def _iso(raw: str | None, src: str, fld: str) -> date | None:
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError as exc:
        raise IngestError(f"{fld}: bad date {raw!r}", src) from exc


def parse_peppol_xml(path: Path | str) -> ParsedInvoice:
    path = Path(path)
    src = rel_source(path)
    data = path.read_bytes()
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise IngestError("DTD/entity declarations are not allowed in UBL input", src)
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise IngestError(f"malformed XML: {exc}", src) from exc
    if root.tag not in ROOTS:
        raise IngestError(f"not a UBL Invoice/CreditNote root: {root.tag}", src)
    doc_type, line_tag, qty_tag = ROOTS[root.tag]
    customization = _t(root, "cbc:CustomizationID") or ""
    warnings: list[str] = []
    if "peppol.eu:2017:poacc:billing:3.0" not in customization:
        warnings.append(f"CustomizationID is not Peppol BIS 3.0: {customization!r}")

    m = lambda el, p, f: parse_money(_t(el, p), field=f, source_file=src)  # noqa: E731
    invoice_id = _t(root, "cbc:ID")
    if not invoice_id:
        raise IngestError("missing cbc:ID", src)
    supplier = root.find("cac:AccountingSupplierParty/cac:Party", NS)
    counterparty = _t(supplier, "cac:PartyLegalEntity/cbc:RegistrationName") or _t(supplier, "cac:PartyName/cbc:Name")
    if not counterparty:
        raise IngestError("missing supplier name", src)
    pm = root.find("cac:PaymentMeans", NS)
    totals = root.find("cac:LegalMonetaryTotal", NS)
    currency = (_t(root, "cbc:DocumentCurrencyCode") or "").upper()
    if not currency:
        raise IngestError("missing DocumentCurrencyCode", src)

    lines = []
    for ln in root.findall(f"cac:{line_tag}", NS):
        qty_el = ln.find(f"cbc:{qty_tag}", NS)
        lines.append(InvoiceLine(
            line_id=_t(ln, "cbc:ID") or "",
            description=_t(ln, "cac:Item/cbc:Name") or "",
            quantity=parse_decimal(qty_el.text if qty_el is not None else None, field="quantity", source_file=src),
            unit=qty_el.get("unitCode") if qty_el is not None else None,
            unit_price=parse_decimal(_t(ln, "cac:Price/cbc:PriceAmount"), field="PriceAmount", source_file=src),
            net=m(ln, "cbc:LineExtensionAmount", "LineExtensionAmount"),
            vat_rate=parse_decimal(_t(ln, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"), field="Percent", source_file=src),
            vat_category=_t(ln, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),
        ))
    line_total = m(totals, "cbc:LineExtensionAmount", "LineExtensionAmount")
    if lines and line_total is not None and all(ln.net is not None for ln in lines):
        s = sum((ln.net for ln in lines), Decimal("0.00"))  # type: ignore[misc]
        if s != line_total:
            warnings.append(f"line nets {s} != LineExtensionAmount {line_total}")
    subtotal = m(totals, "cbc:TaxExclusiveAmount", "TaxExclusiveAmount")
    tax_amounts = [el for el in root.findall("cac:TaxTotal/cbc:TaxAmount", NS)]
    vat_el = next((el for el in tax_amounts if (el.get("currencyID") or currency).upper() == currency), None)
    if tax_amounts and vat_el is None:
        warnings.append(f"no TaxTotal/TaxAmount in document currency {currency}")
    vat = parse_money(vat_el.text if vat_el is not None else None, field="TaxAmount", source_file=src)
    payable = m(totals, "cbc:PayableAmount", "PayableAmount")
    total = payable if payable is not None else m(totals, "cbc:TaxInclusiveAmount", "TaxInclusiveAmount")
    if subtotal is not None and vat is not None and total is not None:
        incl = m(totals, "cbc:TaxInclusiveAmount", "TaxInclusiveAmount")
        if incl is not None and subtotal + vat != incl:
            warnings.append(f"TaxExclusive {subtotal} + TaxAmount {vat} != TaxInclusive {incl}")
    issue = _iso(_t(root, "cbc:IssueDate"), src, "IssueDate")
    return ParsedInvoice(
        invoice_id=invoice_id, document_type=doc_type, counterparty=counterparty,
        issue_date=issue, due_date=_iso(_t(root, "cbc:DueDate"), src, "DueDate"), currency=currency,
        subtotal=subtotal, vat_amount=vat, total=total,
        fx_rate_gbp=hmrc_rate(currency, issue) if issue else None,
        template_version="peppol_ubl",
        bank_sort_code=normalise_sort_code(_t(pm, "cac:PayeeFinancialAccount/cac:FinancialInstitutionBranch/cbc:ID")),
        bank_account=_t(pm, "cac:PayeeFinancialAccount/cbc:ID"),
        counterparty_vat=_t(supplier, "cac:PartyTaxScheme/cbc:CompanyID"),
        payment_reference=_t(pm, "cbc:PaymentID"),
        lines=tuple(lines), source_file=src, source_row=1, raw_hash=sha256_hex(data),
        warnings=tuple(warnings),
    )
