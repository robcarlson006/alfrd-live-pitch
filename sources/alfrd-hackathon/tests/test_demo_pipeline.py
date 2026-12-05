"""Unit and contract tests for the Remotion + ElevenLabs demo pipeline."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STORYBOARD_PATH = REPO_ROOT / "demo" / "storyboard.json"
NARRATE_PATH = REPO_ROOT / "demo" / "scripts" / "01_narrate.py"
CAPTURE_WEB_PATH = REPO_ROOT / "demo" / "scripts" / "02_capture_web.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


narrate_mod = _load_module("demo_01_narrate", NARRATE_PATH)
capture_web_mod = _load_module("demo_02_capture_web", CAPTURE_WEB_PATH)


def test_storyboard_schema_and_judge_requirements() -> None:
    assert STORYBOARD_PATH.is_file()
    sb = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8"))

    assert sb["fps"] == 60
    assert sb["width"] == 1920
    assert sb["height"] == 1080
    assert sb["brand"] == "Countersign"
    assert sb["subtitle"] == "The agent does the work. Fiona countersigns it."

    scenes = sb["scenes"]
    expected_ids = [
        "01_hook_close",
        "02_this_week_ingest",
        "03_trust_shield",
        "04_ios_call",
        "05_pocket_fd",
        "06_audit_practice",
        "07_outro_metrics",
    ]
    assert [s["id"] for s in scenes] == expected_ids

    total_seconds = sum(float(s["targetSeconds"]) for s in scenes)
    assert 90 <= total_seconds <= 119, f"Expected <=119s total, got {total_seconds}s"

    # Scene 4: split layout, iosTab 4, multi-speaker dialogue with narrator + fiona + assure refusal
    s4 = scenes[3]
    assert s4["layout"] == "split"
    assert s4["iosTab"] == 4
    speakers = {turn["speaker"] for turn in s4["dialogue"]}
    assert speakers == {"narrator", "fiona", "assure"}
    assure_text = " ".join(t["text"].lower() for t in s4["dialogue"] if t["speaker"] == "assure")
    assert "refus" in assure_text or "cannot" in assure_text
    assert "countersign" in assure_text

    # Scene 7: outro card with 302+ tests and signature line
    s7 = scenes[6]
    assert s7["layout"] == "card"
    metric_values = " ".join(m["value"] for m in s7["metrics"])
    assert "302+" in metric_values
    assert "The agent does the work. Fiona countersigns it." in s7["narration"]


def test_group_characters_to_words_preserves_speaker_and_bounds() -> None:
    text = "Exact penny."
    chars = list(text)
    starts = [i * 0.1 for i in range(len(chars))]
    ends = [i * 0.1 + 0.08 for i in range(len(chars))]

    words = narrate_mod.group_characters_to_words(chars, starts, ends, speaker="fiona")
    assert len(words) == 2
    assert words[0] == {"text": "Exact", "startMs": 0, "endMs": 480, "speaker": "fiona"}
    assert words[1] == {"text": "penny.", "startMs": 600, "endMs": 1180, "speaker": "fiona"}


def test_merge_dialogue_captions_offset_math() -> None:
    seg1 = ([{"text": "Hello", "startMs": 0, "endMs": 400, "speaker": "narrator"}], 1200)
    seg2 = ([{"text": "Refused.", "startMs": 50, "endMs": 600, "speaker": "assure"}], 2500)
    seg3 = ([{"text": "Hold", "startMs": 100, "endMs": 350, "speaker": "fiona"}], 1000)

    merged, total_ms = narrate_mod.merge_dialogue_captions([seg1, seg2, seg3])
    assert total_ms == 4700
    assert merged == [
        {"text": "Hello", "startMs": 0, "endMs": 400, "speaker": "narrator"},
        {"text": "Refused.", "startMs": 1250, "endMs": 1800, "speaker": "assure"},
        {"text": "Hold", "startMs": 3800, "endMs": 4050, "speaker": "fiona"},
    ]


def test_sha256_cache_hit_skips_synthesis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def fake_dry_run(text: str, speaker: str, out_mp3: Path, fallback_seconds: float):
        calls["count"] += 1
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        out_mp3.write_bytes(b"FAKE_MP3")
        return [{"text": text, "startMs": 0, "endMs": 500, "speaker": speaker}], 500

    monkeypatch.setattr(narrate_mod, "_synthesize_dry_run", fake_dry_run)
    cache_dir = tmp_path / "cache"

    mp3_1, caps_1, dur_1, hit_1 = narrate_mod.synthesize_segment_cached(
        text="Test phrase",
        speaker="narrator",
        voice_id="v1",
        model_id="m1",
        previous_text="prev",
        next_text="next",
        cache_dir=cache_dir,
        dry_run=True,
        api_key=None,
    )
    assert hit_1 is False
    assert calls["count"] == 1
    assert dur_1 == 500

    mp3_2, caps_2, dur_2, hit_2 = narrate_mod.synthesize_segment_cached(
        text="Test phrase",
        speaker="narrator",
        voice_id="v1",
        model_id="m1",
        previous_text="prev",
        next_text="next",
        cache_dir=cache_dir,
        dry_run=True,
        api_key=None,
    )
    assert hit_2 is True
    assert calls["count"] == 1
    assert mp3_1 == mp3_2
    assert caps_1 == caps_2
    assert dur_2 == 500


def test_build_manifest_schema_and_frame_budget(tmp_path: Path) -> None:
    build_dir = tmp_path / "build"
    (build_dir / "audio").mkdir(parents=True)
    (build_dir / "clips").mkdir(parents=True)

    # Create dummy audio & clip files for scene 01 and scene 04
    (build_dir / "audio" / "01_hook_close.mp3").write_bytes(b"mp3")
    (build_dir / "audio" / "01_hook_close.json").write_text(
        json.dumps({"durationMs": 14000, "captions": [{"text": "Hi", "startMs": 0, "endMs": 200, "speaker": "narrator"}]}),
        encoding="utf-8",
    )
    (build_dir / "clips" / "01_hook_close_web.mp4").write_bytes(b"mp4")
    (build_dir / "clips" / "04_ios_call_ios.mp4").write_bytes(b"mp4")

    manifest = narrate_mod.build_manifest(storyboard_path=STORYBOARD_PATH, build_dir=build_dir)
    assert manifest["fps"] == 60
    assert manifest["width"] == 1920
    assert manifest["height"] == 1080
    assert manifest["totalDurationInFrames"] <= 119 * 60
    assert len(manifest["scenes"]) == 7

    s1 = manifest["scenes"][0]
    assert s1["audioPath"] == "audio/01_hook_close.mp3"
    assert s1["webVideoPath"] == "clips/01_hook_close_web.mp4"
    assert s1["iosVideoPath"] is None
    assert s1["captions"][0]["speaker"] == "narrator"

    s4 = manifest["scenes"][3]
    assert s4["layout"] == "split"
    assert s4["iosVideoPath"] == "clips/04_ios_call_ios.mp4"


def test_build_manifest_rejects_over_119s_budget(tmp_path: Path) -> None:
    build_dir = tmp_path / "build"
    (build_dir / "audio").mkdir(parents=True)
    (build_dir / "audio" / "01_hook_close.json").write_text(
        json.dumps({"durationMs": 90000, "captions": []}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="exceeds 119.0s"):
        narrate_mod.build_manifest(storyboard_path=STORYBOARD_PATH, build_dir=build_dir)


def test_compute_zoom_from_bbox() -> None:
    targets = capture_web_mod.compute_zoom_from_bbox(
        {"x": 480.0, "y": 270.0, "width": 960.0, "height": 540.0},
        [{"frame": 180, "x": 0.1, "y": 0.1, "scale": 1.35, "holdFrames": 180}],
    )
    assert targets[0]["x"] == 0.5
    assert targets[0]["y"] == 0.5


def test_demo_files_have_no_hardcoded_home_paths() -> None:
    forbidden = "/" + "Users" + "/"
    for rel in [
        "demo/storyboard.json",
        "demo/run-demo.sh",
        "demo/scripts/01_narrate.py",
        "demo/scripts/02_capture_web.py",
        "demo/scripts/03_capture_ios.sh",
        "demo/scripts/04_master.sh",
    ]:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert forbidden not in text, f"Forbidden hardcoded path in {rel}"
