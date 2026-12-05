"""Deterministic Close Engine: 9-box UK VAT return with line-item provenance.

All arithmetic is decimal.Decimal (ROUND_HALF_UP). No LLM touches a number.
Calibrated against Tom's Q2 (Jun-Aug 2026) return 26A2 to the exact penny.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from . import loaders as L
from .money import ZERO, D, q, s, total, usd_to_gbp, vat_fraction, whole_pounds
from .paths import Q2_DIR, Q3_DIR, rel

# --------------------------------------------------------------------------- UK VAT rule labels
R_BEANS = "VFOOD7720"  # roasted coffee beans zero-rated
R_HOT = "VFOOD4220"  # hot drinks standard-rated (1/6 fraction)
R_EXPORT = "VAT Notice 703"  # zero-rated direct export, HMRC monthly FX
R_STD_SALES = "VAT 20% standard-rated (equipment rental / consumables)"
R_GREEN = "VAT Notice 701/14 zero-rated green coffee"
R_INPUT_STD = "Input VAT 20% reclaimable (VATA 1994 s.24-26)"
R_CAPEX = "CapEx: capitalised equipment, input VAT reclaimable"
R_ZERO_PURCH = "Zero-rated purchase (0% VAT)"
R_INTL_FREIGHT = "VAT Notice 744B zero-rated international freight"
R_RENT = "Exempt rent, no option to tax (VATA 1994 Sch 9 Grp 1)"
R_FIN = "Exempt financial services (VATA 1994 Sch 9 Grp 5)"
R_INS = "Exempt insurance + IPT (IPT never reclaimable)"
R_PITCH = "Market pitch fee, no VAT charged"
R_NO_RECEIPT = "Missing VAT receipt: input VAT disallowed (K&K checklist item 12)"
R_DLA = "Director expense claim via DLA, valid VAT receipt"

PERSONAL_MERCHANTS = ("STREAMBOX", "BARBELL")
MARKET_PITCH = "BRIXTON MARKET PITCH"
CAPEX_THRESHOLD = Decimal("1000.00")


@dataclass(frozen=True)
class Period:
    name: str
    period_key: str
    start: date
    end: date
    dir: Path

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end


PERIODS = {
    "Q2": Period("Q2", "26A2", date(2026, 6, 1), date(2026, 8, 31), Q2_DIR),
    "Q3": Period("Q3", "26A3", date(2026, 9, 1), date(2026, 11, 30), Q3_DIR),
}

BOX_LABELS = {
    1: "VAT due on sales and other outputs",
    2: "VAT due on acquisitions from EU member states",
    3: "Total VAT due (Box 1 + Box 2)",
    4: "VAT reclaimed on purchases and other inputs",
    5: "Net VAT to pay to HMRC (Box 3 - Box 4)",
    6: "Total value of sales excluding VAT",
    7: "Total value of purchases excluding VAT",
    8: "Total value of goods supplied to EU excluding VAT",
    9: "Total value of acquisitions from EU excluding VAT",
}


# --------------------------------------------------------------------------- evidence lines
@dataclass
class Line:
    """One provenance line. side='sales' feeds Boxes 1/6, side='purchases' feeds Boxes 4/7."""

    id: str
    side: str
    date: date
    counterparty: str
    channel: str
    net: Decimal
    vat: Decimal
    vat_rate: str
    uk_rule: str
    source_file: str
    source_row: int | None
    snippet: str
    receipt_image: str | None = None
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "date": self.date.isoformat(),
            "counterparty": self.counterparty,
            "channel": self.channel,
            "net_gbp": s(self.net),
            "vat_gbp": s(self.vat),
            "vat_rate": self.vat_rate,
            "uk_rule": self.uk_rule,
            "source_file": self.source_file,
            "source_row": self.source_row,
            "snippet": self.snippet,
            "receipt_image": self.receipt_image,
        }


@dataclass
class CloseResult:
    period: Period
    lines: list[Line]
    boxes: dict[int, Decimal]
    exact_boxes: dict[int, Decimal]
    card_matches: list[dict]
    market_weeks: list[dict]
    fees: dict[str, Decimal]
    quarantined: list[str] = field(default_factory=list)

    def box_lines(self, box: int) -> list[Line]:
        if box == 1:
            return [l for l in self.lines if l.side == "sales" and l.vat != ZERO]
        if box == 6:
            return [l for l in self.lines if l.side == "sales"]
        if box == 4:
            return [l for l in self.lines if l.side == "purchases" and l.vat != ZERO]
        if box == 7:
            return [l for l in self.lines if l.side == "purchases"]
        if box == 3:
            return self.box_lines(1)
        if box == 5:
            return self.box_lines(1) + self.box_lines(4)
        return []

    def vat_return_json(self) -> dict:
        b = self.boxes
        return {
            "periodKey": self.period.period_key,
            "vatDueSales": s(b[1]),
            "vatDueAcquisitions": s(b[2]),
            "totalVatDue": s(b[3]),
            "vatReclaimedCurrPeriod": s(b[4]),
            "netVatDue": s(b[5]),
            "totalValueSalesExVAT": str(b[6]),
            "totalValuePurchasesExVAT": str(b[7]),
            "totalValueGoodsSuppliedExVAT": str(b[8]),
            "totalAcquisitionsExVAT": str(b[9]),
        }


# --------------------------------------------------------------------------- helpers
def _first_after(lines, sat: date, days: int, pred):
    for b in sorted(lines, key=lambda x: (x.date, x.source_file, x.source_row)):
        if sat < b.date <= sat + timedelta(days=days) and pred(b):
            return b
    return None


def _norm(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", name.upper())


# --------------------------------------------------------------------------- sales
def _sales_invoice_lines(p: Period) -> list[Line]:
    out = []
    for inv in L.read_sales_invoices(p.dir):
        if not p.contains(inv.issue_date):
            continue
        if inv.currency == "USD":
            rate, rate_src = L.hmrc_usd_rate(inv.issue_date.year, inv.issue_date.month)
            net = usd_to_gbp(inv.subtotal, rate)
            out.append(
                Line(
                    id=f"sale-{inv.number}",
                    side="sales",
                    date=inv.issue_date,
                    counterparty=inv.counterparty,
                    channel="export_invoice",
                    net=net,
                    vat=ZERO,
                    vat_rate="0%",
                    uk_rule=R_EXPORT,
                    source_file=inv.source_file,
                    source_row=None,
                    snippet=f"{inv.number} USD {inv.subtotal} / HMRC {rate} ({rate_src}) = GBP {net}",
                )
            )
            continue
        zero_net = total(l["net"] for l in inv.lines if l["vat_rate"] == 0)
        std_net = total(l["net"] for l in inv.lines if l["vat_rate"] == 20)
        rule = R_BEANS if inv.vat == ZERO else f"{R_BEANS} + {R_STD_SALES}"
        out.append(
            Line(
                id=f"sale-{inv.number}",
                side="sales",
                date=inv.issue_date,
                counterparty=inv.counterparty,
                channel="wholesale_invoice",
                net=inv.subtotal,
                vat=inv.vat,
                vat_rate="mixed" if (inv.vat and zero_net) else ("20%" if inv.vat else "0%"),
                uk_rule=rule,
                source_file=inv.source_file,
                source_row=None,
                snippet=f"{inv.number} ({inv.template_version}) 0% net {zero_net} | 20% net {std_net} VAT {inv.vat}",
            )
        )
    return out


def _stripe_lines(p: Period) -> tuple[list[Line], Decimal]:
    out, fees = [], ZERO
    for r in L.read_stripe_activity(p.dir):
        if not p.contains(r.created):
            continue
        fees += r.fee
        out.append(
            Line(
                id=f"stripe-{r.id}",
                side="sales",
                date=r.created,
                counterparty="Stripe online customer",
                channel=f"stripe_{r.category}",
                net=r.gross,
                vat=ZERO,
                vat_rate="0%",
                uk_rule=R_BEANS,
                source_file=r.source_file,
                source_row=r.source_row,
                snippet=r.description[:90],
            )
        )
    return out, q(fees)


def _market_lines(p: Period) -> tuple[list[Line], list[dict], Decimal]:
    """Tom's weekly method: per Saturday split banked cash by the card HD:CB mix,
    VAT = 1/6 of the week's hot-drink gross."""
    till = [t for t in L.read_till(p.dir) if t.event_type == "Payment" and p.contains(t.date)]
    bank = L.all_bank_lines()
    xlsx = next((p.dir / "spreadsheet").glob("*.xlsx"), None) if (p.dir / "spreadsheet").exists() else None
    tab = L.market_tab_cash(str(xlsx)) if xlsx else {}
    lines, weeks, till_fees = [], [], ZERO
    for sat in sorted({t.date for t in till}):
        rows = [t for t in till if t.date == sat]
        hd = total(t.net_sales for t in rows if t.category == "Hot Drinks")
        cb = total(t.net_sales for t in rows if t.category == "Coffee Beans")
        dep = _first_after(bank, sat, 7, lambda b: b.type == "DEP" and "CASH DEPOSIT" in b.description)
        if dep is not None:
            cash, cash_src, cash_row = dep.credit, dep.source_file, dep.source_row
        elif sat in tab:
            cash, cash_row = tab[sat]
            cash_src = rel(xlsx) + "#Market"
        else:
            cash, cash_src, cash_row = ZERO, "", None
        settle = _first_after(bank, sat, 5, lambda b: "TILLPOINT SETTLEMENT" in b.description)
        card_total = hd + cb
        fee = q(card_total - settle.credit) if settle else ZERO
        till_fees += fee
        cash_hd = q(cash * hd / card_total) if card_total else ZERO
        gross_hd = hd + cash_hd
        vat = vat_fraction(gross_hd)
        beans = cb + cash - cash_hd
        src, row0 = rows[0].source_file, rows[0].source_row
        lines.append(
            Line(
                id=f"market-{sat:%Y%m%d}-hd",
                side="sales",
                date=sat,
                counterparty="Brixton Saturday Market (hot drinks)",
                channel="market_stall",
                net=gross_hd - vat,
                vat=vat,
                vat_rate="20%",
                uk_rule=R_HOT,
                source_file=src,
                source_row=row0,
                snippet=f"card HD {hd} + cash share {cash_hd} (cash {cash} x {hd}/{card_total}) = gross {gross_hd}; VAT 1/6 = {vat}; cash from {cash_src} row {cash_row}",
            )
        )
        lines.append(
            Line(
                id=f"market-{sat:%Y%m%d}-cb",
                side="sales",
                date=sat,
                counterparty="Brixton Saturday Market (coffee beans)",
                channel="market_stall",
                net=beans,
                vat=ZERO,
                vat_rate="0%",
                uk_rule=R_BEANS,
                source_file=src,
                source_row=row0,
                snippet=f"card beans {cb} + cash residual {cash - cash_hd}",
            )
        )
        weeks.append(
            {
                "saturday": sat.isoformat(),
                "card_hot_drinks": s(hd),
                "card_beans": s(cb),
                "cash": s(cash),
                "cash_source": cash_src,
                "cash_source_row": cash_row,
                "cash_from_spreadsheet": dep is None,
                "hot_drinks_gross": s(gross_hd),
                "vat": s(vat),
                "tillpoint_settlement": s(settle.credit) if settle else None,
                "tillpoint_fee": s(fee),
            }
        )
    return lines, weeks, q(till_fees)


