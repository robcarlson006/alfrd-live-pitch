"""Tests for the FIPS 204 ML-DSA-65 + SHA3-256 post-quantum audit seal (fully offline)."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import socket
import stat
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.exceptions import InvalidSignature  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey  # noqa: E402

from backend.security import (  # noqa: E402
    ALGORITHM,
    GENESIS_PREV_SHA3_256,
    PUBLIC_KEY_BYTES,
    SIGNATURE_BYTES,
    CanonicalJSONError,
    PQCAuditLedger,
    canonical_json,
    export_offline_bundle,
    tamper_test,
    verify_offline_bundle,
)

SEED = bytes(range(32))
RESULT_KEYS = {
    "valid",
    "offline_verified",
    "algorithm",
    "verified_events",
    "public_key_bytes",
    "signature_bytes",
    "first_failure",
}


class NetworkAccessError(AssertionError):
    pass


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*_args, **_kwargs):
        raise NetworkAccessError("network access attempted during offline PQC test")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket.socket, "sendto", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket, "gethostbyname", blocked)


def fixed_clock():
    moment = [datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)]

    def tick():
        moment[0] += timedelta(seconds=1)
        return moment[0]

    return tick


def vat_return():
    return {
        "client": "Larkhall",
        "period": "2026-Q3",
        "box_1": Decimal("4299.20"),
        "box_2": Decimal("0.00"),
        "box_3": Decimal("4299.20"),
        "box_4": Decimal("1849.60"),
        "box_5": Decimal("2449.60"),
        "box_6": Decimal("21496"),
        "box_7": Decimal("9248"),
        "box_8": Decimal("0"),
        "box_9": Decimal("0"),
    }


def working_papers():
    return {
        "lines": [
            {"source_id": "INV-1001", "net": Decimal("1200.00"), "vat": Decimal("240.00")},
            {"source_id": "BANK-0042", "net": Decimal("-75.50"), "vat": Decimal("-15.10")},
        ],
        "reviewer": "controller",
    }


@pytest.fixture
def ledger():
    led = PQCAuditLedger.from_seed(SEED, clock=fixed_clock())
    led.append_event(
        "RECONCILIATION_MATCH",
        {"source_id": "BANK-0042", "rule_or_confidence": "exact_amount_date", "delta": Decimal("0.00")},
        actor="engine",
    )
    led.append_event(
        "EXCEPTION_RAISED",
        {"source_id": "INV-1001", "rule_or_confidence": "amount_mismatch", "delta": Decimal("12.34")},
        actor="engine",
    )
    led.seal_vat_return(vat_return(), working_papers(), period="2026-Q3", actor="controller")
    led.append_event("RETURN_APPROVED", {"approver": "partner", "box_5": Decimal("2449.60")}, actor="partner")
    return led


@pytest.fixture
def bundle(ledger):
    return json.loads(json.dumps(ledger.export_offline_bundle()))


# --- canonical JSON -------------------------------------------------------------------------

def test_canonical_json_sorted_compact_and_decimal_as_string():
    out = canonical_json({"b": Decimal("1.10"), "a": [1, "x", None, True], "c": {"z": 1, "y": 2}})
    assert out == b'{"a":[1,"x",null,true],"b":"1.10","c":{"y":2,"z":1}}'


def test_canonical_json_is_deterministic_regardless_of_insertion_order():
    assert canonical_json({"x": Decimal("2"), "y": "£5"}) == canonical_json({"y": "£5", "x": Decimal("2")})


@pytest.mark.parametrize(
    "bad",
    [1.5, {"amount": 0.1}, [Decimal("1"), 2.0], Decimal("NaN"), Decimal("Infinity"), {1: "x"}, object()],
)
def test_canonical_json_rejects_floats_and_non_deterministic_values(bad):
    with pytest.raises(CanonicalJSONError):
        canonical_json(bad)


def test_canonical_json_decimals_use_fixed_point_not_exponent():
    assert canonical_json({"a": Decimal("1E+3"), "b": Decimal("1.0E-2")}) == b'{"a":"1000","b":"0.010"}'


def test_tamper_test_handles_exponent_form_decimal_input():
    led = PQCAuditLedger.from_seed(SEED)
    led.append_event("PAYMENT", {"amount": Decimal("1E+3")})
    report = tamper_test(led.export_offline_bundle(), 0)
    assert report["original_amount"] == "1000" and report["tampered_amount"] == "1000.01"
    assert report["tamper_detected"]


def test_append_event_rejects_float_payload(ledger):
    with pytest.raises(CanonicalJSONError):
        ledger.append_event("BAD", {"amount": 10.01})
    assert len(ledger.events) == 4


# --- keys & signatures -------------------------------------------------------------------------

def test_key_and_signature_sizes(ledger, bundle):
    assert len(ledger.public_key_bytes) == PUBLIC_KEY_BYTES == 1952
    assert len(base64.b64decode(bundle["public_key_b64"])) == 1952
    for event in bundle["events"]:
        assert len(base64.b64decode(event["signature_b64"])) == SIGNATURE_BYTES == 3309


def test_seed_roundtrip_reproduces_keypair(tmp_path, ledger):
    path = tmp_path / "audit-seal.seed"
    ledger.save_seed_file(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.chmod(0o644)
    ledger.save_seed_file(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    reloaded = PQCAuditLedger.load_seed_file(path)
    assert reloaded.public_key_bytes == ledger.public_key_bytes
    assert PQCAuditLedger.from_seed(SEED).public_key_fingerprint == ledger.public_key_fingerprint
    with pytest.raises(ValueError):
        PQCAuditLedger.from_seed(b"short")


def test_generate_produces_distinct_keys():
    assert PQCAuditLedger.generate().public_key_bytes != PQCAuditLedger.generate().public_key_bytes


# --- hash chain ------------------------------------------------------------------------------

def test_events_are_hash_chained_and_signed(ledger):
    events = ledger.events
    assert [e["seq"] for e in events] == [0, 1, 2, 3]
    assert events[0]["prev_sha3_256"] == GENESIS_PREV_SHA3_256
    fingerprint = hashlib.sha3_256(ledger.public_key_bytes).hexdigest()
    public_key = MLDSA65PublicKey.from_public_bytes(ledger.public_key_bytes)
    for prev, event in zip([None, *events[:-1]], events):
        assert event["algorithm"] == ALGORITHM == "FIPS-204-ML-DSA-65"
        assert event["public_key_fingerprint"] == fingerprint
        if prev is not None:
            assert event["prev_sha3_256"] == prev["event_sha3_256"]
        body = {k: v for k, v in event.items() if k not in ("event_sha3_256", "signature_b64")}
        message = canonical_json(body)
        assert hashlib.sha3_256(message).hexdigest() == event["event_sha3_256"]
        public_key.verify(base64.b64decode(event["signature_b64"]), message, b"ALFRD-PQC-AUDIT-SEAL/v1/event")
    assert ledger.chain_head == events[-1]["event_sha3_256"]


def test_event_payload_stores_decimals_as_strings(ledger):
    assert ledger.events[1]["payload"]["delta"] == "12.34"


def test_naive_clock_rejected():
    led = PQCAuditLedger.from_seed(SEED, clock=lambda: datetime(2026, 12, 5))
    with pytest.raises(ValueError):
        led.append_event("X", {})


# --- VAT seal ---------------------------------------------------------------------------------

def test_vat_seal_references_chain_event(ledger):
    seal = ledger.vat_seal
    event = ledger.events[seal["event_seq"]]
    assert event["event_type"] == "VAT_RETURN_SEALED"
    assert seal["event_sha3_256"] == event["event_sha3_256"]
    assert seal["snapshot"]["vat_return"]["box_5"] == "2449.60"
    assert seal["snapshot_sha3_256"] == hashlib.sha3_256(canonical_json(seal["snapshot"])).hexdigest()
    assert len(base64.b64decode(seal["signature_b64"])) == SIGNATURE_BYTES


# --- offline bundle -------------------------------------------------------------------------

def test_bundle_is_self_contained_json(ledger):
    bundle = export_offline_bundle(ledger)
    text = json.dumps(bundle)
    assert json.loads(text) == bundle
    for key in ("public_key_b64", "algorithm", "events", "vat_seal"):
        assert key in bundle
    assert bundle["algorithm"] == ALGORITHM


def test_verify_offline_bundle_valid(bundle):
    result = verify_offline_bundle(bundle)
    assert set(result) == RESULT_KEYS
    assert result == {
        "valid": True,
        "offline_verified": True,
        "algorithm": "FIPS-204-ML-DSA-65",
        "verified_events": 4,
        "public_key_bytes": 1952,
        "signature_bytes": 3309,
        "first_failure": None,
    }


def test_verify_without_ledger_object_from_serialized_text(ledger):
    text = json.dumps(ledger.export_offline_bundle(), sort_keys=True)
    fingerprint = ledger.public_key_fingerprint
    del ledger
    assert verify_offline_bundle(json.loads(text), expected_public_key_fingerprint=fingerprint)["valid"]


def test_ledger_self_verify_and_empty_ledger():
    assert PQCAuditLedger.from_seed(SEED).verify()["valid"]
    result = verify_offline_bundle(PQCAuditLedger.from_seed(SEED).export_offline_bundle())
    assert result["valid"] and result["verified_events"] == 0


# --- tamper detection --------------------------------------------------------------------

@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_tamper_test_one_penny_breaks_chain_and_signature(bundle, index):
    report = tamper_test(bundle, index)
    assert report["tamper_detected"] is True
    assert report["sha3_chain_broken"] is True
    assert report["signature_invalid"] is True
    assert report["signature_error"] == "InvalidSignature"
    assert Decimal(report["tampered_amount"]) - Decimal(report["original_amount"]) == Decimal("0.01")
    assert report["naive_tamper_verification"]["valid"] is False
    assert "event_sha3_256 mismatch" in report["naive_tamper_verification"]["first_failure"]
    assert report["naive_tamper_verification"]["verified_events"] == index
    forged = report["forged_hash_verification"]
    assert forged["valid"] is False
    assert forged["first_failure"] == f"event[{index}]: ML-DSA-65 InvalidSignature"
    if index < 3:
        assert report["next_link_broken"] is True
    else:
        assert report["next_link_broken"] is None
    assert verify_offline_bundle(bundle)["valid"], "tamper_test must not mutate the input bundle"


def test_tamper_test_targets_vat_snapshot_amount(bundle):
    report = tamper_test(bundle, 2)
    assert report["field"].startswith("payload.snapshot.")
    assert report["tamper_detected"]


def test_tamper_test_raises_without_monetary_field():
    led = PQCAuditLedger.from_seed(SEED)
    led.append_event("NOTE", {"text": "no amounts"})
    with pytest.raises(ValueError):
        tamper_test(led.export_offline_bundle(), 0)
    with pytest.raises(IndexError):
        tamper_test(led.export_offline_bundle(), 5)


def test_forged_hash_raises_invalid_signature_directly(bundle):
    event = copy.deepcopy(bundle["events"][1])
    event["payload"]["delta"] = "12.35"
    body = {k: v for k, v in event.items() if k not in ("event_sha3_256", "signature_b64")}
    public_key = MLDSA65PublicKey.from_public_bytes(base64.b64decode(bundle["public_key_b64"]))
    with pytest.raises(InvalidSignature):
        public_key.verify(base64.b64decode(event["signature_b64"]), canonical_json(body), b"ALFRD-PQC-AUDIT-SEAL/v1/event")


def test_vat_seal_snapshot_tamper_detected(bundle):
    bundle["vat_seal"]["snapshot"]["vat_return"]["box_5"] = "2449.61"
    result = verify_offline_bundle(bundle)
    assert not result["valid"]
    assert "snapshot_sha3_256 mismatch" in result["first_failure"]


def test_stripped_vat_seal_detected(bundle):
    bundle["vat_seal"] = None
    result = verify_offline_bundle(bundle)
    assert not result["valid"]
    assert result["first_failure"] == "head_seal: vat_seal missing, stale or substituted"


def test_stale_vat_seal_detected(ledger):
    stale = ledger.vat_seal
    ledger.seal_vat_return({**vat_return(), "box_5": Decimal("2500.00")}, working_papers(), period="2026-Q3")
    bundle = ledger.export_offline_bundle()
    assert verify_offline_bundle(bundle)["valid"]
    bundle["vat_seal"] = stale
    result = verify_offline_bundle(bundle)
    assert not result["valid"]
    assert result["first_failure"] == "head_seal: vat_seal missing, stale or substituted"


def test_truncated_bundle_detected_by_head_seal(bundle):
    bundle["events"].pop()
    result = verify_offline_bundle(bundle)
    assert not result["valid"]
    assert result["verified_events"] == 3
    assert "head_seal" in result["first_failure"]


def test_reordered_events_detected(bundle):
    bundle["events"][0], bundle["events"][1] = bundle["events"][1], bundle["events"][0]
    result = verify_offline_bundle(bundle)
    assert not result["valid"] and result["verified_events"] == 0


def test_swapped_public_key_detected(bundle):
    other = PQCAuditLedger.generate()
    bundle["public_key_b64"] = other.public_key_b64
    bundle["public_key_fingerprint"] = other.public_key_fingerprint
    result = verify_offline_bundle(bundle)
    assert not result["valid"]
    assert "public_key_fingerprint mismatch" in result["first_failure"]


def test_resigned_by_attacker_rejected_when_signer_pinned(ledger):
    attacker = PQCAuditLedger.generate()
    attacker.append_event("RECONCILIATION_MATCH", {"delta": Decimal("0.00")})
    forged = attacker.export_offline_bundle()
    assert verify_offline_bundle(forged)["valid"]
    pinned = verify_offline_bundle(forged, expected_public_key_fingerprint=ledger.public_key_fingerprint)
    assert not pinned["valid"]
    assert "pinned trust anchor" in pinned["first_failure"]


def test_cross_context_signature_replay_rejected(bundle):
    bundle["head_seal"]["signature_b64"] = bundle["events"][-1]["signature_b64"]
    result = verify_offline_bundle(bundle)
    assert result["first_failure"] == "head_seal: ML-DSA-65 InvalidSignature"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update(algorithm="ECDSA-P256"),
        lambda b: b.update(public_key_b64="not base64!!"),
        lambda b: b.update(public_key_b64=base64.b64encode(b"\x00" * 32).decode()),
        lambda b: b["events"][0].update(signature_b64=base64.b64encode(b"\x00" * 10).decode()),
        lambda b: b["events"][0]["payload"].update(delta=0.0),
        lambda b: b["events"][1].pop("prev_sha3_256"),
        lambda b: b.update(events="nope"),
        lambda b: b.pop("head_seal"),
    ],
)
def test_malformed_bundles_never_verify(bundle, mutate):
    mutate(bundle)
    result = verify_offline_bundle(bundle)
    assert set(result) == RESULT_KEYS
    assert result["valid"] is False
    assert result["offline_verified"] is True
    assert result["first_failure"]


def test_network_guard_is_active():
    with pytest.raises(NetworkAccessError):
        socket.create_connection(("example.com", 443))
