"""Keane & Keith CloseOS API (Larkhall Coffee Roasters Ltd).

Run from the repo root:
    uvicorn backend.api.main:app --port 8000

All money is serialised as decimal strings. No endpoint performs arithmetic
itself: everything is delegated to backend.engine (Decimal, ROUND_HALF_UP).
"""
from __future__ import annotations

import base64
import mimetypes
import os
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, StrictInt

from backend.engine import trust_shield as T
from backend.engine.advise_engine import profit_to_cash, simulate_steamline
from backend.engine.paths import PACK, REPO_ROOT
from backend.engine.workspace import get_workspace
from backend.integrations.config import ConfigError, load_dotenv_file
from backend.integrations.elevenlabs_client import DEFAULT_TTS_CACHE_DIR, ElevenLabsClient
from backend.integrations.n8n_client import N8nClient
from backend.ingest.practice_triage import get_practice_queue
from backend.ingest.price_audit import audit_price_lists
from backend.ingest.working_papers_export import export_working_papers
from backend.security.pqc_mldsa import PQCAuditLedger, tamper_test, verify_offline_bundle
from backend.voice import (AssureQueryService, TwilioWebhookAdapter, VoiceAuthError, VoiceScopeError,
                           VoiceSessionService, filing_gate)

if "pytest" not in sys.modules and not os.environ.get("PYTEST_CURRENT_TEST"):
    load_dotenv_file(REPO_ROOT / ".env")