# --------------------------------------------------------------------------- purchases
def _bill_rule(doc: L.Document, net_gbp: Decimal) -> str:
    name = doc.counterparty.upper()
    if doc.vat > ZERO:
        if "BREWLINE" in name and net_gbp >= CAPEX_THRESHOLD:
            return R_CAPEX
        return R_INPUT_STD
    if any(k in name for k in ("COFFEE IMPORT", "GREEN COFFEE", "COFFEE TRADERS")):
        return R_GREEN
    if "-EXP-" in doc.number:
        return R_INTL_FREIGHT
    return R_ZERO_PURCH


def _bill_lines(p: Period, quarantined: set[str]) -> tuple[list[Line], list[dict]]:
    ubl = L.read_ubl(p.dir)
    out, issues = [], []
    for b in L.read_bills(p.dir):
        if not p.contains(b.issue_date):
            continue
        if b.number.startswith("SA-RENT"):
            continue  # rent is posted from the standing order; the bill is corroboration
        if b.number in quarantined:
            continue
        doc, src, note = b, b.source_file, ""
        if b.number in ubl:
            x = ubl[b.number]
            if (x.vat, x.subtotal, x.total) != (b.vat, b.subtotal, b.total):
                issues.append({"number": b.number, "pdf": b, "xml": x})
                note = f" | PDF shows VAT {b.vat}, Peppol XML {x.vat}: XML is the legal invoice"
            doc, src = x, x.source_file
        if doc.currency == "USD":
            rate, rate_src = L.hmrc_usd_rate(doc.issue_date.year, doc.issue_date.month)
            net = usd_to_gbp(doc.subtotal, rate)
            snippet = f"{doc.number} USD {doc.subtotal} / HMRC {rate} ({rate_src}) = GBP {net}"
        else:
            net = doc.subtotal
            snippet = f"{doc.number} net {doc.subtotal} VAT {doc.vat} total {doc.total}"
        rule = _bill_rule(doc, net)
        out.append(
            Line(
                id=f"bill-{doc.number}",
                side="purchases",
                date=doc.issue_date,
                counterparty=b.counterparty,
                channel="peppol_ubl" if doc.kind == "ubl" else "supplier_bill",
                net=net,
                vat=doc.vat,
                vat_rate="20%" if doc.vat else "0%",
                uk_rule=rule,
                source_file=src,
                source_row=None,
                snippet=snippet + note,
                tags=("capex",) if rule == R_CAPEX else (),
            )
        )
    return out, issues


