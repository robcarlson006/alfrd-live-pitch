"""Deterministic bank reconciliation: every bank line is matched to a source
document or a standing rule, or it becomes an exception.

Also derives receivables/payables positions and realised FX used by Pocket FD.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from . import loaders as L
from .money import ZERO, D, q, s, total, usd_to_gbp
from .paths import Q2_DIR, Q3_DIR, rel

INTL_RECEIPT_FEE = Decimal("7.00")


@dataclass
class BankMatch:
    line: L.BankLine
    category: str
    matched: bool
    rule: str
    doc_refs: tuple[str, ...] = ()
    note: str = ""

    def to_dict(self) -> dict:
        b = self.line
        return {
            "id": b.id,
            "date": b.date.isoformat(),
            "type": b.type,
            "description": b.description,
            "amount_gbp": s(b.amount),
            "category": self.category,
            "matched": self.matched,
            "rule": self.rule,
            "doc_refs": list(self.doc_refs),
            "note": self.note,
            "source_file": b.source_file,
            "source_row": b.source_row,
        }


# --------------------------------------------------------------------------- document indexes
@lru_cache(maxsize=None)
def invoice_index() -> dict[str, L.Document]:
    out = {}
    for d in (Q2_DIR, Q3_DIR):
        for inv in L.read_sales_invoices(d):
            out[inv.number] = inv
    return out


@lru_cache(maxsize=None)
def bill_index() -> dict[str, L.Document]:
    out = {}
    for d in (Q2_DIR, Q3_DIR):
        ubl = L.read_ubl(d)
        for b in L.read_bills(d):
            out[b.number] = ubl.get(b.number, b)
    return out


def _is_prior_period(token: str) -> bool:
    """A bill reference dated before the first quarter we hold (e.g. PM-2026-0514, BCI-5390)."""
    m = re.search(r"-(20\d\d)(\d\d)$", token) or re.search(r"-20\d\d-(\d\d)", token)
    if re.search(r"-2026-(\d\d)", token):
        return int(re.search(r"-2026-(\d\d)", token).group(1)) < 6
    prefix = token.rsplit("-", 1)[0]
    nums = [int(n.rsplit("-", 1)[1]) for n in bill_index() if n.rsplit("-", 1)[0] == prefix and n.rsplit("-", 1)[1].isdigit()]
    return bool(nums) and int(token.rsplit("-", 1)[1]) < min(nums)


def booked_gbp(doc: L.Document) -> Decimal:
    """Gross GBP value as booked (USD documents at the HMRC monthly rate)."""
    if doc.currency == "USD":
        rate, _ = L.hmrc_usd_rate(doc.issue_date.year, doc.issue_date.month)
        return usd_to_gbp(doc.total, rate)
    return doc.total


@lru_cache(maxsize=None)
def remittances() -> list[dict]:
    out = []
    folder = Q3_DIR / "remittances"
    for f in sorted(folder.glob("*.pdf")):
        t = L.pdf_text(str(f))
        sent = re.search(r"Total Sent:\s*£([\d,]+\.\d\d)", t)
        invs = re.findall(r"(LCR-\d{4})\n\s*\d\d/\d\d/\d{4}\n\s*£([\d,]+\.\d\d)", t)
        out.append(
            {
                "source_file": rel(f),
                "total_sent": D(sent.group(1)) if sent else None,
                "invoices": [(n, D(a)) for n, a in invs],
                "combined": "COMBINED PAYMENT" in t,
                "text": t,
            }
        )
    return out


# --------------------------------------------------------------------------- matching
_STANDING = [
    (r"STRIPE PAYMENTS", "stripe_payout", "Stripe weekly payout (activity -> payout reconciliation)"),
    (r"TILLPOINT SETTLEMENT", "tillpoint_settlement", "TillPoint Monday settlement (Saturday card takings less 1.75%)"),
    (r"CASH DEPOSIT BRANCH MARKET", "market_cash", "Tuesday cash tin deposit (Saturday market)"),
    (r"SALARY", "payroll_net", "Payloom net pay (payslips)"),
    (r"HMRC PAYE", "paye", "PAYE/NIC due 22nd (Payloom summary)"),
    (r"HMRC VAT", "vat_payment", "VAT return direct debit"),
    (r"ALDERWAY", "loan_repayment", "Alderway loan DD (repayment schedule ABF-2024-08192)"),
    (r"THAMESIDE CARD", "card_settlement", "Credit card statement balance DD"),
    (r"STOCKWELL ARCHES LTD RENT", "rent", "Rent standing order (lease / SA-RENT bills)"),
    (r"HARBOURSIDE INS", "insurance", "Harbourside policy schedule HBI-COM-2026-4418"),
    (r"MONTHLY ACCOUNT FEE|INTL PAY FEE", "bank_charge", "Thameside tariff"),
    (r"M FERNANDES", "director_loan", "Director expense reimbursement (DLA)"),
]


def _match_line(b: L.BankLine, card_status: dict[str, str]) -> BankMatch:
    desc = b.description
    inv_refs = re.findall(r"LCR-\d{4}", desc)
    if b.credit and inv_refs:
        inv = invoice_index().get(inv_refs[0])
        if inv is None:
            if int(inv_refs[0][4:]) < min(int(n[4:]) for n in invoice_index()):
                return BankMatch(b, "customer_receipt_bf", True, "brought-forward debtor (pre-dataset invoice, W7 opening TB)", tuple(inv_refs))
            return BankMatch(b, "customer_receipt", False, "invoice not found", tuple(inv_refs))
        if inv.currency == "USD":
            gross = b.credit + (INTL_RECEIPT_FEE if "LESS 7.00 FEE" in desc else ZERO)
            fx = q(gross - booked_gbp(inv))
            return BankMatch(b, "export_receipt", True, "USD invoice settled in GBP (less £7 fee)", (inv.number,), f"fx_diff={fx}")
        if b.credit == inv.total:
            return BankMatch(b, "customer_receipt", True, "exact invoice amount + reference", (inv.number,))
        return BankMatch(
            b, "customer_receipt", False, "short_payment", (inv.number,), f"invoice {inv.total} paid {b.credit} diff {q(inv.total - b.credit)}"
        )
    if b.credit and "REMITTANCE" in desc:
        for r in remittances():
            if r["total_sent"] == b.credit:
                refs = tuple(n for n, _ in r["invoices"])
                ok = all(invoice_index().get(n) and invoice_index()[n].total == a for n, a in r["invoices"])
                return BankMatch(b, "customer_receipt", ok, "combined remittance advice", refs, r["source_file"])
        return BankMatch(b, "customer_receipt", False, "remittance not found")
    for token in desc.split():
        bill = bill_index().get(token)
        if bill is None:
            if b.debit and re.match(r"^[A-Z]{2,3}-(?:[A-Z]+-)?\d{4}(?:-\d{2,6})?$", token) and _is_prior_period(token):
                return BankMatch(b, "supplier_payment_bf", True, "brought-forward creditor (pre-dataset bill, W7 opening TB)", (token,))
            continue
        if bill.currency == "USD":
            fx = q(booked_gbp(bill) - b.debit)
            return BankMatch(b, "supplier_payment_usd", True, "USD bill paid (bank FX)", (bill.number,), f"fx_diff={fx}")
        if b.debit == bill.total:
            return BankMatch(b, "supplier_payment", True, "exact bill amount + reference", (bill.number,))
        return BankMatch(b, "supplier_payment", False, "amount differs from bill", (bill.number,), f"bill {bill.total} paid {b.debit}")
    if b.type == "DEB":
        st = card_status.get(b.id, "missing_receipt")
        ok = st in ("matched", "no_receipt_required")
        return BankMatch(b, "debit_card", ok, f"debit card: {st}")
    if b.type == "CPT":
        return BankMatch(b, "cash_withdrawal", False, "cash withdrawal: purpose unknown")
    for pat, cat, rule in _STANDING:
        if re.search(pat, desc):
            return BankMatch(b, cat, True, rule)
    return BankMatch(b, "unknown", False, "no document or rule matches")


def match_bank(period_dir: Path, card_status: dict[str, str]) -> list[BankMatch]:
    return [_match_line(b, card_status) for b in L.read_bank(period_dir)]


# --------------------------------------------------------------------------- positions
def _settlements(upto: date) -> dict[str, Decimal]:
    """Invoice number -> GBP settled (incl. £7 intl fee) on or before `upto`."""
    out: dict[str, Decimal] = {}
    for b in L.all_bank_lines():
        if b.date > upto or not b.credit:
            continue
        m = _match_line(b, {})
        if m.category not in ("customer_receipt", "export_receipt"):
            continue
        if m.rule == "combined remittance advice":
            rem = next(r for r in remittances() if r["total_sent"] == b.credit)
            for n, a in rem["invoices"]:
                out[n] = out.get(n, ZERO) + a
        elif m.doc_refs:
            inv = invoice_index()[m.doc_refs[0]]
            amt = booked_gbp(inv) if inv.currency == "USD" else b.credit
            out[inv.number] = out.get(inv.number, ZERO) + amt
    return out


def trade_debtors(at: date) -> tuple[Decimal, list[dict]]:
    paid = _settlements(at)
    open_items = []
    for n, inv in sorted(invoice_index().items()):
        if inv.issue_date > at:
            continue
        due = q(booked_gbp(inv) - paid.get(n, ZERO))
        if due != ZERO:
            open_items.append({"invoice": n, "customer": inv.counterparty, "open_gbp": s(due), "issue_date": inv.issue_date.isoformat()})
    return total(D(i["open_gbp"]) for i in open_items), open_items


def trade_creditors(at: date) -> tuple[Decimal, list[dict]]:
    paid: dict[str, Decimal] = {}
    for b in L.all_bank_lines():
        if b.date > at or not b.debit:
            continue
        m = _match_line(b, {})
        if m.category in ("supplier_payment", "supplier_payment_usd") and m.doc_refs:
            bill = bill_index()[m.doc_refs[0]]
            paid[bill.number] = paid.get(bill.number, ZERO) + booked_gbp(bill)
    open_items = []
    for n, bill in sorted(bill_index().items()):
        if bill.issue_date > at or n.startswith("SA-RENT"):
            continue
        due = q(booked_gbp(bill) - paid.get(n, ZERO))
        if due != ZERO:
            open_items.append({"bill": n, "supplier": bill.counterparty, "open_gbp": s(due), "issue_date": bill.issue_date.isoformat()})
    return total(D(i["open_gbp"]) for i in open_items), open_items


def realised_fx(start: date, end: date) -> tuple[Decimal, list[dict]]:
    """Positive = gain. Receipts: GBP received + fee - booked; payments: booked - GBP paid."""
    items = []
    for b in L.all_bank_lines():
        if not (start <= b.date <= end):
            continue
        m = _match_line(b, {})
        if m.category in ("export_receipt", "supplier_payment_usd"):
            fx = D(m.note.split("=", 1)[1])
            items.append({"bank_id": b.id, "ref": m.doc_refs[0], "fx_gbp": s(fx), "source_file": b.source_file, "source_row": b.source_row})
    return total(D(i["fx_gbp"]) for i in items), items