app = FastAPI(title="Keane & Keith CloseOS", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _tunnel_serves_only_telephony(request: Request, call_next):
    """Requests arriving via the public phone tunnel (PUBLIC_BASE_URL host) may reach only the signed Twilio webhooks."""
    public_host = (urlsplit(os.environ.get("PUBLIC_BASE_URL", "").strip()).hostname or "").lower()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    if public_host and urlsplit(f"//{host}").hostname == public_host and not request.url.path.startswith("/api/voice/telephony/"):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await call_next(request)


Period = Literal["Q2", "Q3"]


class DecideBody(BaseModel):
    decision: Literal["approve", "flag", "chase"]
    note: str | None = None


class SimBody(BaseModel):
    monthly_kg: int = Field(1400, ge=0, le=20000)
    price_per_kg: StrictInt | str = "16.50"  # decimal string (or whole number); floats rejected
    payment_terms_days: int = Field(60, ge=0, le=120)
    upfront_deposit_pct: int = Field(0, ge=0, le=100)
    credit_facility_gbp: StrictInt | str = "0"


class SignOffBody(BaseModel):
    reviewer: str | None = None
    note: str | None = None


# ---------------------------------------------------------------- 1
@app.get("/api/health")
def health():
    ws = get_workspace()
    return {"status": "ok", "client": "larkhall", "this_week_ingested": ws.this_week_ingested}


# ---------------------------------------------------------------- 2
@app.get("/api/close/summary")
def close_summary(period: Period = "Q3", include_this_week: bool | None = Query(None)):
    return get_workspace().summary(period, include_this_week)


# ---------------------------------------------------------------- 3
@app.get("/api/close/vat-box/{box_num}")
def vat_box(box_num: int, period: Period = "Q3", include_this_week: bool | None = Query(None)):
    if not 1 <= box_num <= 9:
        raise HTTPException(404, "VAT box must be 1-9")
    return get_workspace().vat_box(box_num, period, include_this_week)


# ---------------------------------------------------------------- 4
@app.get("/api/exceptions")
def exceptions(include_this_week: bool | None = Query(None)):
    return get_workspace().exceptions(include_this_week)


# ---------------------------------------------------------------- 5
@app.post("/api/exceptions/{exc_id}/decide")
def decide(exc_id: str, body: DecideBody):
    ws = get_workspace()
    try:
        exc, ev = ws.decide(exc_id, body.decision, body.note)
    except KeyError:
        raise HTTPException(404, f"Unknown exception {exc_id}")
    out = {"exception": exc, "updated_summary": ws.summary(), "audit_event": ev.to_dict()}
    if body.decision == "chase":
        out["escalation"] = _escalate_chase(ws, exc, body.note, ev.event_id)
    return out


def _escalate_chase(ws, exc: dict, note: str | None, decision_event_id: str) -> dict:
    """Send the client chase to n8n (live if N8N_WEBHOOK_URL is set, dry_run otherwise). Always audited."""
    try:
        client = N8nClient()
        result = client.escalate(
            "closeos.client_chase",
            "critical" if exc.get("category") == "security" else "warning",
            exc["title"],
            idempotency_key=f"chase:{exc['id']}:{decision_event_id}",
            details={
                "exception_id": exc["id"],
                "code": exc["code"],
                "amount_gbp": exc["amount_gbp"],
                "vat_at_stake_gbp": exc.get("vat_at_stake_gbp", "0.00"),
                "suggested_action": exc["suggested_action"],
                "note": note or "",
                "chase_to": "Maya Fernandes (WhatsApp)",
            },
            source_refs=[{"source_file": e.get("source_file"), "source_row": e.get("source_row")} for e in exc.get("evidence", [])],
        )
        mode, status, key, http, err = result.mode, result.status, result.idempotency_key, result.http_status, result.error
    except (ConfigError, ValueError) as e:  # bad env config degrades to dry_run, never 500s the decision
        mode, status, key, http, err = "dry_run", "dry_run", f"chase:{exc['id']}:{decision_event_id}", None, f"{type(e).__name__}: {e}"
    action = "n8n_chase_dry_run" if mode == "dry_run" else ("n8n_chase_delivered" if status == "delivered" else "n8n_chase_failed")
    ev = ws.audit.emit("closeos-engine", action, exc["id"], f"n8n:{mode}", "0.00",
                       f"idempotency_key={key}" + (f" http={http}" if http else "") + (f" error={err}" if err else ""))
    return {"mode": mode, "status": status, "idempotency_key": key, "http_status": http, "error": err,
            "audit_event": ev.to_dict()}


# ---------------------------------------------------------------- 6
@app.post("/api/ingest/this-week")
def ingest_this_week():
    ws = get_workspace()
    result, ev = ws.ingest_this_week()
    return {"before_vs_after": result, "audit_event": ev.to_dict()}


# ---------------------------------------------------------------- 7
@app.get("/api/security/alerts")
def security_alerts():
    ws = get_workspace()
    out = []
    for a in T.all_alerts():
        d = a.to_dict()
        if a.category == "prompt_injection" and a.target_ref in ws.released:
            d["status"] = "released_by_reviewer"
        out.append(d)
    return out


# ---------------------------------------------------------------- 8
@app.get("/api/advise/profit-to-cash")
def advise_profit_to_cash():
    ws = get_workspace()
    return profit_to_cash(ws.this_week_ingested, ws.released_f)


# ---------------------------------------------------------------- 9
@app.post("/api/advise/steamline-sim")
def steamline_sim(body: SimBody | None = None):
    b = body or SimBody()
    try:
        return simulate_steamline(b.monthly_kg, str(b.price_per_kg), b.payment_terms_days, b.upfront_deposit_pct, str(b.credit_facility_gbp))
    except (ArithmeticError, ValueError) as exc:
        raise HTTPException(422, f"Invalid simulator input: {exc}")


# ---------------------------------------------------------------- 10
@app.get("/api/audit-log")
def audit_log():
    return [e.to_dict() for e in get_workspace().audit.events()]


# ---------------------------------------------------------------- 11
@app.post("/api/voice/briefing")
def voice_briefing():
    """Morning briefing: real ElevenLabs TTS when ELEVENLABS_API_KEY is set, deterministic dry_run otherwise."""
    ws = get_workspace()
    script = ws.briefing_script()
    env_cache_dir = os.environ.get("ELEVENLABS_TTS_CACHE_DIR")
    if env_cache_dir:
        cache_dir: Path | None = Path(env_cache_dir)
    elif "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        cache_dir = None
    else:
        cache_dir = DEFAULT_TTS_CACHE_DIR
    try:
        result = ElevenLabsClient(cache_dir=cache_dir).text_to_speech(script)
        mode, status, audio, err, digest = result.mode, result.status, result.audio, result.error, result.script_sha256
        cached = bool(getattr(result, "cached", False))
    except ConfigError as e:
        mode, status, audio, err, digest, cached = "dry_run", "dry_run", None, f"ConfigError: {e}", None, False
    live_ok = mode == "live" and status == "ok" and audio
    ws.audit.emit("closeos-engine", "voice_briefing", "elevenlabs" if live_ok else "dry_run",
                  f"tts:{mode}:{status}", "0.00", err or "briefing generated")
    return {
        "script": script,
        "audio_base64": base64.b64encode(audio).decode() if live_ok else None,
        "audio_url": None,
        "mode": "elevenlabs" if live_ok else "dry_run",
        "status": status,
        "script_sha256": digest,
        "cached": cached,
        "error": err,
    }


# ---------------------------------------------------------------- ASSURE Voice (docs/ASSURE-VOICE.md)
# Read-only voice Q&A. Sessions need allowlisted caller + PIN; every query re-checks the Bearer token and client
# scope. Transcripts, PINs and tokens are never logged. Telephone path is optional (503 unless TWILIO_* is set).
MAX_VOICE_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_SUFFIXES = {".webm", ".m4a", ".mp3", ".wav", ".ogg", ".opus", ".mp4", ".aac", ".caf"}
NO_STORE = {"Cache-Control": "no-store"}


class VoiceState:
    def __init__(self, sessions: VoiceSessionService | None = None) -> None:
        self.sessions = sessions or VoiceSessionService()
        self.query = AssureQueryService(self.sessions)
        self.telephony = TwilioWebhookAdapter(self.sessions, self.query)


VOICE = VoiceState()


def reset_voice_state(sessions: VoiceSessionService | None = None) -> VoiceState:
    """Test hook: fresh session store (optionally with an injected clock/config)."""
    global VOICE
    VOICE = VoiceState(sessions)
    return VOICE


class VoiceSessionBody(BaseModel):
    caller_id: str = Field(..., min_length=1, max_length=120)
    pin: str = Field(..., min_length=1, max_length=32)
    channel: Literal["browser", "ios", "telephone"] = "browser"

    def __repr__(self) -> str:  # never leak the PIN
        return f"VoiceSessionBody(caller_id={self.caller_id!r}, channel={self.channel!r})"


class VoiceQueryBody(BaseModel):
    text: str = Field(..., max_length=2000)
    session_id: str | None = Field(None, max_length=64)


@app.exception_handler(VoiceAuthError)
def _voice_auth_error(_: Request, exc: VoiceAuthError):
    return JSONResponse({"detail": str(exc)}, status_code=401, headers={"WWW-Authenticate": "Bearer", **NO_STORE})


@app.exception_handler(VoiceScopeError)
def _voice_scope_error(_: Request, exc: VoiceScopeError):
    return JSONResponse({"detail": str(exc)}, status_code=403, headers=NO_STORE)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise VoiceAuthError("Voice session is not valid. Start a new session.")
    return authorization[7:].strip()


def _voice_session(session_id: str | None, authorization: str | None, **kw):
    token = _bearer(authorization)
    if session_id:
        return VOICE.sessions.authorize(session_id, token, **kw)
    return VOICE.sessions.session_for_token(token)


def _speech_unavailable(provider: str | None = "elevenlabs", mode: str | None = None, status: str = "unavailable") -> dict:
    return {"provider": provider, "mode": mode, "status": status, "audio_url": None, "audio_base64": None,
            "content_type": None}


@app.get("/api/voice/status")
def voice_status():
    tele = VOICE.telephony.configured()
    return {
        "delivery_path": "telephone" if tele else "browser_fallback",
        "telephony_configured": tele,
        "speech_mode": "live" if os.environ.get("ELEVENLABS_API_KEY", "").strip() else "dry_run",
        "read_only": True,
        "auth": {"factors": ["caller_allowlist", "pin"], "dev_pin_in_use": VOICE.sessions.using_dev_pin,
                 "idle_ttl_s": VOICE.sessions.idle_ttl_s, "max_ttl_s": VOICE.sessions.max_ttl_s},
        "active_sessions": VOICE.sessions.active_count(),
    }


@app.get("/api/close/filing-gate")
def close_filing_gate(period: Period = "Q3"):
    return filing_gate(get_workspace(), period)


@app.post("/api/voice/sessions", status_code=201)
def voice_create_session(body: VoiceSessionBody):
    sess, token = VOICE.sessions.create_session(body.caller_id, body.pin, channel=body.channel)
    return JSONResponse({**sess.public(), "token": token, "token_type": "Bearer"}, status_code=201, headers=NO_STORE)


@app.post("/api/voice/query")
def voice_query(body: VoiceQueryBody, authorization: str | None = Header(None)):
    sess = _voice_session(body.session_id, authorization)
    out = VOICE.query.handle(sess, body.text, channel=sess.channel)
    out["speech"] = {"provider": None, "audio_url": None}
    return JSONResponse(out, headers=NO_STORE)


@app.post("/api/voice/ask")
async def voice_ask(
    audio: UploadFile | None = File(None),
    transcript: str | None = Form(None, max_length=2000),
    session_id: str | None = Form(None, max_length=64),
    authorization: str | None = Header(None),
):
    """Browser/iOS path: audio -> ElevenLabs STT -> read-only query -> ElevenLabs TTS. Typed `transcript` is the
    fallback when there is no audio or STT is unavailable. Provider failures never surface internals."""
    sess = _voice_session(session_id, authorization)
    text, stt = "", {"provider": None, "status": "skipped"}
    if audio is not None:
        data = await audio.read(MAX_VOICE_AUDIO_BYTES + 1)
        if len(data) > MAX_VOICE_AUDIO_BYTES:
            raise HTTPException(413, "Audio exceeds 10 MB")
        suffix = Path(audio.filename or "").suffix.lower()
        suffix = suffix if suffix in AUDIO_SUFFIXES else ".webm"
        with tempfile.TemporaryDirectory(prefix="assure-voice-") as tmp:
            path = Path(tmp) / f"question{suffix}"
            path.write_bytes(data)
            try:
                res = ElevenLabsClient(cache_dir=None).speech_to_text(path)
                stt = {"provider": "elevenlabs", "mode": res.mode, "status": res.status}
                if res.status in ("ok", "dry_run"):
                    text = res.text
            except Exception:  # ConfigError, transport bugs: safe fallback, no detail leaked
                stt = {"provider": "elevenlabs", "status": "error"}
    if not text.strip() and transcript and transcript.strip():
        text, stt = transcript.strip(), {**stt, "fallback": "typed_transcript"}
    if not text.strip():
        return JSONResponse({
            "session_id": sess.session_id, "transcript": "", "intent": "stt_unavailable",
            "answer_text": "I couldn't hear that. Please try again or type your question.",
            "scope": {"client_id": sess.active_client, "period": sess.active_period}, "facts": [], "finding_refs": [],
            "evidence_refs": [], "uncertainties": ["Speech-to-text was unavailable for this request."],
            "suggested_follow_up": None, "refused": False, "needs_clarification": True, "filing_gate": None,
            "stt": stt, "speech": _speech_unavailable(),
        }, headers=NO_STORE)

    out = VOICE.query.handle(sess, text, channel=sess.channel)
    out["stt"] = stt
    try:
        tts = ElevenLabsClient(cache_dir=None).text_to_speech(out["answer_text"][:5000])
        if tts.mode == "live" and tts.status == "ok" and tts.audio:
            out["speech"] = {"provider": "elevenlabs", "mode": "live", "status": "ok", "audio_url": None,
                             "audio_base64": base64.b64encode(tts.audio).decode(), "content_type": tts.content_type}
        else:
            out["speech"] = _speech_unavailable(mode=tts.mode, status=tts.status)
    except Exception:
        out["speech"] = _speech_unavailable(status="error")
    return JSONResponse(out, headers=NO_STORE)


@app.post("/api/voice/sessions/{session_id}/end")
def voice_end_session(session_id: str, authorization: str | None = Header(None)):
    sess = _voice_session(session_id, authorization, touch=False, allow_ended=True)
    return JSONResponse(VOICE.sessions.end_session(sess), headers=NO_STORE)


@app.get("/api/voice/sessions/{session_id}/transcript")
def voice_transcript(session_id: str, authorization: str | None = Header(None)):
    """Owner-only: the Bearer token that opened the session is required, even after it has ended."""
    sess = _voice_session(session_id, authorization, touch=False, allow_ended=True)
    return JSONResponse(VOICE.sessions.transcript(sess), headers=NO_STORE)


async def _twilio_params(request: Request) -> tuple[dict[str, str], str]:
    tele = VOICE.telephony
    if not tele.configured():
        raise HTTPException(503, "Telephone path not configured; use the browser fallback (POST /api/voice/ask).")
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    url = tele.public_url(str(request.url), request.url.path)
    if not tele.validate(url, params, request.headers.get("X-Twilio-Signature")):
        raise HTTPException(403, "Invalid webhook signature")
    return params, url


@app.post("/api/voice/telephony/inbound")
async def voice_telephony_inbound(request: Request):
    params, url = await _twilio_params(request)
    return Response(VOICE.telephony.handle_inbound(params, url), media_type="application/xml")


@app.post("/api/voice/telephony/status")
async def voice_telephony_status(request: Request):
    params, _ = await _twilio_params(request)
    return VOICE.telephony.handle_status(params)


# ---------------------------------------------------------------- practice queue (Fiona's Monday queue)
QUEUE_AS_OF = date(2026, 12, 7)  # Monday after the this-week pack (1-4 Dec 2026)


@app.get("/api/practice/queue")
def practice_queue(as_of: date = Query(QUEUE_AS_OF)):
    """Fiona's Monday queue via backend.ingest.practice_triage."""
    payload = get_practice_queue(as_of=as_of)
    for row in payload.get("queue", payload.get("clients", [])):
        if isinstance(row, dict) and not row.get("obligation") and row.get("filing_type"):
            row["obligation"] = row["filing_type"]
    return {"source": "practice_triage", "as_of": payload.get("as_of", as_of.isoformat()), **payload}


# ---------------------------------------------------------------- evidence files (receipt images, PDFs, XML)
@app.get("/api/files/{file_path:path}")
def evidence_file(file_path: str):
    root = PACK.resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file() or target.name.startswith("."):
        raise HTTPException(404, "File not found")
    media = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(target, media_type=media)


# ---------------------------------------------------------------- price-list audit
@app.get("/api/security/price-audit")
def security_price_audit():
    report = audit_price_lists()
    lines = []
    for f in report.findings:
        if f.code != "price_variance":
            continue
        if f.claimed is None or f.verified is None:
            continue
        unit_var = (f.claimed - f.verified).quantize(Decimal("0.01"))
        lines.append(
            {
                "supplier": f.supplier,
                "invoice_id": f.invoice_id,
                "line_description": f.description,
                "agreed_unit_price_gbp": f"{f.verified:.2f}",
                "billed_unit_price_gbp": f"{f.claimed:.2f}",
                "variance_gbp": f"{unit_var:.2f}",
                "status": "overcharge" if unit_var > Decimal("0") else "pass",
                "code": f.code,
                "source_file": f.source_file,
            }
        )
    payload = report.to_dict()
    payload["lines"] = lines
    return payload


# ---------------------------------------------------------------- working papers (.xlsx)
@app.get("/api/exports/working-papers.xlsx")
def export_q3_working_papers():
    ws = get_workspace()
    summary = ws.summary("Q3")
    summary["period"] = "Q3"
    summary["period_key"] = summary["vat_return"]["period_key"]
    summary["vat_return"] = {
        **summary["vat_return"],
        "boxes": [
            {**b, "amount_gbp": str(abs(Decimal(b["amount_gbp"])))} if b["box"] == 5 else b
            for b in summary["vat_return"]["boxes"]
        ],
    }
    summary["exceptions"] = ws.exceptions()
    with tempfile.TemporaryDirectory() as tmp:
        out_path = export_working_papers(summary, Path(tmp) / "Q3-working-papers.xlsx")
        xlsx_bytes = out_path.read_bytes()
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Q3-working-papers.xlsx"'},
    )


