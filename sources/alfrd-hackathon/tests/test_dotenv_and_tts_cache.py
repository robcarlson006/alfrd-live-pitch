"""Tests for zero-dep .env loader and ElevenLabs TTS disk caching."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import backend.integrations.elevenlabs_client as el  # noqa: E402
from backend.api.main import app  # noqa: E402
from backend.engine.workspace import reset_workspace  # noqa: E402
from backend.integrations.config import load_dotenv_file, sha256_hex  # noqa: E402
from backend.integrations.elevenlabs_client import ElevenLabsClient  # noqa: E402


class FakeTransport:
    def __init__(self, status=200, body=b"ID3cached-mp3", headers=None):
        self.status = status
        self.body = body
        self.headers = headers or {"Content-Type": "audio/mpeg"}
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append(req)
        return self.status, self.headers, self.body


def test_load_dotenv_file_missing(tmp_path):
    assert load_dotenv_file(tmp_path / "does-not-exist.env") == 0


def test_load_dotenv_file_parsing_and_override(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n"
        "# comment line\n"
        "   # indented comment\n"
        "EMPTY_KEY=\n"
        'EMPTY_QUOTED=""\n'
        "EMPTY_SINGLE=''\n"
        "NO_EQUALS_LINE\n"
        'DOUBLE_QUOTED="val-double"\n'
        "SINGLE_QUOTED='val-single'\n"
        "PLAIN_KEY=plain-value\n"
        "EXISTING_KEY=from-file\n",
        encoding="utf-8",
    )

    for k in ("EMPTY_KEY", "EMPTY_QUOTED", "EMPTY_SINGLE", "DOUBLE_QUOTED", "SINGLE_QUOTED", "PLAIN_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EXISTING_KEY", "already-set")

    loaded = load_dotenv_file(env_file)
    assert loaded == 3
    assert "EMPTY_KEY" not in os_environ()
    assert "EMPTY_QUOTED" not in os_environ()
    assert "EMPTY_SINGLE" not in os_environ()
    assert os_environ()["DOUBLE_QUOTED"] == "val-double"
    assert os_environ()["SINGLE_QUOTED"] == "val-single"
    assert os_environ()["PLAIN_KEY"] == "plain-value"
    assert os_environ()["EXISTING_KEY"] == "already-set"

    loaded_override = load_dotenv_file(env_file, override=True)
    assert loaded_override == 4
    assert os_environ()["EXISTING_KEY"] == "from-file"


def os_environ():
    import os

    return os.environ


def test_tts_disk_cache_miss_then_hit(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    fake = FakeTransport(body=b"ID3audio-bytes")
    client = ElevenLabsClient(transport=fake, cache_dir=tmp_path)

    script = "Good morning. Larkhall briefing."
    digest = sha256_hex(script)

    first = client.text_to_speech(script)
    assert first.mode == "live"
    assert first.status == "ok"
    assert first.cached is False
    assert first.audio == b"ID3audio-bytes"
    assert len(fake.requests) == 1

    expected_file = tmp_path / f"{client.voice_id}_{client.tts_model}_{digest}.mp3"
    assert expected_file.is_file()
    assert expected_file.read_bytes() == b"ID3audio-bytes"

    second = client.text_to_speech(script)
    assert second.mode == "live"
    assert second.status == "ok"
    assert second.cached is True
    assert second.http_status == 200
    assert second.content_type == "audio/mpeg"
    assert second.audio == b"ID3audio-bytes"
    assert second.script_sha256 == digest
    assert len(fake.requests) == 1


def test_tts_cache_skips_errors_and_dry_run(tmp_path, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    dry_client = ElevenLabsClient(cache_dir=tmp_path)
    dry_res = dry_client.text_to_speech("Dry run script")
    assert dry_res.mode == "dry_run"
    assert dry_res.cached is False
    assert list(tmp_path.iterdir()) == []

    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    err_fake = FakeTransport(status=500, body=b"server error")
    err_client = ElevenLabsClient(transport=err_fake, cache_dir=tmp_path)
    err_res = err_client.text_to_speech("Error script")
    assert err_res.status == "error"
    assert err_res.cached is False
    assert list(tmp_path.iterdir()) == []


def test_voice_briefing_endpoint_uses_tts_cache_dir(tmp_path, monkeypatch):
    reset_workspace()
    fake = FakeTransport(body=b"ID3briefing-audio")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    monkeypatch.setenv("ELEVENLABS_TTS_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(el, "urllib_transport", fake)

    client = TestClient(app)

    r1 = client.post("/api/voice/briefing")
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["mode"] == "elevenlabs"
    assert j1["status"] == "ok"
    assert j1["cached"] is False
    assert base64.b64decode(j1["audio_base64"]) == b"ID3briefing-audio"
    assert len(fake.requests) == 1

    r2 = client.post("/api/voice/briefing")
    assert r2.status_code == 200
    j2 = r2.json()
    assert j2["mode"] == "elevenlabs"
    assert j2["status"] == "ok"
    assert j2["cached"] is True
    assert base64.b64decode(j2["audio_base64"]) == b"ID3briefing-audio"
    assert len(fake.requests) == 1
    reset_workspace()