def _card_lines(p: Period, include_this_week: bool) -> tuple[list[Line], list[dict]]:
    receipts = L.read_receipts(p.dir, include_this_week=include_this_week)
    pool = {}
    for r in receipts:
        pool.setdefault((r.card, r.issue_date, r.total), []).append(r)
    out, matches = [], []
    for c in sorted(L.read_card_lines(p.dir), key=lambda x: (x.date, x.source_file, x.source_row)):
        if not p.contains(c.date) or c.amount <= ZERO:
            continue
        key = (c.card, c.date, c.amount)
        cands = pool.get(key) or []
        rec = cands.pop(0) if cands else None
        status, tags = "matched", ()
        if any(k in c.merchant for k in PERSONAL_MERCHANTS):
            status = "personal"
        elif MARKET_PITCH in c.merchant:
            status = "no_receipt_required"
        elif rec is None:
            status = "missing_receipt"
        matches.append(
            {
                "card_line_id": c.id,
                "card": c.card,
                "date": c.date.isoformat(),
                "merchant": c.merchant,
                "amount_gbp": s(c.amount),
                "channel": c.channel,
                "status": status,
                "receipt_file": rec.source_file if rec else None,
                "receipt_ref": rec.number if rec else None,
                "receipt_channel": rec.template_version if rec else None,
                "source_file": c.source_file,
                "source_row": c.source_row,
            }
        )
        if status == "personal":
            continue  # non-business: excluded from VAT return, flagged to DLA
        if status == "matched":
            net, vat = rec.subtotal, rec.vat
            rule = R_INPUT_STD if vat else R_ZERO_PURCH
            snippet = f"{c.merchant} {c.amount} matched receipt {rec.number}: net {net} VAT {vat}"
            img = rec.source_file
        elif status == "no_receipt_required":
            net, vat, rule, img = c.amount, ZERO, R_PITCH, None
            snippet = f"{c.merchant} {c.amount}"
        else:
            net, vat, rule, img = c.amount, ZERO, R_NO_RECEIPT, None
            snippet = f"{c.merchant} {c.amount}: no receipt found, VAT not reclaimed"
            tags = ("missing_receipt",)
        out.append(
            Line(
                id=f"card-{c.id}",
                side="purchases",
                date=c.date,
                counterparty=c.merchant.title(),
                channel=c.channel,
                net=net,
                vat=vat,
                vat_rate="20%" if vat else "0%",
                uk_rule=rule,
                source_file=c.source_file,
                source_row=c.source_row,
                snippet=snippet,
                receipt_image=img,
                tags=tags,
            )
        )
    return out, matches