# ---------------------------------------------------------------- post-quantum audit seal (FIPS 204 ML-DSA-65)
_DEFAULT_PQC_SEED_PATH = REPO_ROOT / ".local" / "pqc_seed.bin"


def _pqc_seed_path() -> Path:
    raw = os.environ.get("CLOSEOS_PQC_SEED_PATH", "").strip()
    if raw:
        return Path(raw)
    if os.environ.get("VERCEL"):
        return Path(tempfile.gettempdir()) / "pqc_seed.bin"
    return _DEFAULT_PQC_SEED_PATH


def _load_pqc_ledger() -> PQCAuditLedger:
    seed_path = _pqc_seed_path()
    if not seed_path.exists():
        seed_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(os.fspath(seed_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(os.urandom(32))
        except FileExistsError:
            pass
    return PQCAuditLedger.load_seed_file(seed_path)


def _build_pqc_ledger() -> PQCAuditLedger:
    ws = get_workspace()
    ledger = _load_pqc_ledger()
    for ev in ws.audit.events():
        d = ev.to_dict()
        ledger.append_event(ev.action, d, actor=ev.actor)
    summary = ws.summary("Q3")
    ledger.seal_vat_return(
        summary["vat_return"],
        period=summary["vat_return"]["period_key"],
        actor="closeos-engine",
    )
    return ledger


def _expected_pqc_fp(ledger: PQCAuditLedger) -> str:
    """Pinned key (CLOSEOS_PQC_PUBKEY_FP) when set, so a swapped seed file fails verification."""
    return os.environ.get("CLOSEOS_PQC_PUBKEY_FP", "").strip() or ledger.public_key_fingerprint


@app.get("/api/audit/pqc-bundle.json")
def audit_pqc_bundle():
    return _build_pqc_ledger().export_offline_bundle()


@app.post("/api/audit/verify-pqc")
def audit_verify_pqc():
    ledger = _build_pqc_ledger()
    bundle = ledger.export_offline_bundle()
    return verify_offline_bundle(bundle, expected_public_key_fingerprint=_expected_pqc_fp(ledger))


@app.post("/api/audit/tamper-test")
def audit_tamper_test(event_index: int = Query(0, ge=0)):
    bundle = _build_pqc_ledger().export_offline_bundle()
    try:
        return tamper_test(bundle, event_index)
    except (IndexError, ValueError) as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/audit/sign-off")
def audit_sign_off(body: SignOffBody | None = None):
    ws = get_workspace()
    reviewer = (body.reviewer if body and body.reviewer else "Fiona Keane, ACA (Engagement Partner)")
    note = (body.note if body and body.note else "")
    count, ev = ws.audit.sign_off(reviewer=reviewer, note=note)
    ledger = _build_pqc_ledger()
    bundle = ledger.export_offline_bundle()
    verified = verify_offline_bundle(bundle, expected_public_key_fingerprint=_expected_pqc_fp(ledger))
    return {
        "signed_off_by": reviewer,
        "events_signed": count,
        "total_events": len(ws.audit),
        "pqc_verified": bool(verified.get("valid")),
        "audit_event": ev.to_dict(),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
