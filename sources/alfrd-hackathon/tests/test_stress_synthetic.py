"""Seeded synthetic stress tests: random money strings through parse_money, and random API traffic. Driven by scripts/stress_loop.py.

    STRESS_SEED=42 STRESS_CASES=200 python -m pytest tests/test_stress_synthetic.py -q

Every case id carries the seed, so a failure is reproducible with the same STRESS_SEED.
"""
from __future__ import annotations

import json
import os
import random
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.api.main import app  # noqa: E402
from backend.engine.workspace import reset_workspace  # noqa: E402
from backend.ingest.common import parse_money  # noqa: E402

SEED = int(os.environ.get("STRESS_SEED", "1234"))
CASES = int(os.environ.get("STRESS_CASES", "25"))
IDS = [f"seed{SEED}-case{i}" for i in range(CASES)]


def rng_for(case: int, salt: str) -> random.Random:
    return random.Random(f"{SEED}:{case}:{salt}")


def pence(rng: random.Random, lo: int, hi: int) -> Decimal:
    return Decimal(rng.randint(lo, hi)) / 100


# ------------------------------------------------------------------ money parsing
@pytest.mark.parametrize("case", range(CASES), ids=IDS)
def test_money_formats_roundtrip(case):
    rng = rng_for(case, "money")
    for _ in range(200):
        v = pence(rng, -10_000_000_00, 10_000_000_00)
        a = f"{abs(v):,.2f}"
        variants = [f"{v}", f"£{a}" if v >= 0 else f"-£{a}", f"({a})" if v < 0 else a]
        for raw in variants:
            assert parse_money(raw) == v, raw


# ------------------------------------------------------------------ API traffic
def find_floats(obj) -> bool:
    if isinstance(obj, float):
        return True
    if isinstance(obj, dict):
        return any(find_floats(v) for v in obj.values())
    if isinstance(obj, list):
        return any(find_floats(v) for v in obj)
    return False


@pytest.fixture
def client(monkeypatch):
    for k in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "N8N_WEBHOOK_URL"):
        monkeypatch.delenv(k, raising=False)  # keep integrations in dry_run: no network
    reset_workspace()
    yield TestClient(app, raise_server_exceptions=False)
    reset_workspace()


def _random_request(rng: random.Random, exc_ids: list[str]) -> tuple[str, str, dict | None, set[int]]:
    period = rng.choice(["Q2", "Q3", "Q3", "Q4"])
    bad_period = period == "Q4"
    pick = rng.randrange(4)
    if pick == 0:
        box = rng.randint(-2, 12)
        want = {422} if bad_period else ({200} if 1 <= box <= 9 else {404})
        return "GET", f"/api/close/vat-box/{box}?period={period}", None, want
    if pick == 1:
        exc = rng.choice(exc_ids + ["EXC-NOPE", "x" * 50])
        decision = rng.choice(["approve", "flag", "chase", "delete"])
        want = {422} if decision == "delete" else ({200} if exc in exc_ids else {404})
        return "POST", f"/api/exceptions/{exc}/decide", {"decision": decision, "note": "stress"}, want
    if pick == 2:
        body = {"monthly_kg": rng.randint(-100, 25_000),
                "price_per_kg": rng.choice(["16.50", "0", "999.99", "abc", "1e5", 1.5, 12]),
                "payment_terms_days": rng.randint(-5, 130), "upfront_deposit_pct": rng.randint(-5, 105),
                "credit_facility_gbp": rng.choice(["0", "5000.00", "-1", 2500])}
        return "POST", "/api/advise/steamline-sim", body, {200, 422}
    return "GET", f"/api/close/summary?period={period}", None, {422} if bad_period else {200}


@pytest.mark.parametrize("case", range(CASES), ids=IDS)
def test_random_api_traffic(client, case):
    rng = rng_for(case, "api")
    baseline = client.get("/api/close/summary?period=Q2").text
    exc_ids = [e["id"] for e in client.get("/api/exceptions").json()]
    for _ in range(rng.randint(5, 25)):
        method, url, body, want = _random_request(rng, exc_ids)
        r = client.request(method, url, json=body)
        assert r.status_code in want, f"{method} {url} {body} -> {r.status_code}: {r.text[:300]}"
        if r.status_code == 200:
            assert not find_floats(json.loads(r.text)), f"float in {method} {url}"
    assert client.get("/api/close/summary?period=Q3").text == client.get("/api/close/summary?period=Q3").text
    reset_workspace()
    assert client.get("/api/close/summary?period=Q2").text == baseline, "reset_workspace did not restore Q2"