def _director_claim_lines(p: Period) -> list[Line]:
    out = []
    for c in L.receipt_image_fixture()["director_expense_claims"]:
        d = L.dmy(c["date"])
        if not p.contains(d):
            continue
        out.append(
            Line(
                id=f"dla-{d:%Y%m%d}-{_norm(c['merchant'])[:12]}",
                side="purchases",
                date=d,
                counterparty=c["merchant"],
                channel="director_expense_claim",
                net=D(c["net"]),
                vat=D(c["vat"]),
                vat_rate="20%",
                uk_rule=R_DLA,
                source_file=c["source_file"],
                source_row=None,
                snippet=f"{c['description']} paid by {c['paid_by']}; corroborated by {c['corroboration']}",
                receipt_image=c["source_file"],
            )
        )
    return out


def _bank_cost_lines(p: Period) -> tuple[list[Line], Decimal]:
    out, bank_fees = [], ZERO
    for b in L.read_bank(p.dir):
        if not p.contains(b.date):
            continue
        desc = b.description
        if b.type == "SO" and "STOCKWELL ARCHES" in desc and "RENT" in desc:
            out.append(_bank_line(b, b.debit, R_RENT, "rent"))
        elif "HARBOURSIDE" in desc and b.debit:
            out.append(_bank_line(b, b.debit, R_INS, "insurance"))
        elif b.type == "CHG":
            bank_fees += b.debit
            out.append(_bank_line(b, b.debit, R_FIN, "bank_charge"))
        elif "LESS 7.00 FEE" in desc:
            fee = Decimal("7.00")
            bank_fees += fee
            out.append(_bank_line(b, fee, R_FIN, "intl_receipt_fee"))
    return out, q(bank_fees)


def _bank_line(b: L.BankLine, amount: Decimal, rule: str, channel: str) -> Line:
    return Line(
        id=f"bank-{b.id}",
        side="purchases",
        date=b.date,
        counterparty=b.description,
        channel=channel,
        net=amount,
        vat=ZERO,
        vat_rate="exempt",
        uk_rule=rule,
        source_file=b.source_file,
        source_row=b.source_row,
        snippet=f"{b.type} {b.description} {b.debit or b.credit}",
    )


def _fee_line(p: Period, key: str, amount: Decimal, label: str, source: str) -> Line:
    return Line(
        id=f"fee-{key}-{p.name}",
        side="purchases",
        date=p.end,
        counterparty=label,
        channel="platform_fee",
        net=amount,
        vat=ZERO,
        vat_rate="exempt",
        uk_rule=R_FIN,
        source_file=source,
        source_row=None,
        snippet=f"{label} total {amount} for {p.name}",
    )


# --------------------------------------------------------------------------- main entry
def compute_close(
    period: str = "Q3",
    include_this_week: bool = False,
    quarantined: frozenset[str] = frozenset(),
) -> CloseResult:
    return _compute_close(period, include_this_week, frozenset(quarantined))


