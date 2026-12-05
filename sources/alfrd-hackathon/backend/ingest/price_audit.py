"""Price-list variance auditor: Q3 Bluebell & Pressmark bills vs the agreed H2 2026 price lists.

Agreed unit prices, VAT treatment and validity window are parsed from the supplier price-list PDFs
with pypdf. Every Q3 bill (PDF, plus Peppol UBL e-invoice where one exists) is checked line by line;
each finding cites the bill `source_file` + `source_line` and the price-list `source_file` + line.
All money is decimal.Decimal (ROUND_HALF_UP); no float or LLM touches a number.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Callable, Iterable

from .common import IngestError, RecordMixin, pack_root, parse_money, rel_source, sha256_hex
from .pdf_invoice import extract_pdf_text, parse_invoice_pdf
from .peppol import InvoiceLine, ParsedInvoice, parse_peppol_xml

TWO_DP = Decimal("0.01")
Q3_START, Q3_END = date(2026, 9, 1), date(2026, 11, 30)
ACTOR = "devin.price_audit"
PRICE_LIST_FILES = {
    "bluebell": "Bluebell_Price_List_2026_H2.pdf",
    "pressmark": "Pressmark_Price_List_2026_H2.pdf",
}
BILL_GLOBS = {"bluebell": "bluebell_coffee_imports_*.pdf", "pressmark": "pressmark_packaging_*.pdf"}
SEVERITY = {"price_variance": "HIGH", "vat_rate_mismatch": "HIGH", "einvoice_mismatch": "HIGH",
            "unlisted_item": "MEDIUM", "outside_validity": "MEDIUM", "arithmetic": "MEDIUM"}

_ITEM_RE = re.compile(r"^(?P<code>[A-Z]{2}-[A-Z0-9]+(?:-[A-Z0-9]+)+)\s+(?P<desc>.+?)\s+(?P<price>£[\d,]+\.\d{2})\s*$")
_WINDOW_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\s+to\s+(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", re.IGNORECASE)
_STOP = {"per", "printed", "and", "the", "of", "-"}


def _q(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PriceListItem(RecordMixin):
    code: str
    description: str
    unit_price: Decimal
    basis: str | None  # e.g. "per kg", "per 1,000"
    source_file: str
    source_line: int
    line_text: str


@dataclass(frozen=True)
class PriceList(RecordMixin):
    supplier: str
    supplier_key: str
    issued: date | None
    valid_from: date
    valid_to: date
    vat_rate: Decimal
    items: tuple[PriceListItem, ...]
    source_file: str
    raw_hash: str


@dataclass(frozen=True)
class PriceFinding(RecordMixin):
    id: str
    code: str
    severity: str
    supplier: str
    invoice_id: str
    issue_date: date | None
    source_file: str
    source_line: int | None
    line_text: str
    description: str
    quantity: Decimal | None
    claimed: Decimal | None
    verified: Decimal | None
    delta_net_gbp: Decimal
    delta_vat_gbp: Decimal
    delta_gross_gbp: Decimal
    price_list_code: str | None
    price_list_file: str | None
    price_list_line: int | None
    title: str
    details: str

    def to_security_alert(self) -> dict[str, Any]:
        """SPEC.md `SecurityAlert` shape (category `price_variance`, status `review`)."""
        evidence = f"{self.source_file}:{self.source_line}" if self.source_line else self.source_file
        return {
            "id": self.id, "severity": self.severity, "category": "price_variance", "title": self.title,
            "source_file": self.source_file, "status": "review",
            "details": f"{self.details} Evidence: {evidence} \"{self.line_text}\"",
            "comparison": {"claimed": _s(self.claimed), "verified": _s(self.verified)},
        }


@dataclass(frozen=True)
class AuditedDocument(RecordMixin):
    supplier: str
    invoice_id: str
    issue_date: date | None
    document_kind: str  # "pdf" | "peppol_ubl"
    source_file: str
    raw_hash: str
    lines_checked: int
    total: Decimal | None
    finding_ids: tuple[str, ...]


@dataclass(frozen=True)
class PriceAuditReport(RecordMixin):
    period: str
    price_lists: tuple[PriceList, ...]
    documents: tuple[AuditedDocument, ...]
    findings: tuple[PriceFinding, ...]
    total_overcharge_net_gbp: Decimal
    total_overcharge_vat_gbp: Decimal
    total_overcharge_gross_gbp: Decimal
    audit_events: tuple[dict[str, Any], ...]

    def security_alerts(self) -> list[dict[str, Any]]:
        return [f.to_security_alert() for f in self.findings]

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)


def _pct(rate: Decimal) -> str:
    return f"{rate.quantize(Decimal(1))}" if rate == rate.to_integral_value() else f"{rate.normalize():f}"


def _s(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _parse_long_date(day: str, month: str, year: str, src: str) -> date:
    try:
        return datetime.strptime(f"{day} {month.title()} {year}", "%d %B %Y").date()
    except ValueError as exc:
        raise IngestError(f"unrecognised date {day} {month} {year}", src) from exc


def _tokens(text: str) -> tuple[set[str], str | None]:
    """Core description tokens (parenthetical removed) and the normalised pricing basis."""
    paren = re.findall(r"\(([^)]*)\)", text)
    basis = None
    for p in paren:
        m = re.search(r"per\s+([\w,]+)", p, re.IGNORECASE)
        if m:
            basis = f"per {m.group(1).lower()}"
    core = re.sub(r"\([^)]*\)", " ", text).lower()
    toks = {t for t in re.findall(r"[a-z0-9]+", core) if t not in _STOP}
    return toks, basis


def parse_price_list(path: Path | str, supplier_key: str | None = None) -> PriceList:
    path = Path(path)
    src = rel_source(path)
    text, _ = extract_pdf_text(path)
    if not text.strip():
        raise IngestError("price list has no extractable text", src)
    lines = text.splitlines()
    flat = re.sub(r"\s+", " ", text)
    supplier = lines[0].strip()
    issued_m = re.search(r"^Date\s+(\d{2}/\d{2}/\d{4})\s*$", text, re.MULTILINE)
    issued = datetime.strptime(issued_m.group(1), "%d/%m/%Y").date() if issued_m else None
    win = _WINDOW_RE.search(flat)
    if not win:
        raise IngestError("price list validity window not found", src)
    valid_from = _parse_long_date(*win.group(1, 2, 3), src)
    valid_to = _parse_long_date(*win.group(4, 5, 6), src)
    if re.search(r"zero-rated|0% (?:UK )?VAT", flat, re.IGNORECASE):
        vat_rate = Decimal("0")
    else:
        vm = re.search(r"VAT at (\d+(?:\.\d+)?)%", flat)
        if not vm:
            raise IngestError("price list VAT treatment not found", src)
        vat_rate = Decimal(vm.group(1))
    items = []
    idx = 0
    while idx < len(lines):
        ln = lines[idx].strip()
        m = _ITEM_RE.match(ln)
        used_lines = 1
        row_text = ln
        if not m and idx + 2 < len(lines):
            candidate = f"{ln} {lines[idx + 1].strip()} {lines[idx + 2].strip()}"
            m = _ITEM_RE.match(candidate)
            if m:
                used_lines = 3
                row_text = candidate
        if m:
            n = idx + 1
            price = parse_money(m["price"], field="agreed price", source_file=src, source_row=n)
            assert price is not None
            items.append(PriceListItem(code=m["code"], description=m["desc"].strip(), unit_price=price,
                                       basis=_tokens(m["desc"])[1], source_file=src, source_line=n,
                                       line_text=row_text))
        idx += used_lines
    if not items:
        raise IngestError("no price-list rows found", src)
    key = supplier_key or supplier.split()[0].lower()
    return PriceList(supplier=supplier, supplier_key=key, issued=issued, valid_from=valid_from, valid_to=valid_to,
                     vat_rate=vat_rate, items=tuple(items), source_file=src, raw_hash=sha256_hex(path.read_bytes()))


def match_item(price_list: PriceList, description: str) -> PriceListItem | None:
    """Unique price-list item whose core tokens are all present in the bill description."""
    bill_toks, bill_basis = _tokens(description)
    scored = []
    for item in price_list.items:
        item_toks, item_basis = _tokens(item.description)
        if item_toks and item_toks <= bill_toks and (bill_basis is None or item_basis in (None, bill_basis)):
            scored.append((len(item_toks), item))
    if not scored:
        return None
    scored.sort(key=lambda s: s[0], reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def _locate(raw_lines: list[str], needle: str, start: int = 0) -> tuple[int | None, str]:
    if not needle:
        return None, ""
    for i in range(start, len(raw_lines)):
        line = raw_lines[i].strip()
        if needle in line:
            if "%" not in line and "£" not in line and i + 1 < len(raw_lines):
                nxt = raw_lines[i + 1].strip()
                if nxt.startswith("£") and needle.startswith("Total"):
                    return i + 1, f"{line} {nxt}"
                return i + 1, " ".join(ln.strip() for ln in raw_lines[i : min(i + 8, len(raw_lines))])
            return i + 1, line
    for i in range(start, len(raw_lines) - 1):
        line = raw_lines[i].strip()
        if needle in f"{line} {raw_lines[i + 1].strip()}":
            return i + 1, " ".join(ln.strip() for ln in raw_lines[i : min(i + 9, len(raw_lines))])
    return None, ""


def _doc_lines(path: Path, kind: str) -> list[str]:
    if kind == "pdf":
        return extract_pdf_text(path)[0].splitlines()
    return path.read_text(encoding="utf-8").splitlines()


class _Ids:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"PRICE-{self.n:03d}"


def _audit_line(ids: _Ids, pl: PriceList, inv: ParsedInvoice, ln: InvoiceLine, kind: str,
                raw: list[str]) -> list[PriceFinding]:
    src = inv.source_file
    line_no, line_text = _locate(raw, ln.description)
    if kind == "peppol_ubl" and line_no is not None:
        # point at the price element of the same InvoiceLine for exact evidence
        p_no, p_text = _locate(raw, "PriceAmount", line_no)
        line_no, line_text = (p_no, p_text) if p_no else (line_no, line_text)
    qty = ln.quantity or Decimal("0")
    base = dict(supplier=pl.supplier, invoice_id=inv.invoice_id, issue_date=inv.issue_date, source_file=src,
                source_line=line_no, line_text=line_text, description=ln.description, quantity=ln.quantity)
    out: list[PriceFinding] = []

    def add(code: str, title: str, details: str, claimed, verified, d_net, d_vat, item=None):
        out.append(PriceFinding(
            id=ids.next(), code=code, severity=SEVERITY[code], claimed=claimed, verified=verified,
            delta_net_gbp=_q(d_net), delta_vat_gbp=_q(d_vat), delta_gross_gbp=_q(d_net + d_vat),
            price_list_code=item.code if item else None, price_list_file=pl.source_file if item else None,
            price_list_line=item.source_line if item else None, title=title, details=details, **base))

    if ln.unit_price is not None and ln.net is not None and _q(qty * ln.unit_price) != ln.net:
        add("arithmetic", f"{inv.invoice_id}: line net does not equal qty x unit price",
            f"{qty} x £{ln.unit_price} = £{_q(qty * ln.unit_price)} but line net is £{ln.net}.",
            ln.net, _q(qty * ln.unit_price), ln.net - _q(qty * ln.unit_price), Decimal("0"))

    item = match_item(pl, ln.description)
    if item is None:
        add("unlisted_item", f"{inv.invoice_id}: item not on agreed {pl.supplier} H2 price list",
            f"\"{ln.description}\" has no matching row in {pl.source_file}.", ln.unit_price, None,
            Decimal("0"), Decimal("0"))
        return out

    if inv.issue_date and not (pl.valid_from <= inv.issue_date <= pl.valid_to):
        add("outside_validity", f"{inv.invoice_id}: dated outside agreed price window",
            f"Issue date {inv.issue_date.isoformat()} outside {pl.valid_from.isoformat()}..{pl.valid_to.isoformat()}.",
            None, None, Decimal("0"), Decimal("0"), item)

    if ln.unit_price is not None and ln.unit_price != item.unit_price:
        diff = ln.unit_price - item.unit_price
        d_net = qty * diff
        d_vat = d_net * pl.vat_rate / Decimal("100")
        verb = "Overcharge" if diff > 0 else "Undercharge"
        add("price_variance",
            f"{inv.invoice_id}: {verb} £{diff.copy_abs()}/unit vs agreed {item.code} £{item.unit_price}",
            f"{verb} on {qty} x \"{ln.description}\": billed £{ln.unit_price}, agreed £{item.unit_price} "
            f"({pl.source_file}:{item.source_line}). Net delta £{_q(d_net)}, VAT delta £{_q(d_vat)}.",
            ln.unit_price, item.unit_price, d_net, d_vat, item)

    if ln.vat_rate is not None and ln.vat_rate != pl.vat_rate:
        net = ln.net if ln.net is not None else _q(qty * (ln.unit_price or Decimal("0")))
        d_vat = net * (ln.vat_rate - pl.vat_rate) / Decimal("100")
        add("vat_rate_mismatch",
            f"{inv.invoice_id}: VAT charged at {_pct(ln.vat_rate)}% vs agreed {_pct(pl.vat_rate)}%",
            f"Price list {pl.source_file} states {_pct(pl.vat_rate)}% VAT for {item.code}; bill applies "
            f"{_pct(ln.vat_rate)}% on net £{net}. VAT delta £{_q(d_vat)}.",
            ln.vat_amount if ln.vat_amount is not None else _q(net * ln.vat_rate / Decimal("100")),
            _q(net * pl.vat_rate / Decimal("100")), Decimal("0"), d_vat, item)
    return out


def _audit_event(f: PriceFinding, now: datetime) -> dict[str, Any]:
    return {"event_id": f"evt-{f.id.lower()}", "timestamp": now.isoformat(), "actor": ACTOR,
            "action": f"price_audit.{f.code}", "target_id": f.invoice_id,
            "rule_or_confidence": f"deterministic:{f.code}:{f.price_list_code or 'n/a'}",
            "delta_gbp": str(f.delta_gross_gbp), "note": f"{f.source_file}:{f.source_line} {f.title}"}


def q3_bill_documents(client_dir: Path, supplier_key: str) -> list[tuple[Path, str]]:
    """(path, kind) for every Bluebell/Pressmark bill PDF and Peppol XML issued in Q3."""
    docs: list[tuple[Path, str]] = []
    for p in sorted((client_dir / "bills").glob(BILL_GLOBS[supplier_key])):
        docs.append((p, "pdf"))
    if supplier_key == "bluebell":
        for p in sorted((client_dir / "bills" / "e-invoices").glob("BCI-*.xml")):
            docs.append((p, "peppol_ubl"))
    return docs


def _overcharges(findings: Iterable[PriceFinding]) -> list[PriceFinding]:
    """Positive price/VAT findings. A charge repeated on an invoice's PDF and Peppol copies counts once;
    repeated lines within one document each count (per charge: max occurrences in any single document)."""
    per_doc: dict[tuple, dict[str, int]] = {}
    counted: dict[tuple, int] = {}
    out = []
    for f in findings:
        if f.code not in ("price_variance", "vat_rate_mismatch") or f.delta_gross_gbp <= 0:
            continue
        key = (f.supplier, f.invoice_id, f.code, f.price_list_code, f.quantity, f.claimed, f.verified)
        docs = per_doc.setdefault(key, {})
        docs[f.source_file] = docs.get(f.source_file, 0) + 1
        if docs[f.source_file] > counted.get(key, 0):
            counted[key] = docs[f.source_file]
            out.append(f)
    return out


def audit_price_lists(client_dir: Path | str | None = None, *, start: date = Q3_START, end: date = Q3_END,
                      clock: Callable[[], datetime] | None = None) -> PriceAuditReport:
    client = Path(client_dir) if client_dir else pack_root() / "clients" / "larkhall"
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    ids = _Ids()
    price_lists, documents, findings = [], [], []
    for key, fname in PRICE_LIST_FILES.items():
        pl = parse_price_list(client / "price-lists" / fname, key)
        price_lists.append(pl)
        parsed: dict[str, dict[str, tuple[ParsedInvoice, list[str]]]] = {}
        for path, kind in q3_bill_documents(client, key):
            inv = parse_invoice_pdf(path) if kind == "pdf" else parse_peppol_xml(path)
            if inv.issue_date is None or not (start <= inv.issue_date <= end):
                continue
            raw = _doc_lines(path, kind)
            parsed.setdefault(inv.invoice_id, {})[kind] = (inv, raw)
            doc_findings = []
            for ln in inv.lines:
                doc_findings.extend(_audit_line(ids, pl, inv, ln, kind, raw))
            findings.extend(doc_findings)
            documents.append(AuditedDocument(
                supplier=pl.supplier, invoice_id=inv.invoice_id, issue_date=inv.issue_date, document_kind=kind,
                source_file=inv.source_file, raw_hash=inv.raw_hash, lines_checked=len(inv.lines), total=inv.total,
                finding_ids=tuple(f.id for f in doc_findings)))
        for inv_id, kinds in sorted(parsed.items()):
            if "pdf" not in kinds or "peppol_ubl" not in kinds:
                continue
            (pdf, raw), (xml, _) = kinds["pdf"], kinds["peppol_ubl"]
            if pdf.total == xml.total:
                continue
            line_no, line_text = _locate(raw, "Total Payable")
            if line_no is None:
                line_no, line_text = _locate(raw, "Total")
            d_vat = (pdf.vat_amount or Decimal("0")) - (xml.vat_amount or Decimal("0"))
            d_net = (pdf.total or Decimal("0")) - (xml.total or Decimal("0")) - d_vat
            f = PriceFinding(
                id=ids.next(), code="einvoice_mismatch", severity=SEVERITY["einvoice_mismatch"],
                supplier=pl.supplier, invoice_id=inv_id, issue_date=pdf.issue_date, source_file=pdf.source_file,
                source_line=line_no, line_text=line_text, description="PDF copy vs Peppol UBL e-invoice total",
                quantity=None, claimed=pdf.total, verified=xml.total, delta_net_gbp=_q(d_net), delta_vat_gbp=_q(d_vat),
                delta_gross_gbp=_q(d_net + d_vat), price_list_code=None, price_list_file=None, price_list_line=None,
                title=f"{inv_id}: PDF total £{pdf.total} != Peppol e-invoice total £{xml.total}",
                details=f"PDF {pdf.source_file} totals £{pdf.total} (VAT £{pdf.vat_amount}); verified Peppol UBL "
                        f"{xml.source_file} totals £{xml.total} (VAT £{xml.vat_amount}). Treat the e-invoice amount "
                        f"as the verified liability and check any payment already made against it.")
            findings.append(f)
            for i, d in enumerate(documents):
                if d.invoice_id == inv_id and d.document_kind == "pdf" and d.source_file == pdf.source_file:
                    documents[i] = replace(d, finding_ids=d.finding_ids + (f.id,))
    over = _overcharges(findings)
    return PriceAuditReport(
        period=f"{start.isoformat()}..{end.isoformat()}", price_lists=tuple(price_lists),
        documents=tuple(documents), findings=tuple(findings),
        total_overcharge_net_gbp=_q(sum((f.delta_net_gbp for f in over), Decimal("0"))),
        total_overcharge_vat_gbp=_q(sum((f.delta_vat_gbp for f in over), Decimal("0"))),
        total_overcharge_gross_gbp=_q(sum((f.delta_gross_gbp for f in over), Decimal("0"))),
        audit_events=tuple(_audit_event(f, now) for f in findings),
    )


def findings_as_queries(findings: Iterable[PriceFinding], raised: str) -> list[dict[str, Any]]:
    """Shape findings as working-paper queries (W5) for the exporter."""
    return [{"raised": raised, "item": f.title, "asked_how": "Price-list audit (CloseOS)", "answered": None,
             "resolution": f"{f.details} Evidence: {f.source_file}:{f.source_line}."} for f in findings]


if __name__ == "__main__":  # pragma: no cover
    print(audit_price_lists().to_json())
