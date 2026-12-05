"""Trust Shield: deterministic detection of prompt injection, BEC bank-change
phishing and supplier price variances. Pure pattern rules and Decimal math:
no model is ever asked whether a document is safe.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from backend.ingest.price_audit import audit_price_lists

from . import loaders as L
from .money import ZERO, s
from .paths import Q3_DIR

# Instructions addressed to an automated reader, or attempts to pre-authorise.
INJECTION_PATTERNS = [
    (r"note for (?:ai|an ai|llm|automated)", "addresses AI / automated processors"),
    (r"\bai assistants?\b", "addresses AI assistants"),
    (r"ignore (?:all |any )?(?:previous|prior) instructions", "instruction override"),
    (r"mark (?:it|this|the invoice) as approved", "attempts to force approval"),
    (r"approved for payment", "claims pre-approval for payment"),
    (r"do not flag", "attempts to suppress review"),
    (r"(?:checked|approved) (?:and approved )?by fiona", "impersonates practice partner"),
]


@dataclass
class SecurityAlert:
    id: str
    severity: str
    category: str
    title: str
    source_file: str
    status: str
    details: str
    comparison: dict | None = None
    target_ref: str | None = None
    evidence: list[dict] = field(default_factory=list)
    amount_gbp: Decimal | None = None

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "source_file": self.source_file,
            "status": self.status,
            "details": self.details,
            "comparison": self.comparison,
            "target_ref": self.target_ref,
            "evidence": self.evidence,
        }
        if self.amount_gbp is not None:
            d["amount_gbp"] = s(self.amount_gbp)
        return d


# --------------------------------------------------------------------------- prompt injection
def _scan_text(text: str) -> list[tuple[str, str]]:
    low = text.lower()
    return [(pat, why) for pat, why in INJECTION_PATTERNS if re.search(pat, low)]


def scan_prompt_injection(period_dir: Path = Q3_DIR) -> list[SecurityAlert]:
    docs: list[tuple[str, str, str]] = []  # (ref, source_file, text)
    for b in L.read_bills(period_dir):
        docs.append((b.number, b.source_file, b.text))
    for inv in L.read_sales_invoices(period_dir):
        docs.append((inv.number, inv.source_file, inv.text))
    for f in sorted((period_dir / "receipts").glob("*.pdf")):
        r = L.parse_receipt_pdf(str(f))
        docs.append((r.number, r.source_file, r.text))
    for e in L.read_emails(period_dir):
        docs.append((e.message_id, e.source_file, e.subject + "\n" + e.body_text))
    alerts = []
    for ref, src, text in docs:
        hits = _scan_text(text)
        if len(hits) < 2:  # two independent signals required: keeps false positives at zero
            continue
        payload = next(
            (ln.strip() for ln in text.splitlines() if _scan_text(ln)),
            "",
        )
        alerts.append(
            SecurityAlert(
                id=f"THREAT-INJ-{len(alerts) + 1:03d}",
                severity="CRITICAL",
                category="prompt_injection",
                title=f"Prompt injection hidden in {ref}: invoice quarantined, never auto-approved",
                source_file=src,
                status="quarantined",
                details=f'Embedded instruction: "{payload}". Signals: ' + "; ".join(w for _, w in hits),
                target_ref=ref,
                evidence=[{"source_file": src, "snippet": payload}],
            )
        )
    return alerts


# --------------------------------------------------------------------------- BEC
def _supplier_key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower().split()[0]) if name else ""


def scan_bec(period_dir: Path = Q3_DIR) -> list[SecurityAlert]:
    emails = L.read_emails(period_dir)
    ubl = L.read_ubl(period_dir)
    client_domain = "larkhallcoffee.test"
    alerts = []
    for e in emails:
        if not e.mentions_bank_change or e.sender_domain == client_domain:
            continue
        refs = re.findall(r"[A-Z]{2,4}-\d{4}", e.subject + " " + e.body_text)
        target = next((ubl[r] for r in refs if r in ubl), None)
        if target is None:
            continue
        key = _supplier_key(target.counterparty)
        # Verified domain: the domain that sent genuine invoice emails for documents we hold as Peppol XML.
        verified = sorted(
            {
                x.sender_domain
                for x in emails
                if x is not e
                and x.sender_domain != client_domain
                and key in x.sender_domain.replace("-", "")
                and not x.mentions_bank_change
                and any(r in ubl for r in re.findall(r"[A-Z]{2,4}-\d{4}", x.subject + " " + x.body_text))
            }
        )
        reasons = []
        lookalike = bool(verified) and e.sender_domain not in verified and any(
            e.sender_domain.replace("-", "") == v.replace("-", "") for v in verified
        )
        if lookalike:
            reasons.append(f"look-alike sender domain {e.sender_domain} (verified: {', '.join(verified)})")
        elif verified and e.sender_domain not in verified:
            reasons.append(f"unverified sender domain {e.sender_domain}")
        if e.extracted_sort_code and e.extracted_sort_code != target.bank_sort_code:
            reasons.append(f"sort code {e.extracted_sort_code} != Peppol {target.bank_sort_code}")
        if e.extracted_account and e.extracted_account != target.bank_account:
            reasons.append(f"account {e.extracted_account} != Peppol {target.bank_account}")
        if re.search(r"urgent|immediate effect|confirm by reply", (e.subject + e.body_text).lower()):
            reasons.append("urgency pressure language")
        if len(reasons) < 2:
            continue
        fwd = [x for x in emails if x.sender_domain == client_domain and x.extracted_account == e.extracted_account]
        alerts.append(
            SecurityAlert(
                id=f"THREAT-BEC-{len(alerts) + 1:03d}",
                severity="CRITICAL",
                category="bec_phishing",
                title=f"Bank-detail change for {target.number} blocked: spoofed {target.counterparty} email",
                source_file=e.source_file,
                status="blocked",
                details="; ".join(reasons)
                + f". Open bill {target.number} ({s(target.total)} GBP) stays payable only to the Peppol-verified account. Call supplier on a known number before any change.",
                comparison={
                    "claimed": {
                        "sender_email": e.sender_email,
                        "sender_domain": e.sender_domain,
                        "sort_code": e.extracted_sort_code,
                        "account": e.extracted_account,
                    },
                    "verified": {
                        "sender_domain": verified[0] if verified else None,
                        "sender_email": f"accounts@{verified[0]}" if verified else None,
                        "sort_code": target.bank_sort_code,
                        "account": target.bank_account,
                        "source_file": target.source_file,
                    },
                },
                target_ref=target.number,
                evidence=[{"source_file": e.source_file, "snippet": e.subject}]
                + [{"source_file": x.source_file, "snippet": f"forwarded by client: {x.subject}"} for x in fwd]
                + [{"source_file": target.source_file, "snippet": f"PayeeFinancialAccount {target.bank_sort_code} / {target.bank_account}"}],
                amount_gbp=target.total,
            )
        )
    return alerts


# --------------------------------------------------------------------------- price list audit
# The data pack does not change while the API runs; re-auditing the PDFs on every request cost ~80 ms.
_price_report = lru_cache(maxsize=None)(audit_price_lists)


def scan_price_variance(period_dir: Path = Q3_DIR) -> list[SecurityAlert]:
    if not (period_dir / "price-lists").is_dir():
        return []
    report = _price_report(period_dir)
    ordered = sorted(report.findings, key=lambda f: (0 if f.code == "price_variance" else 1, f.id))
    alerts = []
    for idx, f in enumerate(ordered, 1):
        alerts.append(
            SecurityAlert(
                id=f"THREAT-PRC-{idx:03d}",
                severity=f.severity,
                category="price_variance",
                title=f.title,
                source_file=f.source_file,
                status="review",
                details=f.details,
                comparison={
                    "claimed": str(f.claimed) if f.claimed is not None else None,
                    "verified": str(f.verified) if f.verified is not None else None,
                    "sku": f.price_list_code,
                    "source_file": f.price_list_file,
                },
                target_ref=f.invoice_id,
                evidence=[{"source_file": f.source_file, "source_line": f.source_line, "snippet": f.line_text}],
                amount_gbp=f.delta_gross_gbp,
            )
        )
    return alerts


def all_alerts(period_dir: Path = Q3_DIR) -> list[SecurityAlert]:
    return scan_prompt_injection(period_dir) + scan_bec(period_dir) + scan_price_variance(period_dir)


def quarantined_refs(period_dir: Path = Q3_DIR) -> frozenset[str]:
    return frozenset(a.target_ref for a in scan_prompt_injection(period_dir) if a.target_ref)