@lru_cache(maxsize=32)
def _compute_close(period: str, include_this_week: bool, quarantined: frozenset[str]) -> CloseResult:
    p = PERIODS[period]
    lines: list[Line] = []
    lines += _sales_invoice_lines(p)
    stripe, stripe_fees = _stripe_lines(p)
    lines += stripe
    market, weeks, till_fees = _market_lines(p)
    lines += market
    bills, _issues = _bill_lines(p, set(quarantined))
    lines += bills
    cards, matches = _card_lines(p, include_this_week)
    lines += cards
    lines += _director_claim_lines(p)
    bank_costs, bank_fees = _bank_cost_lines(p)
    lines += bank_costs
    lines.append(_fee_line(p, "stripe", stripe_fees, "Stripe processing fees", rel(p.dir / "stripe")))
    lines.append(_fee_line(p, "tillpoint", till_fees, "TillPoint card fees (takings - settlement)", rel(p.dir / "till")))

    sales = [l for l in lines if l.side == "sales"]
    purch = [l for l in lines if l.side == "purchases"]
    exact = {
        1: total(l.vat for l in sales),
        2: ZERO,
        4: total(l.vat for l in purch),
        6: total(l.net for l in sales),
        7: total(l.net for l in purch),
        8: ZERO,
        9: ZERO,
    }
    exact[3] = q(exact[1] + exact[2])
    exact[5] = q(exact[3] - exact[4])
    boxes = dict(exact)
    for b in (6, 7, 8, 9):
        boxes[b] = whole_pounds(exact[b])
    return CloseResult(
        period=p,
        lines=lines,
        boxes=boxes,
        exact_boxes=exact,
        card_matches=matches,
        market_weeks=weeks,
        fees={"stripe": stripe_fees, "tillpoint": till_fees, "bank": bank_fees},
        quarantined=sorted(quarantined),
    )


def bill_einvoice_mismatches(period: str = "Q3") -> list[dict]:
    p = PERIODS[period]
    _lines, issues = _bill_lines(p, set())
    return issues


def q2_calibration() -> dict:
    import json

    from .paths import HMRC_Q2_RETURN

    target = json.loads(HMRC_Q2_RETURN.read_text())
    computed = compute_close("Q2").vat_return_json()
    fields = [
        "vatDueSales",
        "vatDueAcquisitions",
        "totalVatDue",
        "vatReclaimedCurrPeriod",
        "netVatDue",
        "totalValueSalesExVAT",
        "totalValuePurchasesExVAT",
    ]

    def norm(v):
        return str(D(str(v)).quantize(Decimal("0.01")))

    diffs = {f: {"expected": str(target.get(f)), "computed": computed[f]} for f in fields if norm(target.get(f)) != norm(computed[f])}
    return {
        "period_key": "26A2",
        "expected_net_vat": norm(target["netVatDue"]),
        "computed_net_vat": computed["netVatDue"],
        "exact_match": not diffs,
        "computed": computed,
        "differences": diffs,
        "target_file": rel(HMRC_Q2_RETURN),
    }


# =========================================================================== exception queue
@dataclass
class ExceptionItem:
    id: str
    code: str
    title: str
    amount_gbp: Decimal
    status: str  # open | auto_resolved | approved | flagged
    evidence: list[dict]
    suggested_action: str
    category: str
    source: str  # tom_query_list | engine | trust_shield
    vat_at_stake_gbp: Decimal = ZERO
    client_chase: bool = False
    resolution: str | None = None
    target_ref: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "title": self.title,
            "amount_gbp": s(self.amount_gbp),
            "status": self.status,
            "evidence": self.evidence,
            "suggested_action": self.suggested_action,
            "category": self.category,
            "source": self.source,
            "vat_at_stake_gbp": s(self.vat_at_stake_gbp),
            "client_chase": self.client_chase,
            "resolution": self.resolution,
            "target_ref": self.target_ref,
        }


TOM_QUERY_EMAIL = "email/2026-11-27_1415_tom_query_list_q3.eml"
_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}


def parse_tom_queries() -> dict:
    """Tom's numbered Q3 query list, parsed from his email (the firm's open items)."""
    e = L.parse_email(str(Q3_DIR / TOM_QUERY_EMAIL))
    body = e.body_text
    out = {"source_file": e.source_file, "items": []}
    m1 = re.search(r"1\.\s*GBP ([\d,\.]+) cash withdrawal on (\d+) (\w+) \(([^)]+)\)", body)
    if m1:
        out["items"].append({"no": "Q1", "kind": "cash_withdrawal", "amount": D(m1.group(1)),
                             "date": date(2026, _MONTHS[m1.group(3).lower()], int(m1.group(2))), "hint": m1.group(4)})
    m2 = re.search(r"2\.\s*GBP ([\d,\.]+) online debit card payment on (\d+) (\w+) \(([^)]+)\)", body)
    if m2:
        out["items"].append({"no": "Q2", "kind": "unknown_card_payment", "amount": D(m2.group(1)),
                             "date": date(2026, _MONTHS[m2.group(3).lower()], int(m2.group(2))), "hint": m2.group(4)})
    for i, m in enumerate(re.finditer(r"(\d\d/\d\d/\d{4}):\s*([A-Z][A-Z &\.']+?)\s*\(£([\d,\.]+), card ending (\d{4})\)", body), 1):
        out["items"].append({"no": f"Q3-{i}", "kind": "missing_receipt", "amount": D(m.group(3)),
                             "date": L.dmy(m.group(1)), "hint": m.group(2).strip(), "card": m.group(4)})
    return out


