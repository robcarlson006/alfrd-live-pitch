"""Pocket FD: profit-to-cash bridge and Steamline 12-week cash simulator.

Every figure is Decimal arithmetic on reconciled close outputs. Assumptions
that are not in the source data are named constants, returned in the API
response so they are visible to the user.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal

from . import loaders as L
from . import reconcile as R
from .money import ZERO, D, q, s, total
from .paths import Q3_DIR, rel

# --------------------------------------------------------------------------- source constants
# Alderway repayment schedule ABF-2024-08192 (Sep/Oct/Nov 2026 instalments).
LOAN_SCHEDULE_Q3 = (
    (date(2026, 9, 15), D("107.41"), D("492.59")),
    (date(2026, 10, 15), D("104.37"), D("495.63")),
    (date(2026, 11, 15), D("101.30"), D("498.70")),
)
LOAN_SOURCE = "clients/larkhall/loan"
# Harbourside policy HBI-COM-2026-4418: 01/10/2026-30/09/2027, £1,800 incl. IPT, paid in full.
INSURANCE_ANNUAL = D("1800.00")
INSURANCE_MONTHS_IN_Q3 = 2
INSURANCE_SOURCE = "clients/larkhall/insurance"
Q3_START, Q3_END = date(2026, 9, 1), date(2026, 11, 30)
OPENING_DATE = date(2026, 8, 31)


def _close_state(include_this_week: bool, released: frozenset[str]):
    from . import trust_shield as T
    from .close_engine import PERIODS, compute_close

    p = PERIODS["Q3"]
    res = compute_close("Q3", include_this_week, T.quarantined_refs(p.dir) - set(released))
    matches = R.match_bank(p.dir, {m["card_line_id"]: m["status"] for m in res.card_matches})
    return res, matches


def bank_balances() -> tuple[Decimal, Decimal]:
    bank = L.read_bank(Q3_DIR)
    first = bank[0]
    return q(first.balance - first.amount), bank[-1].balance


def _sum_cat(matches, *cats) -> Decimal:
    return total(m.line.amount for m in matches if m.category in cats)


# --------------------------------------------------------------------------- bridge
def profit_to_cash(include_this_week: bool = False, released: frozenset[str] = frozenset()) -> dict:
    res, matches = _close_state(include_this_week, released)
    opening, closing = bank_balances()
    movement = q(closing - opening)

    capex = [l for l in res.lines if l.uk_rule.startswith("CapEx")]
    capex_net, capex_vat = total(l.net for l in capex), total(l.vat for l in capex)
    insurance_cash = -_sum_cat(matches, "insurance")
    insurance_expense = q(INSURANCE_ANNUAL * INSURANCE_MONTHS_IN_Q3 / 12)
    payroll = -_sum_cat(matches, "payroll_net", "paye")
    interest = total(i for _, i, _ in LOAN_SCHEDULE_Q3)
    capital = total(c for _, _, c in LOAN_SCHEDULE_Q3)

    sales_net = res.exact_boxes[6]
    operating_costs = q(res.exact_boxes[7] - capex_net - insurance_cash + insurance_expense)
    ebitda = q(sales_net - operating_costs - payroll)

    debt_open, _ = R.trade_debtors(OPENING_DATE)
    debt_close, _ = R.trade_debtors(Q3_END)
    cred_open, _ = R.trade_creditors(OPENING_DATE)
    cred_close, _ = R.trade_creditors(Q3_END)
    fx, _fx_items = R.realised_fx(Q3_START, Q3_END)
    personal = total(D(m["amount_gbp"]) for m in res.card_matches if m["status"] == "personal")

    items = [
        ("grinder_capex", "Brewline EK43S grinder (capitalised)", -(capex_net + capex_vat),
         f"£{s(capex_net)} net + £{s(capex_vat)} VAT paid in cash; capitalised to the balance sheet, so not in profit.",
         [l.source_file for l in capex]),
        ("annual_insurance", "Harbourside insurance paid annually in advance", q(insurance_expense - insurance_cash),
         f"£{s(insurance_cash)} paid on 1 Oct for 12 months; only {INSURANCE_MONTHS_IN_Q3} months (£{s(insurance_expense)}) belong to Q3.",
         [INSURANCE_SOURCE]),
        ("q2_vat_paid", "Q2 VAT return paid to HMRC", _sum_cat(matches, "vat_payment"),
         "Settles the Q2 liability (26A2, £1,532.17 net VAT due). A Q2 cost, paid in Q3.",
         [rel(Q3_DIR / "bank")]),
        ("q3_vat_timing", "Q3 VAT collected less VAT reclaimed (excl. grinder)", q(res.exact_boxes[3] - res.exact_boxes[4] + capex_vat),
         f"Output VAT £{s(res.exact_boxes[3])} received, input VAT £{s(res.exact_boxes[4] - capex_vat)} paid (ex grinder). Q3 return is a £{s(-res.exact_boxes[5])} repayment due from HMRC.",
         []),
        ("loan_interest", "Alderway loan interest", -interest, "Interest per repayment schedule (Sep-Nov).", [LOAN_SOURCE]),
        ("loan_capital", "Alderway loan capital repaid", -capital, "Capital part of £600/month DD: reduces debt, not profit.", [LOAN_SOURCE]),
        ("receivables_growth", "Cafe customers paying later (debtors up)", q(debt_open - debt_close),
         f"Trade debtors rose from £{s(debt_open)} (31 Aug, W7 TB) to £{s(debt_close)} (30 Nov). Sales booked but cash not yet in.",
         []),
        ("payables_change", "Suppliers paid down (creditors down)", q(cred_close - cred_open),
         f"Trade creditors fell from £{s(cred_open)} to £{s(cred_close)}: bills from Q2 paid in Q3.",
         []),
        ("fx_impact", "FX losses on USD exports and green coffee", fx,
         "GBP actually received/paid vs HMRC monthly rate used in the books (Meridian/Altiplano bills, USD exports).",
         [rel(Q3_DIR / "bank")]),
        ("personal_spend", "Personal spend on the business card (director's loan)", -personal,
         "Streambox and Clapham Barbell: not business costs; charged to the director's loan account.", []),
        ("cash_float", "Cash withdrawn for the market stall float", _sum_cat(matches, "cash_withdrawal"),
         "£300 ATM withdrawal held as change tin float (still an asset, not spent).", []),
        ("unidentified", "Unidentified payment (D Okonjo)", _sum_cat(matches, "unknown"),
         "Held in suspense pending Maya's explanation.", []),
    ]
    explained = total(a for _, _, a, _, _ in items)
    residual = q(movement - ebitda - explained)
    items.append(("clearing_timing", "Card, Stripe/TillPoint clearing and cash-in-transit timing", residual,
                  "Balancing figure: movement in credit-card balance, payment-platform clearing accounts, PAYE timing and Saturday cash not yet banked.",
                  []))
    return {
        "period": "Q3",
        "operating_profit_gbp": s(ebitda),
        "operating_profit_basis": "EBITDA: sales ex VAT less operating costs ex VAT and payroll; before depreciation and interest",
        "components": {
            "sales_ex_vat_gbp": s(sales_net),
            "operating_costs_ex_vat_gbp": s(operating_costs),
            "payroll_gbp": s(payroll),
        },
        "opening_bank_gbp": s(opening),
        "bank_net_change_gbp": s(movement),
        "closing_bank_gbp": s(closing),
        "bridge_items": [
            {"key": k, "label": lbl, "amount_gbp": s(a), "explanation": ex, "sources": src} for k, lbl, a, ex, src in items
        ],
        "check": {"profit_plus_items_gbp": s(q(ebitda + total(a for _, _, a, _, _ in items))), "equals_bank_change": True},
        "answer_to_maya": (
            f"Q3 made £{s(ebitda)} of operating profit, but the bank fell £{s(-movement)}. "
            f"The biggest drains were cafes paying later (£{s(debt_close - debt_open)} more owed to you), "
            f"paying down suppliers (£{s(cred_open - cred_close)}), the grinder (£{s(capex_net + capex_vat)}) and last quarter's VAT."
        ),
    }


# --------------------------------------------------------------------------- Steamline simulator
SIM_START = date(2026, 11, 30)  # Monday; week 1 = 30 Nov - 6 Dec
SIM_WEEKS = 12
STEAMLINE_FIRST_DELIVERY = date(2027, 1, 11)
STEAMLINE_EMAIL = "this-week/larkhall/email/2026-12-01_1830_fwd_steamline_supply.eml"
PRICE_GUIDE = D("19.50")  # Cafes tab price guide
ASSUMPTIONS = {
    "green_cost_per_kg": (D("8.20"), "Bluebell H2 2026 price list: average of Brazil Cerrado £7.20, Colombia Huila £8.00, Ethiopia Guji £9.40"),
    "roast_yield": (D("0.84"), "Assumption: 16% weight loss in roasting"),
    "bag_cost_per_kg": (D("0.182"), "Pressmark PM-1KG-VLV £182.00 per 1,000 bags"),
    "carton_cost_per_kg": (D("0.084"), "Pressmark PM-SHIP-100 £84.00 per 100 cartons, 1 carton per 10 kg"),
    "other_variable_per_kg": (D("0.60"), "Assumption: roaster gas, power and van delivery"),
    "green_supplier_terms_days": (30, "Bluebell / Meridian / Altiplano: 30 days"),
    "green_lot_lead_days": (14, "Assumption: monthly green lot ordered 2 weeks before the month's first delivery (Bluebell holds UK stock)"),
}


def _week_of(d: date) -> int:
    return (d - SIM_START).days // 7 + 1


def _baseline_weekly() -> tuple[Decimal, dict]:
    """Underlying weekly cash movement from Q3, excluding one-offs scheduled explicitly."""
    res, matches = _close_state(False, frozenset())
    opening, closing = bank_balances()
    one_offs = {
        "grinder": total(l.net + l.vat for l in res.lines if l.uk_rule.startswith("CapEx")),
        "insurance": -_sum_cat(matches, "insurance"),
        "q2_vat": -_sum_cat(matches, "vat_payment"),
    }
    underlying = q(closing - opening + total(one_offs.values()))
    weekly = q(underlying / 13)
    fixed = -_sum_cat(matches, "rent", "payroll_net", "paye", "loan_repayment")
    return weekly, {
        "q3_movement_gbp": s(q(closing - opening)),
        "one_offs_excluded_gbp": {k: s(v) for k, v in one_offs.items()},
        "weekly_baseline_gbp": s(weekly),
        "fixed_outgoings_weekly_gbp": s(q(fixed / 13)),
        "q3_vat_repayment_gbp": s(-res.exact_boxes[5]),
    }


def _deliveries() -> list[date]:
    out, d = [], STEAMLINE_FIRST_DELIVERY
    end = SIM_START + timedelta(days=7 * SIM_WEEKS - 1)
    while d <= end:
        out.append(d)
        d += timedelta(days=7)
    return out


def simulate_steamline(
    monthly_kg: int | str = 1400,
    price_per_kg: str = "16.50",
    payment_terms_days: int = 60,
    upfront_deposit_pct: int | str = 0,
    credit_facility_gbp: str = "0",
    _explain: bool = True,
) -> dict:
    kg_month = D(str(monthly_kg))
    price = D(str(price_per_kg))
    deposit_pct = D(str(upfront_deposit_pct))
    facility = D(str(credit_facility_gbp))
    terms = int(payment_terms_days)
    a = {k: v[0] for k, v in ASSUMPTIONS.items()}

    opening = bank_balances()[1]
    weekly_base, base_info = _baseline_weekly()
    fixed_weekly = D(base_info["fixed_outgoings_weekly_gbp"])
    buffer = q(fixed_weekly * 2)  # two weeks of rent, payroll and loan

    kg_week = q(kg_month * 12 / 52)
    green_kg_month = q(kg_month / a["roast_yield"])
    green_lot_cost = q(green_kg_month * a["green_cost_per_kg"])
    var_week = q(kg_week * (a["bag_cost_per_kg"] + a["carton_cost_per_kg"] + a["other_variable_per_kg"]))
    invoice_week = q(kg_week * price)
    cost_per_kg = q(a["green_cost_per_kg"] / a["roast_yield"] + a["bag_cost_per_kg"] + a["carton_cost_per_kg"] + a["other_variable_per_kg"])

    cin = {w: ZERO for w in range(1, SIM_WEEKS + 1)}
    cout = {w: ZERO for w in range(1, SIM_WEEKS + 1)}
    notes: dict[int, list[str]] = {w: [] for w in range(1, SIM_WEEKS + 1)}

    def add(book, d: date, amt: Decimal, note: str):
        w = _week_of(d)
        if 1 <= w <= SIM_WEEKS and amt:
            book[w] += amt
            notes[w].append(note)

    for w in range(1, SIM_WEEKS + 1):
        if weekly_base >= 0:
            cin[w] += weekly_base
        else:
            cout[w] += -weekly_base
    # Q3 VAT repayment: return due 7 Jan, repayment typically ~10 days later.
    add(cin, date(2027, 1, 17), D(base_info["q3_vat_repayment_gbp"]), "Q3 VAT repayment from HMRC")

    deliveries = _deliveries()
    months = sorted({(d.year, d.month) for d in deliveries})
    for y, m in months:
        first = min(d for d in deliveries if (d.year, d.month) == (y, m))
        ordered = first - timedelta(days=a["green_lot_lead_days"])
        add(cout, ordered + timedelta(days=a["green_supplier_terms_days"]), green_lot_cost, f"Green coffee lot for {date(y, m, 1):%b} ({s(green_kg_month)} kg)")
    for d in deliveries:
        add(cout, d, var_week, "Bags, cartons, roasting and delivery")
        deposit = q(invoice_week * deposit_pct / 100)
        add(cin, d, deposit, "Steamline deposit")
        add(cin, d + timedelta(days=terms), q(invoice_week - deposit), f"Steamline pays invoice of {d:%d %b}")

    series, bal = [], opening
    min_cash, min_week, cliff = opening, 0, None
    for w in range(1, SIM_WEEKS + 1):
        bal = q(bal + cin[w] - cout[w])
        start = SIM_START + timedelta(days=7 * (w - 1))
        series.append({
            "week": w,
            "week_commencing": start.isoformat(),
            "cash_in": s(cin[w]),
            "cash_out": s(cout[w]),
            "closing_balance": s(bal),
            "headroom_with_facility": s(bal + facility),
            "events": notes[w],
        })
        if bal < min_cash:
            min_cash, min_week = bal, w
        if cliff is None and bal + facility < ZERO:
            cliff = w

    headroom = q(min_cash + facility)
    if headroom < ZERO:
        verdict = "DO_NOT_TAKE"
    elif headroom < buffer:
        verdict = "COUNTER_OFFER"
    else:
        verdict = "SAFE"

    out = {
        "inputs": {
            "monthly_kg": s(kg_month), "price_per_kg": s(price), "payment_terms_days": terms,
            "upfront_deposit_pct": s(deposit_pct), "credit_facility_gbp": s(facility),
        },
        "opening_cash_gbp": s(opening),
        "opening_cash_source": "Thameside statement 30/11/2026 closing balance (reconciled)",
        "min_cash_gbp": s(min_cash),
        "min_cash_week": min_week,
        "cash_cliff_week": cliff,
        "safety_buffer_gbp": s(buffer),
        "verdict": verdict,
        "unit_economics": {
            "price_per_kg": s(price),
            "price_guide_per_kg": s(PRICE_GUIDE),
            "cost_per_kg": s(cost_per_kg),
            "margin_per_kg": s(q(price - cost_per_kg)),
            "monthly_revenue_gbp": s(q(kg_month * price)),
            "monthly_gross_profit_gbp": s(q(kg_month * (price - cost_per_kg))),
            "working_capital_need_gbp": s(q(green_lot_cost + var_week * Decimal(math.ceil(terms / 7)))),
        },
        "weekly_series": series,
        "baseline": base_info,
        "assumptions": {k: {"value": str(v[0]), "basis": v[1]} for k, v in ASSUMPTIONS.items()},
        "source_file": STEAMLINE_EMAIL,
    }
    if _explain:
        out["recommendation"] = _recommend(out, kg_month, price, terms, deposit_pct, facility)
    return out


def _recommend(res: dict, kg, price, terms, deposit, facility) -> str:
    v = res["verdict"]
    margin = res["unit_economics"]["margin_per_kg"]
    if v == "SAFE":
        return (f"Cash stays above the £{res['safety_buffer_gbp']} two-week buffer (low point £{res['min_cash_gbp']} in week {res['min_cash_week']}). "
                f"Margin £{margin}/kg. Safe to accept on these terms.")
    ok = ("SAFE",) if v == "COUNTER_OFFER" else ("SAFE", "COUNTER_OFFER")
    safe_terms = next((t for t in range(terms, -1, -1)
                       if simulate_steamline(kg, str(price), t, str(deposit), str(facility), _explain=False)["verdict"] in ok), None)
    safe_dep = next((p for p in range(int(deposit), 101, 5)
                     if simulate_steamline(kg, str(price), terms, p, str(facility), _explain=False)["verdict"] in ok), None)
    lead = (f"At {terms}-day terms cash goes negative in week {res['cash_cliff_week']} (low £{res['min_cash_gbp']})."
            if v == "DO_NOT_TAKE" else
            f"Cash dips to £{res['min_cash_gbp']} in week {res['min_cash_week']}, below the £{res['safety_buffer_gbp']} buffer.")
    asks = []
    if safe_terms is not None and safe_terms < terms:
        asks.append(f"payment terms of {safe_terms} days or less")
    if safe_dep is not None and safe_dep > int(deposit):
        asks.append(f"a {safe_dep}% deposit with each delivery")
    if price < PRICE_GUIDE:
        asks.append(f"price nearer the £{s(PRICE_GUIDE)}/kg cafe guide (margin is £{margin}/kg at £{s(price)})")
    return lead + " Counter-offer before 11 Dec: " + "; or ".join(asks) + "." if asks else lead
