"""Post-Quantum Audit Seal: NIST FIPS 204 ML-DSA-65 signatures over a SHA3-256 hash chain.

Every audit event is serialised to canonical JSON, hashed with SHA3-256, linked to the
previous event's hash and signed with ML-DSA-65 (CRYSTALS-Dilithium3). A VAT return /
working papers snapshot can be sealed into the chain. ``export_offline_bundle`` produces a
self-contained JSON document that ``verify_offline_bundle`` checks with nothing but the
embedded raw public key: no network, no KMS, no external trust service.

Requires ``cryptography>=48.0.0``.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import os
import re
import threading
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey, MLDSA65PublicKey

ALGORITHM = "FIPS-204-ML-DSA-65"
HASH_ALGORITHM = "SHA3-256"
BUNDLE_FORMAT = "alfrd-pqc-audit-bundle/v1"
PUBLIC_KEY_BYTES = 1952
SIGNATURE_BYTES = 3309
SEED_BYTES = 32
GENESIS_PREV_SHA3_256 = "0" * 64
VAT_SEAL_EVENT_TYPE = "VAT_RETURN_SEALED"

# FIPS 204 context strings give domain separation, so a signature produced for one record
# type can never be replayed as a valid signature for another.
_CTX_EVENT = b"ALFRD-PQC-AUDIT-SEAL/v1/event"
_CTX_VAT_SEAL = b"ALFRD-PQC-AUDIT-SEAL/v1/vat-seal"
_CTX_HEAD = b"ALFRD-PQC-AUDIT-SEAL/v1/head"

_EVENT_SIGNED_FIELDS = (
    "seq",
    "timestamp",
    "event_type",
    "actor",
    "payload",
    "prev_sha3_256",
    "algorithm",
    "public_key_fingerprint",
)
_VAT_SEAL_SIGNED_FIELDS = (
    "event_seq",
    "event_sha3_256",
    "snapshot_sha3_256",
    "sealed_at",
    "algorithm",
    "public_key_fingerprint",
)
_HEAD_SIGNED_FIELDS = (
    "event_count",
    "chain_head_sha3_256",
    "vat_seal_event_sha3_256",
    "algorithm",
    "public_key_fingerprint",
)
_MONEY_RE = re.compile(r"^-?\d+(\.\d+)?$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class CanonicalJSONError(TypeError):
    """Raised when a value cannot be serialised deterministically (e.g. a float)."""


def _normalize(value: Any, path: str = "$") -> Any:
    if isinstance(value, float):
        raise CanonicalJSONError(f"float at {path} is not allowed; use decimal.Decimal or str")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise CanonicalJSONError(f"non-finite Decimal at {path}")
        return format(value, "f")
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise CanonicalJSONError(f"naive datetime at {path}; attach a timezone")
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalJSONError(f"non-string key {key!r} at {path}")
            out[key] = _normalize(item, f"{path}.{key}")
        return out
    if isinstance(value, (list, tuple)):
        return [_normalize(item, f"{path}[{i}]") for i, item in enumerate(value)]
    raise CanonicalJSONError(f"unsupported type {type(value).__name__} at {path}")


def canonical_json(value: Any) -> bytes:
    """Deterministic UTF-8 JSON: sorted keys, no whitespace, Decimals as strings, floats rejected."""
    return json.dumps(
        _normalize(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha3_256_hex(data: bytes) -> str:
    return hashlib.sha3_256(data).hexdigest()


def _b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)


def _utc_timestamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime")
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _subset(record: dict, fields: tuple[str, ...]) -> dict:
    return {field: record[field] for field in fields}


def _fingerprint(raw_public_key: bytes) -> str:
    return sha3_256_hex(raw_public_key)


class PQCAuditLedger:
    """Append-only, hash-chained, ML-DSA-65-signed audit ledger."""

    def __init__(
        self,
        private_key: MLDSA65PrivateKey | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._private_key = private_key if private_key is not None else MLDSA65PrivateKey.generate()
        self._public_key = self._private_key.public_key()
        self._public_raw = self._public_key.public_bytes_raw()
        if len(self._public_raw) != PUBLIC_KEY_BYTES:
            raise ValueError(f"unexpected ML-DSA-65 public key length {len(self._public_raw)}")
        self._fingerprint = _fingerprint(self._public_raw)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._events: list[dict] = []
        self._vat_seal: dict | None = None
        self._lock = threading.Lock()

    @classmethod
    def generate(cls, *, clock: Callable[[], datetime] | None = None) -> "PQCAuditLedger":
        return cls(MLDSA65PrivateKey.generate(), clock=clock)

    @classmethod
    def from_seed(cls, seed: bytes, *, clock: Callable[[], datetime] | None = None) -> "PQCAuditLedger":
        if len(seed) != SEED_BYTES:
            raise ValueError(f"ML-DSA-65 seed must be {SEED_BYTES} bytes")
        return cls(MLDSA65PrivateKey.from_seed_bytes(seed), clock=clock)

    @classmethod
    def load_seed_file(cls, path: str | os.PathLike, *, clock: Callable[[], datetime] | None = None) -> "PQCAuditLedger":
        return cls.from_seed(Path(path).read_bytes(), clock=clock)

    def save_seed_file(self, path: str | os.PathLike) -> None:
        """Write the 32-byte private seed with 0600 permissions. Never commit this file."""
        fd = os.open(os.fspath(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(self.private_seed_bytes())

    def private_seed_bytes(self) -> bytes:
        return self._private_key.private_bytes_raw()

    @property
    def public_key_bytes(self) -> bytes:
        return self._public_raw

    @property
    def public_key_b64(self) -> str:
        return _b64e(self._public_raw)

    @property
    def public_key_fingerprint(self) -> str:
        return self._fingerprint

    @property
    def events(self) -> list[dict]:
        return copy.deepcopy(self._events)

    @property
    def chain_head(self) -> str:
        return self._events[-1]["event_sha3_256"] if self._events else GENESIS_PREV_SHA3_256

    @property
    def vat_seal(self) -> dict | None:
        return copy.deepcopy(self._vat_seal)

    def append_event(self, event_type: str, payload: Any, *, actor: str = "system") -> dict:
        if not event_type or not isinstance(event_type, str):
            raise ValueError("event_type must be a non-empty string")
        normalized_payload = _normalize(payload, "$.payload")
        with self._lock:
            return copy.deepcopy(self._append_locked(event_type, normalized_payload, actor))

    def _append_locked(self, event_type: str, normalized_payload: Any, actor: str) -> dict:
        body = {
            "seq": len(self._events),
            "timestamp": _utc_timestamp(self._clock()),
            "event_type": event_type,
            "actor": actor,
            "payload": normalized_payload,
            "prev_sha3_256": self.chain_head,
            "algorithm": ALGORITHM,
            "public_key_fingerprint": self._fingerprint,
        }
        message = canonical_json(body)
        event = {
            **body,
            "event_sha3_256": sha3_256_hex(message),
            "signature_b64": _b64e(self._private_key.sign(message, _CTX_EVENT)),
        }
        self._events.append(event)
        return event

    def seal_vat_return(
        self,
        vat_return: dict,
        working_papers: Any = None,
        *,
        period: str | None = None,
        actor: str = "system",
    ) -> dict:
        """Seal a VAT return + working papers snapshot into the chain and sign the seal."""
        snapshot = _normalize({"vat_return": vat_return, "working_papers": working_papers}, "$.snapshot")
        snapshot_sha3 = sha3_256_hex(canonical_json(snapshot))
        payload = {"period": period, "snapshot": snapshot, "snapshot_sha3_256": snapshot_sha3}
        with self._lock:
            event = self._append_locked(VAT_SEAL_EVENT_TYPE, payload, actor)
            seal = {
                "event_seq": event["seq"],
                "event_sha3_256": event["event_sha3_256"],
                "snapshot_sha3_256": snapshot_sha3,
                "sealed_at": event["timestamp"],
                "algorithm": ALGORITHM,
                "public_key_fingerprint": self._fingerprint,
            }
            seal["signature_b64"] = _b64e(
                self._private_key.sign(canonical_json(_subset(seal, _VAT_SEAL_SIGNED_FIELDS)), _CTX_VAT_SEAL)
            )
            seal["snapshot"] = copy.deepcopy(snapshot)
            self._vat_seal = seal
            return copy.deepcopy(seal)

    def export_offline_bundle(self) -> dict:
        """Self-contained, JSON-serialisable bundle verifiable with zero network access."""
        with self._lock:
            head = {
                "event_count": len(self._events),
                "chain_head_sha3_256": self.chain_head,
                "vat_seal_event_sha3_256": self._vat_seal["event_sha3_256"] if self._vat_seal else None,
                "algorithm": ALGORITHM,
                "public_key_fingerprint": self._fingerprint,
            }
            head["signature_b64"] = _b64e(self._private_key.sign(canonical_json(head), _CTX_HEAD))
            return {
                "format": BUNDLE_FORMAT,
                "algorithm": ALGORITHM,
                "hash_algorithm": HASH_ALGORITHM,
                "public_key_b64": self.public_key_b64,
                "public_key_fingerprint": self._fingerprint,
                "public_key_bytes": PUBLIC_KEY_BYTES,
                "signature_bytes": SIGNATURE_BYTES,
                "events": copy.deepcopy(self._events),
                "vat_seal": copy.deepcopy(self._vat_seal),
                "head_seal": head,
            }

    def verify(self) -> dict:
        return verify_offline_bundle(self.export_offline_bundle(), expected_public_key_fingerprint=self._fingerprint)


def export_offline_bundle(ledger: PQCAuditLedger) -> dict:
    return ledger.export_offline_bundle()


class _VerificationFailure(Exception):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise _VerificationFailure(message)


def _verify_signature(public_key: MLDSA65PublicKey, signature_b64: Any, message: bytes, context: bytes, where: str) -> None:
    _require(isinstance(signature_b64, str), f"{where}: signature_b64 missing")
    try:
        signature = _b64d(signature_b64)
    except (binascii.Error, ValueError) as exc:
        raise _VerificationFailure(f"{where}: signature_b64 is not valid base64") from exc
    _require(len(signature) == SIGNATURE_BYTES, f"{where}: signature is {len(signature)} bytes, expected {SIGNATURE_BYTES}")
    try:
        public_key.verify(signature, message, context)
    except InvalidSignature as exc:
        raise _VerificationFailure(f"{where}: ML-DSA-65 InvalidSignature") from exc


def _load_public_key(bundle: dict, expected_fingerprint: str | None) -> tuple[MLDSA65PublicKey, str]:
    _require(isinstance(bundle, dict), "bundle: not a JSON object")
    _require(bundle.get("format") == BUNDLE_FORMAT, f"bundle: unsupported format {bundle.get('format')!r}")
    _require(bundle.get("algorithm") == ALGORITHM, f"bundle: algorithm must be {ALGORITHM}")
    try:
        raw = _b64d(bundle["public_key_b64"])
    except (KeyError, TypeError, AttributeError, binascii.Error, ValueError) as exc:
        raise _VerificationFailure("public_key: public_key_b64 missing or not valid base64") from exc
    _require(len(raw) == PUBLIC_KEY_BYTES, f"public_key: {len(raw)} bytes, expected {PUBLIC_KEY_BYTES}")
    fingerprint = _fingerprint(raw)
    _require(bundle.get("public_key_fingerprint") == fingerprint, "public_key: fingerprint does not match key bytes")
    if expected_fingerprint is not None:
        _require(fingerprint == expected_fingerprint, "public_key: fingerprint does not match pinned trust anchor")
    try:
        public_key = MLDSA65PublicKey.from_public_bytes(raw)
    except ValueError as exc:
        raise _VerificationFailure("public_key: invalid ML-DSA-65 public key") from exc
    return public_key, fingerprint


def _verify_event(public_key: MLDSA65PublicKey, fingerprint: str, event: Any, index: int, prev_hash: str) -> str:
    where = f"event[{index}]"
    _require(isinstance(event, dict), f"{where}: not a JSON object")
    missing = [f for f in (*_EVENT_SIGNED_FIELDS, "event_sha3_256", "signature_b64") if f not in event]
    _require(not missing, f"{where}: missing fields {missing}")
    _require(event["seq"] == index, f"{where}: seq {event['seq']!r} out of order")
    _require(event["algorithm"] == ALGORITHM, f"{where}: algorithm must be {ALGORITHM}")
    _require(event["public_key_fingerprint"] == fingerprint, f"{where}: public_key_fingerprint mismatch")
    _require(event["prev_sha3_256"] == prev_hash, f"{where}: prev_sha3_256 does not link to previous event (SHA3-256 chain broken)")
    try:
        message = canonical_json(_subset(event, _EVENT_SIGNED_FIELDS))
    except CanonicalJSONError as exc:
        raise _VerificationFailure(f"{where}: {exc}") from exc
    _require(sha3_256_hex(message) == event["event_sha3_256"], f"{where}: event_sha3_256 mismatch (SHA3-256 chain broken)")
    _verify_signature(public_key, event["signature_b64"], message, _CTX_EVENT, where)
    return event["event_sha3_256"]


def _verify_vat_seal(public_key: MLDSA65PublicKey, fingerprint: str, seal: Any, events: list) -> None:
    _require(isinstance(seal, dict), "vat_seal: not a JSON object")
    missing = [f for f in (*_VAT_SEAL_SIGNED_FIELDS, "signature_b64", "snapshot") if f not in seal]
    _require(not missing, f"vat_seal: missing fields {missing}")
    _require(seal["algorithm"] == ALGORITHM, f"vat_seal: algorithm must be {ALGORITHM}")
    _require(seal["public_key_fingerprint"] == fingerprint, "vat_seal: public_key_fingerprint mismatch")
    seq = seal["event_seq"]
    _require(isinstance(seq, int) and not isinstance(seq, bool) and 0 <= seq < len(events), "vat_seal: event_seq not in chain")
    event = events[seq]
    _require(event["event_type"] == VAT_SEAL_EVENT_TYPE, "vat_seal: referenced event is not a VAT seal")
    _require(event["event_sha3_256"] == seal["event_sha3_256"], "vat_seal: event_sha3_256 does not match chain")
    try:
        snapshot_hash = sha3_256_hex(canonical_json(seal["snapshot"]))
    except CanonicalJSONError as exc:
        raise _VerificationFailure(f"vat_seal: {exc}") from exc
    _require(snapshot_hash == seal["snapshot_sha3_256"], "vat_seal: snapshot_sha3_256 mismatch (snapshot altered)")
    payload = event["payload"]
    _require(
        isinstance(payload, dict) and payload.get("snapshot_sha3_256") == snapshot_hash,
        "vat_seal: snapshot does not match sealed chain event",
    )
    _require(seal["sealed_at"] == event["timestamp"], "vat_seal: sealed_at does not match chain event timestamp")
    message = canonical_json(_subset(seal, _VAT_SEAL_SIGNED_FIELDS))
    _verify_signature(public_key, seal["signature_b64"], message, _CTX_VAT_SEAL, "vat_seal")


def _verify_head(
    public_key: MLDSA65PublicKey, fingerprint: str, head: Any, events: list, chain_head: str, vat_seal: Any
) -> None:
    _require(isinstance(head, dict), "head_seal: missing")
    missing = [f for f in (*_HEAD_SIGNED_FIELDS, "signature_b64") if f not in head]
    _require(not missing, f"head_seal: missing fields {missing}")
    _require(head["event_count"] == len(events), "head_seal: event_count mismatch (events added or truncated)")
    _require(head["chain_head_sha3_256"] == chain_head, "head_seal: chain head mismatch")
    exported_seal_hash = vat_seal["event_sha3_256"] if isinstance(vat_seal, dict) else None
    _require(
        head["vat_seal_event_sha3_256"] == exported_seal_hash,
        "head_seal: vat_seal missing, stale or substituted",
    )
    _require(head["algorithm"] == ALGORITHM and head["public_key_fingerprint"] == fingerprint, "head_seal: key/algorithm mismatch")
    message = canonical_json(_subset(head, _HEAD_SIGNED_FIELDS))
    _verify_signature(public_key, head["signature_b64"], message, _CTX_HEAD, "head_seal")


def verify_offline_bundle(bundle: dict, *, expected_public_key_fingerprint: str | None = None) -> dict:
    """Verify every SHA3-256 link and ML-DSA-65 signature using only the bundle's raw public key.

    Pass ``expected_public_key_fingerprint`` to pin the signer; without it the bundle proves
    integrity relative to its embedded key only.
    """
    verified = 0
    failure: str | None = None
    try:
        public_key, fingerprint = _load_public_key(bundle, expected_public_key_fingerprint)
        events = bundle.get("events")
        _require(isinstance(events, list), "bundle: events must be a list")
        prev_hash = GENESIS_PREV_SHA3_256
        for index, event in enumerate(events):
            prev_hash = _verify_event(public_key, fingerprint, event, index, prev_hash)
            verified += 1
        if bundle.get("vat_seal") is not None:
            _verify_vat_seal(public_key, fingerprint, bundle["vat_seal"], events)
        _verify_head(public_key, fingerprint, bundle.get("head_seal"), events, prev_hash, bundle.get("vat_seal"))
    except _VerificationFailure as exc:
        failure = str(exc)
    except Exception as exc:  # malformed input must never verify
        failure = f"bundle: malformed ({type(exc).__name__}: {exc})"
    return {
        "valid": failure is None,
        "offline_verified": True,
        "algorithm": ALGORITHM,
        "verified_events": verified,
        "public_key_bytes": PUBLIC_KEY_BYTES,
        "signature_bytes": SIGNATURE_BYTES,
        "first_failure": failure,
    }


def _find_money_leaf(value: Any, path: str) -> tuple[str, list] | None:
    if isinstance(value, str) and _MONEY_RE.match(value):
        return path, []
    if isinstance(value, dict):
        for key in sorted(value):
            found = _find_money_leaf(value[key], f"{path}.{key}")
            if found:
                return found[0], [key, *found[1]]
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found = _find_money_leaf(item, f"{path}[{i}]")
            if found:
                return found[0], [i, *found[1]]
    return None


def _add_penny(amount: str) -> str:
    value = Decimal(amount)
    exponent = min(value.as_tuple().exponent, -2)
    return str((value + Decimal("0.01")).quantize(Decimal(1).scaleb(exponent)))


def tamper_test(bundle: dict, event_index: int) -> dict:
    """Add 1p to the first monetary string in ``events[event_index].payload`` and prove detection.

    Two attacks are checked: a naive edit (the stored SHA3-256 no longer matches) and a forger
    who also recomputes ``event_sha3_256`` (the ML-DSA-65 signature raises InvalidSignature,
    and the next event's ``prev_sha3_256`` link breaks).
    """
    events = bundle["events"]
    if not 0 <= event_index < len(events):
        raise IndexError(f"event_index {event_index} out of range")
    original_event = events[event_index]
    found = _find_money_leaf(original_event["payload"], "payload")
    if found is None:
        raise ValueError(f"event[{event_index}] payload has no monetary string to tamper with")
    field_path, keys = found

    naive = copy.deepcopy(bundle)
    target = naive["events"][event_index]["payload"]
    for key in keys[:-1]:
        target = target[key]
    if keys:
        original_amount = target[keys[-1]]
        target[keys[-1]] = _add_penny(original_amount)
    else:
        original_amount = naive["events"][event_index]["payload"]
        naive["events"][event_index]["payload"] = _add_penny(original_amount)
    tampered_event = naive["events"][event_index]
    message = canonical_json(_subset(tampered_event, _EVENT_SIGNED_FIELDS))
    recomputed = sha3_256_hex(message)
    naive_result = verify_offline_bundle(naive)

    forged = copy.deepcopy(naive)
    forged["events"][event_index]["event_sha3_256"] = recomputed
    public_key = MLDSA65PublicKey.from_public_bytes(_b64d(bundle["public_key_b64"]))
    signature_error = None
    try:
        public_key.verify(_b64d(original_event["signature_b64"]), message, _CTX_EVENT)
    except InvalidSignature as exc:
        signature_error = type(exc).__name__
    forged_result = verify_offline_bundle(forged)
    next_link_broken = None
    if event_index + 1 < len(events):
        next_link_broken = events[event_index + 1]["prev_sha3_256"] != recomputed

    sha3_chain_broken = recomputed != original_event["event_sha3_256"]
    signature_invalid = signature_error == "InvalidSignature"
    return {
        "event_index": event_index,
        "field": field_path,
        "original_amount": original_amount,
        "tampered_amount": _add_penny(original_amount),
        "original_event_sha3_256": original_event["event_sha3_256"],
        "tampered_event_sha3_256": recomputed,
        "sha3_chain_broken": sha3_chain_broken,
        "signature_invalid": signature_invalid,
        "signature_error": signature_error,
        "next_link_broken": next_link_broken,
        "naive_tamper_verification": naive_result,
        "forged_hash_verification": forged_result,
        "tamper_detected": sha3_chain_broken
        and signature_invalid
        and not naive_result["valid"]
        and not forged_result["valid"],
    }