def _ev(source_file, source_row=None, snippet="", **extra) -> dict:
    d = {"source_file": source_file, "source_row": source_row, "snippet": snippet}
    d.update(extra)
    return d


def build_exceptions(include_this_week: bool = False, released: frozenset[str] = frozenset()) -> list[ExceptionItem]:
    """Deterministic Q3 exception queue (before any human decision)."""
    from . import reconcile as R
    from . import trust_shield as T
    from .resolver import this_week_signals

    p = PERIODS["Q3"]
    quarantined = T.quarantined_refs(p.dir) - set(released)
    res = compute_close("Q3", include_this_week, quarantined)
    signals = this_week_signals() if include_this_week else {}
    cards = res.card_matches
    bank = L.read_bank(p.dir)
    status_by_id = {m["card_line_id"]: m["status"] for m in cards}
    matches = R.match_bank(p.dir, status_by_id)
    out: list[ExceptionItem] = []
    tom = parse_tom_queries()
    tom_card_ids: set[str] = set()

    for it in tom["items"]:
        ev_q = _ev(tom["source_file"], None, f"Tom query {it['no']}: {it['hint']} £{it['amount']}")
        if it["kind"] == "cash_withdrawal":
            b = next(x for x in bank if x.type == "CPT" and x.debit == it["amount"] and x.date == it["date"])
            ex = ExceptionItem(
                id="EXC-Q1", code="TOM-Q1", title=f"£{it['amount']} ATM cash withdrawal {it['date']:%d %b} ({it['hint']}): purpose unknown",
                amount_gbp=it["amount"], status="open",
                evidence=[_ev(b.source_file, b.source_row, f"{b.type} {b.description} {b.debit}"), ev_q],
                suggested_action="Ask Maya what the cash was for; if stall float, reclassify to 1210 Cash Float (no VAT).",
                category="cash", source="tom_query_list", client_chase=True, target_ref=b.id,
            )
            sig = signals.get("cash_float")
            if sig:
                ex.status = "auto_resolved"
                ex.client_chase = False
                ex.resolution = "Reclassified to 1210 Cash Float and Petty Cash (market stall change tin). Balance-sheet transfer, 0% VAT, no P&L impact."
                ex.evidence.append(sig["evidence"])
            out.append(ex)
        elif it["kind"] == "unknown_card_payment":
            b = next(x for x in bank if x.debit == it["amount"] and x.date == it["date"])
            tom_card_ids.add(b.id)
            ex = ExceptionItem(
                id="EXC-Q2", code="TOM-Q2", title=f"£{it['amount']} {it['hint']} debit card payment {it['date']:%d %b}: unrecognised, no receipt",
                amount_gbp=it["amount"], status="open",
                evidence=[_ev(b.source_file, b.source_row, f"{b.type} {b.description} {b.debit}"), ev_q],
                suggested_action="Chase Maya for order email/receipt; if still unknown at filing, post to suspense with no VAT reclaim.",
                category="missing_receipt", source="tom_query_list", vat_at_stake_gbp=vat_fraction(it["amount"]),
                client_chase=True, target_ref=b.id,
            )
            sig = signals.get("q2_reply")
            if sig:
                ex.evidence.append(sig["evidence"])
                ex.resolution = "Client replied she does not recognise it (still open)."
            out.append(ex)
        else:
            m = next(c for c in cards if c["date"] == it["date"].isoformat() and c["amount_gbp"] == s(it["amount"]) and c["card"] == it["card"])
            tom_card_ids.add(m["card_line_id"])
            ex = ExceptionItem(
                id=f"EXC-{it['no']}", code="TOM-Q3", title=f"Missing receipt: {it['hint'].title()} £{it['amount']} ({it['date']:%d/%m}, card {it['card']})",
                amount_gbp=it["amount"], status="open",
                evidence=[_ev(m["source_file"], m["source_row"], f"{m['merchant']} {m['amount_gbp']}"), ev_q],
                suggested_action="Chase receipt photo; until received, input VAT is disallowed (checklist item 12).",
                category="missing_receipt", source="tom_query_list", vat_at_stake_gbp=vat_fraction(it["amount"]),
                client_chase=True, target_ref=m["card_line_id"],
            )
            if m["status"] == "matched":
                ex.status = "auto_resolved"
                ex.client_chase = False
                ex.resolution = f"Receipt received ({m['receipt_channel']}): VAT reclaimed in Box 4."
                ex.evidence.append(_ev(m["receipt_file"], None, "receipt photo", receipt_image=m["receipt_file"]))
            out.append(ex)

    # ---- engine findings beyond Tom's list
    n = 0
    for m in cards:
        if m["status"] != "missing_receipt" or m["card_line_id"] in tom_card_ids:
            continue
        n += 1
        amt = D(m["amount_gbp"])
        out.append(ExceptionItem(
            id=f"EXC-MR-{n:02d}", code="MISSING_RECEIPT",
            title=f"Missing receipt (not on Tom's list): {m['merchant'].title()} £{m['amount_gbp']} ({m['date'][8:10]}/{m['date'][5:7]}, card {m['card']})",
            amount_gbp=amt, status="open",
            evidence=[_ev(m["source_file"], m["source_row"], f"{m['merchant']} {m['amount_gbp']}")],
            suggested_action="Add to client chase; input VAT disallowed until a valid receipt is held.",
            category="missing_receipt", source="engine", vat_at_stake_gbp=vat_fraction(amt), client_chase=True,
            target_ref=m["card_line_id"],
        ))
    personal: dict[str, list[dict]] = {}
    for m in cards:
        if m["status"] == "personal":
            personal.setdefault(m["merchant"], []).append(m)
    for merchant, ms in sorted(personal.items()):
        amt = total(D(x["amount_gbp"]) for x in ms)
        out.append(ExceptionItem(
            id=f"EXC-PS-{_norm(merchant)[:10]}", code="PERSONAL_SPEND",
            title=f"Personal spend on business card: {merchant.title()} x{len(ms)} = £{s(amt)}",
            amount_gbp=amt, status="open",
            evidence=[_ev(x["source_file"], x["source_row"], f"{x['date']} {x['merchant']} {x['amount_gbp']}") for x in ms],
            suggested_action="Exclude from VAT and P&L; debit 2320 Director's Loan Account. Confirm with Maya.",
            category="personal", source="engine", client_chase=True,
        ))
    invs = sorted(int(i.number[4:]) for i in L.read_sales_invoices(p.dir))
    for gap in sorted(set(range(invs[0], invs[-1] + 1)) - set(invs)):
        out.append(ExceptionItem(
            id=f"EXC-GAP-LCR-{gap}", code="INVOICE_GAP", title=f"Sales invoice sequence gap: LCR-{gap} missing (template switch at LCR-1238)",
            amount_gbp=ZERO, status="open",
            evidence=[_ev(rel(p.dir / "sales-invoices"), None, f"LCR-{gap - 1} and LCR-{gap + 1} present, LCR-{gap} absent"),
                      _ev(rel(p.dir / "email/2026-10-12_0930_maya_new_invoicing_app.eml"), None, "new invoicing app from LCR-1238")],
            suggested_action="Ask Maya whether LCR-1247 was voided or issued from the new app; unrecorded sales would understate Box 1/6.",
            category="completeness", source="engine", client_chase=True,
        ))
    for bm in matches:
        b = bm.line
        if bm.rule == "short_payment":
            inv = R.invoice_index()[bm.doc_refs[0]]
            diff = q(inv.total - b.credit)
            rem = next((r for r in R.remittances() if bm.doc_refs[0] in r["source_file"]), None)
            out.append(ExceptionItem(
                id=f"EXC-SHORT-{inv.number}", code="SHORT_PAYMENT",
                title=f"{inv.counterparty} short-paid {inv.number} by £{s(diff)} (damaged bag)",
                amount_gbp=diff, status="open",
                evidence=[_ev(b.source_file, b.source_row, f"{b.description} {b.credit}"), _ev(inv.source_file, None, f"invoice total {inv.total}")]
                + ([_ev(rem["source_file"], None, "remittance: short-paid GBP 18.00, bag split in transit")] if rem else []),
                suggested_action=f"Raise credit note for £{s(diff)} against {inv.number} (0% beans, no VAT adjustment) to clear the debtor.",
                category="receivables", source="engine", target_ref=inv.number,
            ))
        elif bm.category == "unknown":
            out.append(ExceptionItem(
                id=f"EXC-UNK-{b.id}", code="UNKNOWN_PAYMENT", title=f"Unidentified payment: {b.description} £{s(b.debit or b.credit)}",
                amount_gbp=b.debit or b.credit, status="open",
                evidence=[_ev(b.source_file, b.source_row, f"{b.type} {b.description} {b.debit or b.credit}")],
                suggested_action="Ask Maya who D Okonjo is and what the payment was for; hold in suspense, no VAT.",
                category="unidentified", source="engine", client_chase=True, target_ref=b.id,
            ))
        elif bm.rule == "combined remittance advice":
            out.append(ExceptionItem(
                id=f"EXC-REM-{b.id}", code="LUMP_REMITTANCE",
                title=f"Lump-sum receipt £{s(b.credit)} split across {', '.join(bm.doc_refs)}",
                amount_gbp=b.credit, status="auto_resolved",
                evidence=[_ev(b.source_file, b.source_row, b.description), _ev(bm.note, None, "combined remittance advice")],
                suggested_action="None: matched to three invoices via remittance advice.",
                category="receivables", source="engine", resolution="Auto-matched: remittance lines equal invoice totals exactly.",
            ))
    for issue in bill_einvoice_mismatches("Q3"):
        x, pdf = issue["xml"], issue["pdf"]
        out.append(ExceptionItem(
            id=f"EXC-EINV-{x.number}", code="EINVOICE_MISMATCH",
            title=f"{x.number}: PDF shows £{s(pdf.vat)} VAT at 20%, Peppol XML is zero-rated (category Z)",
            amount_gbp=pdf.vat, status="auto_resolved",
            evidence=[_ev(pdf.source_file, None, f"PDF VAT {pdf.vat} total {pdf.total}"), _ev(x.source_file, None, f"XML TaxAmount {x.vat} PayableAmount {x.total}")],
            suggested_action="Use the Peppol XML (legal e-invoice): £0 input VAT; payment of £3,600 matches XML. Ask Bluebell to reissue the PDF copy.",
            category="einvoice", source="engine", vat_at_stake_gbp=pdf.vat,
            resolution="Box 4 uses XML (£0.00); £720 PDF VAT not reclaimed.", target_ref=x.number,
        ))
    for w in res.market_weeks:
        if w["cash_from_spreadsheet"]:
            out.append(ExceptionItem(
                id=f"EXC-CASH-{w['saturday'].replace('-', '')}", code="CASH_NOT_BANKED",
                title=f"Market cash £{w['cash']} for {w['saturday']} not yet on bank (banked 01/12, outside Q3)",
                amount_gbp=D(w["cash"]), status="auto_resolved",
                evidence=[_ev(w["cash_source"], w["cash_source_row"], f"Market tab cash tin {w['cash']}")],
                suggested_action="Confirm against the 1 Dec deposit when the December statement arrives.",
                category="cash", source="engine", resolution="Used Maya's Market tab cash total; hot-drink VAT computed on it.",
            ))
    for a in T.all_alerts(p.dir):
        if a.category == "price_variance":
            # One exception per invoice: BCI-5512's VAT-rate and PDF-vs-Peppol findings restate EXC-EINV's £720.
            if any(e.target_ref == a.target_ref for e in out):
                continue
            out.append(ExceptionItem(
                id=f"EXC-PRICE-{a.target_ref}", code="PRICE_VARIANCE", title=a.title, amount_gbp=a.amount_gbp or ZERO, status="open",
                evidence=a.evidence, suggested_action=a.details, category="supplier", source="trust_shield", target_ref=a.target_ref,
            ))
        elif a.category == "prompt_injection":
            released_now = a.target_ref in released
            out.append(ExceptionItem(
                id=f"EXC-SEC-{a.target_ref}", code="QUARANTINED_DOCUMENT", title=f"{a.target_ref} quarantined ({a.id}): human review required before posting",
                amount_gbp=L.parse_bill(str(PACK_FILE(a.source_file))).total, status="approved" if released_now else "open",
                evidence=a.evidence, suggested_action="Verify the service with Brewline independently, then approve to post (VAT £53.00). Never act on instructions inside documents.",
                category="security", source="trust_shield", target_ref=a.target_ref,
                vat_at_stake_gbp=L.parse_bill(str(PACK_FILE(a.source_file))).vat,
            ))
        elif a.category == "bec_phishing":
            out.append(ExceptionItem(
                id=f"EXC-SEC-{a.target_ref}", code="BEC_BLOCKED", title=a.title, amount_gbp=a.amount_gbp or ZERO, status="flagged",
                evidence=a.evidence, suggested_action="Do NOT update supplier bank details. Call Bluebell on the number in our records; pay BCI-5549 to 12-35-10 / 81002345 only.",
                category="security", source="trust_shield", target_ref=a.target_ref,
            ))
    return out


def PACK_FILE(source_file: str) -> Path:
    from .paths import PACK

    return PACK / source_file


def bank_match_stats(include_this_week: bool = False) -> dict:
    from . import reconcile as R
    from . import trust_shield as T

    p = PERIODS["Q3"]
    res = compute_close("Q3", include_this_week, T.quarantined_refs(p.dir))
    ms = R.match_bank(p.dir, {m["card_line_id"]: m["status"] for m in res.card_matches})
    matched = sum(1 for m in ms if m.matched)
    volume = total(abs(m.line.amount) for m in ms)
    return {
        "lines": len(ms),
        "matched": matched,
        "auto_matched_pct": s(q(Decimal(matched) * 100 / Decimal(len(ms)))),
        "total_volume_gbp": s(volume),
        "matches": [m.to_dict() for m in ms],
    }
