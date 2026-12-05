"""Standalone, deterministic loaders for the Larkhall raw files.

These are intentionally self-contained so they can later be swapped for the
shared parsers in ``backend/ingest/`` without touching the engines.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from functools import lru_cache
from pathlib import Path

from .money import D, ZERO
from .paths import FIXTURES, FX_DIR, PACK, rel


# --------------------------------------------------------------------------- utils
def sha(text: str | bytes) -> str:
    if isinstance(text, str):
        text = text.encode()
    return hashlib.sha256(text).hexdigest()[:16]


def dmy(s: str) -> date:
    return datetime.strptime(s.strip(), "%d/%m/%Y").date()


@lru_cache(maxsize=None)
def pdf_text(path: str) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def _grab(pattern: str, text: str, default=None):
    m = re.search(pattern, text)
    return m.group(1).strip() if m else default


# --------------------------------------------------------------------------- bank
@dataclass(frozen=True)
class BankLine:
    id: str
    date: date
    type: str
    description: str
    debit: Decimal
    credit: Decimal
    balance: Decimal
    source_file: str
    source_row: int
    raw_hash: str

    @property
    def amount(self) -> Decimal:
        """Signed: credits positive, debits negative."""
        return self.credit - self.debit


@lru_cache(maxsize=None)
def read_bank_file(path: str) -> tuple[BankLine, ...]:
    raw = Path(path).read_bytes().decode("cp1252")
    rows = list(csv.reader(raw.splitlines()))
    header, data = rows[0], rows[1:]
    out = []
    for i, r in enumerate(data, start=2):  # header is row 1
        rec = dict(zip(header, r))
        d = dmy(rec["Transaction Date"])
        out.append(
            BankLine(
                id=f"lar-bank-{d:%Y%m}-{i - 1:04d}",
                date=d,
                type=rec["Transaction Type"].strip(),
                description=rec["Transaction Description"].strip(),
                debit=D(rec["Debit Amount"]),
                credit=D(rec["Credit Amount"]),
                balance=D(rec["Balance"]),
                source_file=rel(Path(path)),
                source_row=i,
                raw_hash=sha(",".join(r)),
            )
        )
    return tuple(out)


def read_bank(dirpath: Path) -> list[BankLine]:
    out: list[BankLine] = []
    for f in sorted((dirpath / "bank").glob("*.csv")):
        out.extend(read_bank_file(str(f)))
    return out


def all_bank_lines() -> list[BankLine]:
    from .paths import Q2_DIR, Q3_DIR

    return read_bank(Q2_DIR) + read_bank(Q3_DIR)


# --------------------------------------------------------------------------- till
@dataclass(frozen=True)
class TillRow:
    date: date
    category: str
    item: str
    net_sales: Decimal
    event_type: str
    transaction_id: str
    source_file: str
    source_row: int


@lru_cache(maxsize=None)
def read_till_file(path: str) -> tuple[TillRow, ...]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        out = []
        for i, r in enumerate(reader, start=2):
            out.append(
                TillRow(
                    date=dmy(r["Date"]),
                    category=r["Category"].strip(),
                    item=r["Item"].strip(),
                    net_sales=D(r["Net Sales"]),
                    event_type=r["Event Type"].strip(),
                    transaction_id=r["Transaction ID"].strip(),
                    source_file=rel(Path(path)),
                    source_row=i,
                )
            )
    return tuple(out)


def read_till(dirpath: Path) -> list[TillRow]:
    out: list[TillRow] = []
    for f in sorted((dirpath / "till").glob("*.csv")):
        out.extend(read_till_file(str(f)))
    return out


# --------------------------------------------------------------------------- stripe
@dataclass(frozen=True)
class StripeRow:
    id: str
    created: date
    available_on: date
    description: str
    gross: Decimal
    fee: Decimal
    net: Decimal
    category: str
    source_file: str
    source_row: int


@lru_cache(maxsize=None)
def read_stripe_file(path: str) -> tuple[StripeRow, ...]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        out = []
        for i, r in enumerate(csv.DictReader(fh), start=2):
            out.append(
                StripeRow(
                    id=r["balance_transaction_id"],
                    created=datetime.strptime(r["created"][:10], "%Y-%m-%d").date(),
                    available_on=datetime.strptime(r["available_on"][:10], "%Y-%m-%d").date(),
                    description=r["description"],
                    gross=D(r["gross"]),
                    fee=D(r["fee"]),
                    net=D(r["net"]),
                    category=r["reporting_category"],
                    source_file=rel(Path(path)),
                    source_row=i,
                )
            )
    return tuple(out)


def read_stripe_activity(dirpath: Path) -> list[StripeRow]:
    out: list[StripeRow] = []
    for f in sorted((dirpath / "stripe").glob("balance_change_from_activity_*.csv")):
        out.extend(read_stripe_file(str(f)))
    return out


# --------------------------------------------------------------------------- FX
@lru_cache(maxsize=None)
def hmrc_usd_rate(year: int, month: int) -> tuple[Decimal, str]:
    f = FX_DIR / f"monthly_csv_{year:04d}-{month:02d}.csv"
    with open(f, encoding="utf-8-sig") as fh:
        for i, row in enumerate(csv.reader(fh), start=1):
            if len(row) >= 4 and row[2].strip() == "USD":
                return D(row[3]), f"{rel(f)}#row{i}"
    raise KeyError(f"no USD rate in {f}")


# --------------------------------------------------------------------------- documents
@dataclass
class Document:
    """Sales invoice, purchase bill or card receipt parsed from a PDF/XML."""

    kind: str  # sales_invoice | bill | receipt | ubl
    number: str
    counterparty: str
    issue_date: date
    due_date: date | None
    currency: str
    subtotal: Decimal
    vat: Decimal
    total: Decimal
    source_file: str
    raw_hash: str
    fx_rate_on_doc: Decimal | None = None
    card: str | None = None
    template_version: str | None = None
    bank_sort_code: str | None = None
    bank_account: str | None = None
    lines: list[dict] = field(default_factory=list)
    text: str = ""


_LINE_RE = re.compile(
    r"\n(?P<desc>[^\n]+(?:\n[^\n£$\d][^\n£$]*)?)\n\s*(?P<qty>[\d,\.]+)\s*\n?\s*(?P<unit>[^\n£$]*)\n\s*[£$](?P<price>[\d,]+\.\d\d)\n\s*(?P<rate>\d+)%\n\s*[£$](?P<net>[\d,]+\.\d\d)\n\s*[£$](?P<vat>[\d,]+\.\d\d)\n\s*[£$](?P<gross>[\d,]+\.\d\d)"
)


def _doc_lines(text: str) -> list[dict]:
    out = []
    for m in _LINE_RE.finditer(text):
        out.append(
            {
                "description": " ".join(m.group("desc").split()),
                "qty": D(m.group("qty")),
                "unit": m.group("unit").strip(),
                "unit_price": D(m.group("price")),
                "vat_rate": int(m.group("rate")),
                "net": D(m.group("net")),
                "vat": D(m.group("vat")),
                "gross": D(m.group("gross")),
            }
        )
    return out


@lru_cache(maxsize=None)
def parse_sales_invoice(path: str) -> Document:
    t = pdf_text(path)
    number = _grab(r"Number\n\s*(\S+)", t)
    currency = _grab(r"Currency\n\s*(\S+)", t)
    customer = _grab(r"PAYMENT DETAILS\n([^\n]+)", t)
    rate = _grab(r"HMRC monthly reference rate\s+([\d\.]+)", t)
    num = int(number.split("-")[1])
    return Document(
        kind="sales_invoice",
        number=number,
        counterparty=customer,
        issue_date=dmy(_grab(r"\nDate\n\s*(\S+)", t)),
        due_date=dmy(_grab(r"Due Date\n\s*(\S+)", t)),
        currency=currency,
        subtotal=D(_grab(r"Subtotal[^\n]*\n\s*(\S+)", t)),
        vat=D(_grab(r"Total VAT\n\s*(\S+)", t)),
        total=D(_grab(r"Total Due\n\s*(\S+)", t)),
        fx_rate_on_doc=D(rate) if rate else None,
        template_version="post_1238" if num >= 1238 else "pre_1238",
        source_file=rel(Path(path)),
        raw_hash=sha(t),
        lines=_doc_lines(t),
        text=t,
    )


def read_sales_invoices(dirpath: Path) -> list[Document]:
    return [parse_sales_invoice(str(f)) for f in sorted((dirpath / "sales-invoices").glob("LCR-*.pdf"))]


@lru_cache(maxsize=None)
def parse_bill(path: str) -> Document:
    t = pdf_text(path)
    supplier = t.split("\n", 1)[0].strip()
    sort_code = _grab(r"Sort Code\s+(\d\d-\d\d-\d\d)", t)
    account = _grab(r"Account Number:\s*\n?\s*(\d{8})", t)
    return Document(
        kind="bill",
        number=_grab(r"Number\n\s*(\S+)", t),
        counterparty=supplier,
        issue_date=dmy(_grab(r"\nDate\n\s*(\S+)", t)),
        due_date=dmy(_grab(r"Due Date\n\s*(\S+)", t)) if "Due Date" in t else None,
        currency=_grab(r"Currency\n\s*(\S+)", t, "GBP"),
        subtotal=D(_grab(r"Subtotal[^\n]*\n\s*(\S+)", t)),
        vat=D(_grab(r"\nVAT\n\s*(\S+)", t)),
        total=D(_grab(r"Total Payable\n\s*(\S+)", t)),
        bank_sort_code=sort_code,
        bank_account=account,
        source_file=rel(Path(path)),
        raw_hash=sha(t),
        lines=_doc_lines(t),
        text=t,
    )


def read_bills(dirpath: Path) -> list[Document]:
    return [parse_bill(str(f)) for f in sorted((dirpath / "bills").glob("*.pdf"))]


@lru_cache(maxsize=None)
def parse_receipt_pdf(path: str) -> Document:
    t = pdf_text(path)
    return Document(
        kind="receipt",
        number=_grab(r"Number\n\s*(\S+)", t),
        counterparty=t.split("\n", 1)[0].strip(),
        issue_date=dmy(_grab(r"\nDate\n\s*(\S+)", t)),
        due_date=None,
        currency="GBP",
        subtotal=D(_grab(r"\nNet\n\s*(\S+)", t)),
        vat=D(_grab(r"\nVAT\n\s*(\S+)", t)),
        total=D(_grab(r"\nPaid\n\s*(\S+)", t)),
        card=_grab(r"Paid By\n\s*Card ending (\d{4})", t),
        source_file=rel(Path(path)),
        raw_hash=sha(t),
        text=t,
    )


@lru_cache(maxsize=None)
def receipt_image_fixture() -> dict:
    return json.loads((FIXTURES / "receipt_images.json").read_text())


def read_receipts(dirpath: Path, include_this_week: bool = False) -> list[Document]:
    """All card receipts available for a period: PDFs plus transcribed photos."""
    out = [parse_receipt_pdf(str(f)) for f in sorted((dirpath / "receipts").glob("receipt_*.pdf"))]
    prefix = rel(dirpath / "receipts") + "/"
    for r in receipt_image_fixture()["receipts"]:
        is_tw = r["channel"] == "this_week_whatsapp"
        if is_tw and not include_this_week:
            continue
        if not is_tw and not r["source_file"].startswith(prefix):
            continue
        out.append(
            Document(
                kind="receipt",
                number=r["ref"] or Path(r["source_file"]).stem,
                counterparty=r["merchant"],
                issue_date=dmy(r["date"]),
                due_date=None,
                currency="GBP",
                subtotal=D(r["net"]),
                vat=D(r["vat"]),
                total=D(r["total"]),
                card=r["card"],
                source_file=r["source_file"],
                raw_hash=sha(json.dumps(r, sort_keys=True)),
                template_version=r["channel"],
            )
        )
    return out


# --------------------------------------------------------------------------- card statements
@dataclass(frozen=True)
class CardLine:
    id: str
    card: str
    date: date
    merchant: str
    amount: Decimal
    source_file: str
    source_row: int
    channel: str  # credit_card | debit_card


_CARD_RE = re.compile(r"(\d\d/\d\d/\d{4})\s*\n?\s*([A-Z][A-Z0-9 &\-\.\']+?)\s*\n?\s*(-?£[\d,]+\.\d\d)")


@lru_cache(maxsize=None)
def parse_card_statement(path: str) -> tuple[CardLine, ...]:
    t = pdf_text(path)
    card = _grab(r"Card Ending\n\s*(\d{4})", t)
    body = t.split("Merchant / Description", 1)[1].split("NOTES", 1)[0]
    out = []
    for n, m in enumerate(_CARD_RE.finditer(body), start=1):
        merchant = m.group(2).strip()
        if merchant.startswith("DIRECT DEBIT PAYMENT"):
            continue
        d = dmy(m.group(1))
        out.append(
            CardLine(
                id=f"lar-card{card}-{Path(path).stem[-10:]}-{n:03d}",
                card=card,
                date=d,
                merchant=merchant,
                amount=D(m.group(3).replace("£", "")),
                source_file=rel(Path(path)),
                source_row=n,
                channel="credit_card",
            )
        )
    return tuple(out)


def read_card_lines(dirpath: Path) -> list[CardLine]:
    """Credit-card statement lines plus debit-card (CARD 1234) lines from the bank feed."""
    out: list[CardLine] = []
    for f in sorted((dirpath / "card").glob("*.pdf")):
        out.extend(parse_card_statement(str(f)))
    for b in read_bank(dirpath):
        if b.type == "DEB":
            m = re.match(r"CARD (\d{4}) (.+)", b.description)
            card, merchant = (m.group(1), m.group(2)) if m else ("1234", b.description)
            out.append(
                CardLine(
                    id=b.id,
                    card=card,
                    date=b.date,
                    merchant=merchant,
                    amount=b.debit,
                    source_file=b.source_file,
                    source_row=b.source_row,
                    channel="debit_card",
                )
            )
    return out


# --------------------------------------------------------------------------- Peppol UBL
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}


@lru_cache(maxsize=None)
def parse_ubl(path: str) -> Document:
    raw = Path(path).read_bytes()
    root = ET.fromstring(raw)

    def tx(xpath: str, node=root):
        el = node.find(xpath, NS)
        return el.text.strip() if el is not None and el.text else None

    lines = []
    for ln in root.findall("cac:InvoiceLine", NS):
        lines.append(
            {
                "description": tx("cac:Item/cbc:Name", ln),
                "qty": D(tx("cbc:InvoicedQuantity", ln)),
                "unit": "kg",
                "unit_price": D(tx("cac:Price/cbc:PriceAmount", ln)),
                "net": D(tx("cbc:LineExtensionAmount", ln)),
                "vat_category": tx("cac:Item/cac:ClassifiedTaxCategory/cbc:ID", ln),
            }
        )
    supplier_email = tx("cac:AccountingSupplierParty/cac:Party/cac:Contact/cbc:ElectronicMail")
    return Document(
        kind="ubl",
        number=tx("cbc:ID"),
        counterparty=tx("cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name"),
        issue_date=datetime.strptime(tx("cbc:IssueDate"), "%Y-%m-%d").date(),
        due_date=datetime.strptime(tx("cbc:DueDate"), "%Y-%m-%d").date() if tx("cbc:DueDate") else None,
        currency=tx("cbc:DocumentCurrencyCode"),
        subtotal=D(tx("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount")),
        vat=D(tx("cac:TaxTotal/cbc:TaxAmount")),
        total=D(tx("cac:LegalMonetaryTotal/cbc:PayableAmount")),
        bank_sort_code=tx("cac:PaymentMeans/cac:PayeeFinancialAccount/cac:FinancialInstitutionBranch/cbc:ID"),
        bank_account=tx("cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID"),
        template_version="peppol_ubl",
        source_file=rel(Path(path)),
        raw_hash=sha(raw),
        lines=lines,
        text=supplier_email or "",
    )


def read_ubl(dirpath: Path) -> dict[str, Document]:
    return {d.number: d for d in (parse_ubl(str(f)) for f in sorted((dirpath / "bills" / "e-invoices").glob("*.xml")))}


# --------------------------------------------------------------------------- email
@dataclass
class EmailRecord:
    message_id: str
    timestamp: str
    sender_email: str
    sender_domain: str
    subject: str
    body_text: str
    mentions_bank_change: bool
    extracted_sort_code: str | None
    extracted_account: str | None
    source_file: str
    raw_hash: str


@lru_cache(maxsize=None)
def parse_email(path: str) -> EmailRecord:
    raw = Path(path).read_bytes()
    msg: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)
    body = msg.get_body(preferencelist=("plain",))
    text = body.get_content() if body is not None else ""
    sender = msg["From"].addresses[0].addr_spec.lower() if msg["From"] else ""
    sort_code = _grab(r"Sort Code:\s*(\d\d-\d\d-\d\d)", text)
    account = _grab(r"Account Number:\s*(\d{6,8})", text)
    low = (str(msg["Subject"]) + " " + text).lower()
    return EmailRecord(
        message_id=str(msg["Message-ID"] or ""),
        timestamp=str(msg["Date"] or ""),
        sender_email=sender,
        sender_domain=sender.split("@")[-1],
        subject=str(msg["Subject"] or ""),
        body_text=text,
        mentions_bank_change=bool(sort_code or account) and ("bank" in low and ("update" in low or "change" in low or "new" in low)),
        extracted_sort_code=sort_code,
        extracted_account=account,
        source_file=rel(Path(path)),
        raw_hash=sha(raw),
    )


def read_emails(dirpath: Path) -> list[EmailRecord]:
    return [parse_email(str(f)) for f in sorted((dirpath / "email").glob("*.eml"))]


# --------------------------------------------------------------------------- whatsapp
_WA_RE = re.compile(r"^\[(\d\d/\d\d/\d{4}), (\d\d:\d\d:\d\d)\] ([^:]+): (.*)$")


def read_whatsapp(chat_path: Path) -> list[dict]:
    out = []
    for i, line in enumerate(chat_path.read_text(encoding="utf-8").splitlines(), start=1):
        m = _WA_RE.match(line.replace("\u200e", ""))
        if not m:
            continue
        text = m.group(4)
        att = _grab(r"<attached: ([^>]+)>", text)
        mtype = "text"
        if att:
            mtype = "audio" if att.endswith(".opus") else "image"
        out.append(
            {
                "id": f"wa-{i:04d}",
                "timestamp": datetime.strptime(f"{m.group(1)} {m.group(2)}", "%d/%m/%Y %H:%M:%S").isoformat(),
                "sender": m.group(3),
                "message_type": mtype,
                "text_or_transcript": text,
                "attachment_file": att,
                "source_file": rel(chat_path),
                "source_row": i,
            }
        )
    return out


# --------------------------------------------------------------------------- spreadsheet
@lru_cache(maxsize=None)
def market_tab_cash(xlsx_path: str) -> dict[date, tuple[Decimal, int]]:
    """Maya's Market tab: Saturday -> (cash tin total, sheet row)."""
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, data_only=True, read_only=True)
    ws = wb["Market"]
    out = {}
    for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if row and isinstance(row[0], str) and re.match(r"\d\d/\d\d/\d{4}$", row[0]) and row[2] is not None:
            out[dmy(row[0])] = (D(str(row[2])), i)
    return out


def pack_path(source_file: str) -> Path:
    return PACK / source_file


ZERO = ZERO  # re-export for convenience
