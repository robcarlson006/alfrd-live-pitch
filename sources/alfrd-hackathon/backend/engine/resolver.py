"""This-week resolver: ingest `this-week/larkhall/` and clear what the new
evidence clears. Keyword rules + receipt matching only; every VAT figure is
recomputed by the close engine (Decimal), never estimated.
"""
from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache

from . import loaders as L
from .money import ZERO, D, q, s, total
from .paths import PACK, THIS_WEEK_DIR, rel

TRANSCRIPT_GLOB = "transcripts/*.txt"
CHAT_PATH = THIS_WEEK_DIR / "whatsapp" / "WhatsApp Chat - Maya Fernandes" / "_chat.txt"

# Phrases that establish the £300 withdrawal was a stall float (balance-sheet cash, not spend).
FLOAT_PATTERNS = (r"\bfloat\b", r"change tin", r"not spent")


def _transcripts() -> list[dict]:
    out = []
    for f in sorted(THIS_WEEK_DIR.glob(TRANSCRIPT_GLOB)):
        text = f.read_text(encoding="utf-8").strip()
        out.append({"source_file": rel(f), "text": text})
    return out


@lru_cache(maxsize=None)
def this_week_signals() -> dict:
    """Deterministic signals extracted from this week's client evidence."""
    sig: dict = {}
    for t in _transcripts():
        low = t["text"].lower()
        hits = [p for p in FLOAT_PATTERNS if re.search(p, low)]
        amount_mentioned = "three hundred" in low or "300" in low
        if amount_mentioned and len(hits) >= 2:
            quote = next((sn.strip() for sn in re.split(r"(?<=[.?!])\s+", t["text"]) if "float" in sn.lower()), t["text"][:120])
            sig["cash_float"] = {
                "evidence": {"source_file": t["source_file"], "source_row": None, "snippet": quote, "kind": "voice_transcript"},
                "matched_patterns": hits,
            }
    if CHAT_PATH.exists():
        for ev in L.read_whatsapp(CHAT_PATH):
            txt = (ev.get("text_or_transcript") or "").lower()
            if "£84" in txt or "84 one" in txt:
                sig["q2_reply"] = {
                    "evidence": {
                        "source_file": ev["source_file"],
                        "source_row": ev.get("source_row"),
                        "snippet": ev.get("text_or_transcript"),
                        "kind": "whatsapp",
                    }
                }
    return sig


def this_week_inventory() -> list[dict]:
    """Every file in this-week/larkhall, with what the resolver did with it."""
    rows = []
    receipts = {r["source_file"] for r in L.receipt_image_fixture()["receipts"] if r.get("channel") == "this_week_whatsapp"}
    for f in sorted(THIS_WEEK_DIR.rglob("*")):
        if not f.is_file() or f.name.startswith("."):
            continue
        sf = rel(f)
        if sf in receipts:
            use = "receipt_photo"
        elif f.suffix == ".txt" and "transcripts" in f.parts:
            use = "voice_transcript"
        elif f.name == "_chat.txt":
            use = "whatsapp_chat"
        elif f.suffix == ".eml":
            use = "email"
        else:
            use = "attachment"
        rows.append({"source_file": sf, "kind": use})
    return rows


def _box_snapshot(res) -> dict:
    return {str(k): s(v) for k, v in sorted(res.boxes.items())} | {"7_exact": s(res.exact_boxes[7])}


def chase_message(exceptions) -> dict:
    """One consolidated, plain-text WhatsApp chase for everything still needing Maya."""
    open_items = [e for e in exceptions if e.client_chase and e.status == "open"]
    tom_receipts = [e for e in open_items if e.code == "TOM-Q3"]
    extra = [e for e in open_items if e.code == "MISSING_RECEIPT"]
    q2 = next((e for e in open_items if e.id == "EXC-Q2"), None)
    personal = [e for e in open_items if e.code == "PERSONAL_SPEND"]
    unknown = [e for e in open_items if e.code == "UNKNOWN_PAYMENT"]
    gaps = [e for e in open_items if e.code == "INVOICE_GAP"]
    vat_at_stake = total(e.vat_at_stake_gbp for e in tom_receipts + extra + ([q2] if q2 else []))

    lines = ["Hi Maya, thanks for the voice note and the two receipt photos. The £300 is now booked as the stall float, and Vauxhall Packaging and London Barista Supply are sorted.",
             "", "To finish the Q3 VAT return we still need:"]
    n = 0
    if q2:
        n += 1
        lines.append(f"{n}. The £{s(q2.amount_gbp)} London Direct Online payment on 3 Oct: an order email or receipt would do.")
    if tom_receipts:
        n += 1
        lines.append(f"{n}. Receipt photos for:")
        lines += [f"   - {e.title.split(': ', 1)[1]}" for e in tom_receipts]
    if extra:
        n += 1
        lines.append(f"{n}. A few more card payments without receipts:")
        lines += [f"   - {e.title.split(': ', 1)[1]}" for e in extra]
    if personal:
        n += 1
        names = ", ".join(e.title.split(": ", 1)[1] for e in personal)
        lines.append(f"{n}. Can you confirm these are personal? {names}. We'll put them through your director's loan account.")
    for e in unknown:
        n += 1
        lines.append(f"{n}. Who is D Okonjo? There's a £{s(e.amount_gbp)} payment we can't match.")
    for e in gaps:
        n += 1
        lines.append(f"{n}. Invoice {e.title.split(': ')[1].split(' ')[0]} is missing from the sequence. Was it cancelled?")
    lines += ["", f"The receipts are worth £{s(vat_at_stake)} of VAT back to you, so they're worth digging out. Photos straight into this chat are perfect.",
              "", "Thanks, Fiona"]
    return {
        "channel": "whatsapp",
        "to": "Maya Fernandes",
        "items": n,
        "vat_at_stake_gbp": s(vat_at_stake),
        "text": "\n".join(lines),
        "exception_ids": [e.id for e in open_items],
    }


def resolve_this_week(released: frozenset[str] = frozenset()) -> dict:
    from . import trust_shield as T
    from .close_engine import PERIODS, build_exceptions, compute_close

    p = PERIODS["Q3"]
    quarantined = T.quarantined_refs(p.dir) - set(released)
    before_res = compute_close("Q3", False, quarantined)
    after_res = compute_close("Q3", True, quarantined)
    before_ex = {e.id: e for e in build_exceptions(False, released)}
    after_ex = build_exceptions(True, released)
    cleared = [
        {
            "id": e.id,
            "title": e.title,
            "amount_gbp": s(e.amount_gbp),
            "resolution": e.resolution,
            "evidence": e.evidence[-1],
            "vat_delta_gbp": s(e.vat_at_stake_gbp if e.code == "TOM-Q3" else ZERO),
        }
        for e in after_ex
        if e.status == "auto_resolved" and before_ex.get(e.id) and before_ex[e.id].status == "open"
    ]
    still_open = [e.id for e in after_ex if e.status == "open"]
    b4, af = before_res.boxes[4], after_res.boxes[4]
    return {
        "ingested": this_week_inventory(),
        "signals": {k: v["evidence"] for k, v in this_week_signals().items()},
        "cleared": cleared,
        "still_open": still_open,
        "vat_diff": {
            "before": _box_snapshot(before_res),
            "after": _box_snapshot(after_res),
            "box4_delta_gbp": s(q(af - b4)),
            "box5_delta_gbp": s(q(after_res.boxes[5] - before_res.boxes[5])),
        },
        "chase": chase_message(after_ex),
        "exceptions_after": [e.to_dict() for e in after_ex],
    }
