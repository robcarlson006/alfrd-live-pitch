#!/usr/bin/env python3
"""Generate narration and multi-speaker dialogue audio + word timestamps for demo scenes.

Supports:
  - Live mode: ElevenLabs `/v1/text-to-speech/{voice_id}/with-timestamps` with
    `previous_text` / `next_text` continuity and SHA-256 disk caching.
  - Dry-run mode (`--dry-run`): macOS `say` + `ffmpeg` (with `anullsrc` fallback)
    and deterministic word-level caption timing.
  - Single-scene filtering (`--scene <id>`).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_STORYBOARD = REPO_ROOT / "demo" / "storyboard.json"
DEFAULT_BUILD_DIR = REPO_ROOT / "demo" / "build"

ELEVENLABS_API_BASE = "https://api.elevenlabs.io"
DEFAULT_MODEL_ID = "eleven_multilingual_v2"
DEFAULT_VOICES = {
    "narrator": "JBFqnCBsd6RMkjVDRZzb",
    "fiona": "EXAVITQu4vr4xnSDxMaL",
    "assure": "onwK4e9ZLuTAKqWW03F9",
}
MACOS_SAY_VOICES = {
    "narrator": "Daniel",
    "fiona": "Samantha",
    "assure": "Alex",
}


def load_dotenv_file(path: Path, *, override: bool = False) -> int:
    """Zero-dependency .env loader. Never logs or prints secret values."""
    if not path.is_file():
        return 0
    count = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key or key.startswith("#"):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        if not val:
            continue
        if override or key not in os.environ or not os.environ[key]:
            os.environ[key] = val
            count += 1
    return count


def compute_tts_cache_key(
    *,
    voice_id: str,
    model_id: str,
    text: str,
    previous_text: str | None,
    next_text: str | None,
    mode: str,
) -> str:
    payload = json.dumps(
        {
            "voice_id": voice_id,
            "model_id": model_id,
            "text": text,
            "previous_text": previous_text or "",
            "next_text": next_text or "",
            "mode": mode,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def group_characters_to_words(
    characters: list[str],
    start_times_s: list[float],
    end_times_s: list[float],
    *,
    speaker: str = "narrator",
) -> list[dict[str, Any]]:
    """Group ElevenLabs character-level alignment arrays into word-level captions."""
    if not (len(characters) == len(start_times_s) == len(end_times_s)):
        raise ValueError("Alignment arrays must have equal length")

    captions: list[dict[str, Any]] = []
    buf: list[str] = []
    word_start_ms: int | None = None
    word_end_ms: int | None = None

    for ch, s_sec, e_sec in zip(characters, start_times_s, end_times_s):
        if ch.isspace():
            if buf and word_start_ms is not None and word_end_ms is not None:
                captions.append(
                    {
                        "text": "".join(buf),
                        "startMs": word_start_ms,
                        "endMs": max(word_end_ms, word_start_ms + 1),
                        "speaker": speaker,
                    }
                )
                buf.clear()
                word_start_ms = None
                word_end_ms = None
        else:
            s_ms = int(round(s_sec * 1000))
            e_ms = int(round(e_sec * 1000))
            if word_start_ms is None:
                word_start_ms = s_ms
            word_end_ms = e_ms
            buf.append(ch)

    if buf and word_start_ms is not None and word_end_ms is not None:
        captions.append(
            {
                "text": "".join(buf),
                "startMs": word_start_ms,
                "endMs": max(word_end_ms, word_start_ms + 1),
                "speaker": speaker,
            }
        )

    return captions


def estimate_word_captions(text: str, duration_ms: int, *, speaker: str = "narrator") -> list[dict[str, Any]]:
    """Distribute word timestamps proportionally across duration_ms for dry-run mode."""
    words = [w for w in text.split() if w]
    if not words or duration_ms <= 0:
        return []
    weights = [max(len(w), 1) for w in words]
    total_weight = sum(weights)
    captions: list[dict[str, Any]] = []
    cursor_ms = 0
    for idx, (word, weight) in enumerate(zip(words, weights)):
        if idx == len(words) - 1:
            end_ms = duration_ms
        else:
            span = max(1, int(round(duration_ms * (weight / total_weight))))
            end_ms = min(duration_ms, cursor_ms + span)
        captions.append(
            {
                "text": word,
                "startMs": cursor_ms,
                "endMs": max(end_ms, cursor_ms + 1),
                "speaker": speaker,
            }
        )
        cursor_ms = end_ms
    return captions


def merge_dialogue_captions(
    segments: list[tuple[list[dict[str, Any]], int]],
) -> tuple[list[dict[str, Any]], int]:
    """Shift each dialogue segment's captions by cumulative durationMs."""
    merged: list[dict[str, Any]] = []
    offset_ms = 0
    for seg_captions, seg_duration_ms in segments:
        for cap in seg_captions:
            merged.append(
                {
                    "text": cap["text"],
                    "startMs": int(cap["startMs"]) + offset_ms,
                    "endMs": int(cap["endMs"]) + offset_ms,
                    "speaker": cap.get("speaker", "narrator"),
                }
            )
        offset_ms += int(seg_duration_ms)
    return merged, offset_ms


def probe_duration_ms(audio_path: Path) -> int:
    """Return media duration in milliseconds via ffprobe."""
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    seconds = float(res.stdout.strip())
    return max(1, int(round(seconds * 1000)))


def _synthesize_dry_run(text: str, speaker: str, out_mp3: Path, fallback_seconds: float) -> tuple[list[dict[str, Any]], int]:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_aiff = Path(tmp_dir) / "tts.aiff"
        say_bin = shutil.which("say")
        used_say = False
        if say_bin:
            voice_name = MACOS_SAY_VOICES.get(speaker, "Daniel")
            cmd = [say_bin, "-v", voice_name, "-o", str(tmp_aiff), text]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                # Retry without explicit voice in case local macOS voice isn't installed
                res = subprocess.run([say_bin, "-o", str(tmp_aiff), text], capture_output=True, text=True, check=False)
            if res.returncode == 0 and tmp_aiff.is_file():
                used_say = True

        if used_say:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(tmp_aiff),
                    "-ar",
                    "44100",
                    "-ac",
                    "1",
                    "-b:a",
                    "192k",
                    str(out_mp3),
                ],
                check=True,
            )
        else:
            dur = max(1.0, fallback_seconds)
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=r=44100:cl=mono:d={dur:.2f}",
                    "-b:a",
                    "192k",
                    str(out_mp3),
                ],
                check=True,
            )

    duration_ms = probe_duration_ms(out_mp3)
    captions = estimate_word_captions(text, duration_ms, speaker=speaker)
    return captions, duration_ms


def _synthesize_elevenlabs(
    *,
    api_key: str,
    voice_id: str,
    model_id: str,
    text: str,
    speaker: str,
    previous_text: str | None,
    next_text: str | None,
    out_mp3: Path,
) -> tuple[list[dict[str, Any]], int]:
    url = f"{ELEVENLABS_API_BASE}/v1/text-to-speech/{voice_id}/with-timestamps"
    body: dict[str, Any] = {
        "text": text,
        "model_id": model_id,
    }
    if previous_text:
        body["previous_text"] = previous_text
    if next_text:
        body["next_text"] = next_text

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"ElevenLabs API error {exc.code}: {detail}") from exc

    audio_b64 = payload.get("audio_base64")
    if not audio_b64:
        raise RuntimeError("ElevenLabs response missing audio_base64")

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(base64.b64decode(audio_b64))
    duration_ms = probe_duration_ms(out_mp3)

    alignment = payload.get("normalized_alignment") or payload.get("alignment") or {}
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    if chars and len(chars) == len(starts) == len(ends):
        captions = group_characters_to_words(chars, starts, ends, speaker=speaker)
    else:
        captions = estimate_word_captions(text, duration_ms, speaker=speaker)
    return captions, duration_ms


def synthesize_segment_cached(
    *,
    text: str,
    speaker: str,
    voice_id: str,
    model_id: str,
    previous_text: str | None,
    next_text: str | None,
    cache_dir: Path,
    dry_run: bool,
    api_key: str | None,
    fallback_seconds: float = 4.0,
) -> tuple[Path, list[dict[str, Any]], int, bool]:
    """Synthesize or return cached MP3 + captions. Returns (mp3_path, captions, duration_ms, cache_hit)."""
    mode = "dry_run" if dry_run else "elevenlabs"
    key = compute_tts_cache_key(
        voice_id=voice_id,
        model_id=model_id,
        text=text,
        previous_text=previous_text,
        next_text=next_text,
        mode=mode,
    )
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached_mp3 = cache_dir / f"{key}.mp3"
    cached_meta = cache_dir / f"{key}.json"

    if cached_mp3.is_file() and cached_meta.is_file():
        meta = json.loads(cached_meta.read_text(encoding="utf-8"))
        return cached_mp3, meta["captions"], int(meta["durationMs"]), True

    if dry_run:
        captions, duration_ms = _synthesize_dry_run(text, speaker, cached_mp3, fallback_seconds)
    else:
        if not api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is required when not running with --dry-run")
        captions, duration_ms = _synthesize_elevenlabs(
            api_key=api_key,
            voice_id=voice_id,
            model_id=model_id,
            text=text,
            speaker=speaker,
            previous_text=previous_text,
            next_text=next_text,
            out_mp3=cached_mp3,
        )

    cached_meta.write_text(
        json.dumps({"captions": captions, "durationMs": duration_ms}, indent=2),
        encoding="utf-8",
    )
    return cached_mp3, captions, duration_ms, False


def concat_mp3_segments(segment_paths: list[Path], out_mp3: Path) -> None:
    """Concatenate multiple MP3 files cleanly via ffmpeg concat demuxer."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    if len(segment_paths) == 1:
        shutil.copyfile(segment_paths[0], out_mp3)
        return

    with tempfile.TemporaryDirectory() as tmp_dir:
        list_file = Path(tmp_dir) / "concat.txt"
        lines = [f"file '{p.resolve().as_posix()}'" for p in segment_paths]
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-ar",
                "44100",
                "-ac",
                "1",
                "-b:a",
                "192k",
                str(out_mp3),
            ],
            check=True,
        )


def resolve_voice_id(speaker: str, storyboard_voices: dict[str, str], explicit_voice: str | None = None) -> str:
    if explicit_voice:
        return explicit_voice
    env_override = os.environ.get(f"ELEVENLABS_VOICE_{speaker.upper()}")
    if env_override:
        return env_override
    return storyboard_voices.get(speaker) or DEFAULT_VOICES.get(speaker) or DEFAULT_VOICES["narrator"]


def _scene_full_text(scene: dict[str, Any]) -> str:
    if scene.get("dialogue"):
        return " ".join(turn["text"] for turn in scene["dialogue"])
    return str(scene.get("narration", ""))


def process_storyboard(
    *,
    storyboard_path: Path,
    build_dir: Path,
    dry_run: bool,
    scene_filter: str | None = None,
) -> list[dict[str, Any]]:
    load_dotenv_file(REPO_ROOT / ".env")
    api_key = os.environ.get("ELEVENLABS_API_KEY") or None
    if not dry_run and not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is unset; pass --dry-run or set it in .env")

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    scenes: list[dict[str, Any]] = storyboard["scenes"]
    storyboard_voices: dict[str, str] = storyboard.get("voices", {})
    audio_dir = build_dir / "audio"
    cache_dir = build_dir / ".cache" / "tts"
    audio_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for idx, scene in enumerate(scenes):
        scene_id = scene["id"]
        if scene_filter and scene_id != scene_filter:
            continue

        prev_scene_text = _scene_full_text(scenes[idx - 1]) if idx > 0 else None
        next_scene_text = _scene_full_text(scenes[idx + 1]) if idx + 1 < len(scenes) else None

        out_mp3 = audio_dir / f"{scene_id}.mp3"
        out_meta = audio_dir / f"{scene_id}.json"

        if scene.get("dialogue"):
            turns = scene["dialogue"]
            seg_paths: list[Path] = []
            seg_captions_durations: list[tuple[list[dict[str, Any]], int]] = []
            cache_hits = 0
            for t_idx, turn in enumerate(turns):
                speaker = turn["speaker"]
                text = turn["text"]
                voice_id = resolve_voice_id(speaker, storyboard_voices, turn.get("voiceId"))
                prev_t = turns[t_idx - 1]["text"] if t_idx > 0 else prev_scene_text
                next_t = turns[t_idx + 1]["text"] if t_idx + 1 < len(turns) else next_scene_text
                seg_mp3, seg_caps, seg_dur_ms, hit = synthesize_segment_cached(
                    text=text,
                    speaker=speaker,
                    voice_id=voice_id,
                    model_id=DEFAULT_MODEL_ID,
                    previous_text=prev_t,
                    next_text=next_t,
                    cache_dir=cache_dir,
                    dry_run=dry_run,
                    api_key=api_key,
                    fallback_seconds=max(2.0, float(scene.get("targetSeconds", 12)) / max(len(turns), 1)),
                )
                if hit:
                    cache_hits += 1
                seg_paths.append(seg_mp3)
                seg_captions_durations.append((seg_caps, seg_dur_ms))

            concat_mp3_segments(seg_paths, out_mp3)
            captions, total_ms = merge_dialogue_captions(seg_captions_durations)
            # Re-probe concatenated mp3 to keep audio/caption length exact
            actual_ms = probe_duration_ms(out_mp3)
            print(f"[01_narrate] {scene_id} (dialogue x{len(turns)}, cache_hits={cache_hits}): {actual_ms}ms")
            duration_ms = actual_ms
        else:
            text = str(scene.get("narration", ""))
            speaker = "narrator"
            voice_id = resolve_voice_id(speaker, storyboard_voices, scene.get("voiceId"))
            seg_mp3, captions, duration_ms, hit = synthesize_segment_cached(
                text=text,
                speaker=speaker,
                voice_id=voice_id,
                model_id=DEFAULT_MODEL_ID,
                previous_text=prev_scene_text,
                next_text=next_scene_text,
                cache_dir=cache_dir,
                dry_run=dry_run,
                api_key=api_key,
                fallback_seconds=float(scene.get("targetSeconds", 12)),
            )
            shutil.copyfile(seg_mp3, out_mp3)
            print(f"[01_narrate] {scene_id} (narration, cache_hit={hit}): {duration_ms}ms")

        meta = {
            "id": scene_id,
            "audioPath": f"audio/{scene_id}.mp3",
            "durationMs": duration_ms,
            "captions": captions,
        }
        out_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        results.append(meta)

    return results


def build_manifest(
    *,
    storyboard_path: Path,
    build_dir: Path,
    max_seconds: float = 119.0,
) -> dict[str, Any]:
    """Assemble demo/build/manifest.json conforming to the locked Remotion contract."""
    import math

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    fps = int(storyboard.get("fps", 60))
    width = int(storyboard.get("width", 1920))
    height = int(storyboard.get("height", 1080))
    audio_dir = build_dir / "audio"
    clips_dir = build_dir / "clips"

    manifest_scenes: list[dict[str, Any]] = []
    total_frames = 0

    for scene in storyboard["scenes"]:
        sid = scene["id"]
        layout = scene["layout"]
        audio_rel = f"audio/{sid}.mp3"
        audio_meta_path = audio_dir / f"{sid}.json"
        captions: list[dict[str, Any]] = []
        duration_ms = int(round(float(scene.get("targetSeconds", 14)) * 1000))

        if audio_meta_path.is_file():
            ameta = json.loads(audio_meta_path.read_text(encoding="utf-8"))
            captions = ameta.get("captions", [])
            if int(ameta.get("durationMs", 0)) > 0:
                duration_ms = int(ameta["durationMs"]) + 250  # 250ms tail padding

        duration_frames = max(fps, int(math.ceil((duration_ms / 1000.0) * fps)))
        total_frames += duration_frames

        web_clip = clips_dir / f"{sid}_web.mp4"
        web_meta_path = clips_dir / f"{sid}_web.json"
        web_video_path: str | None = f"clips/{sid}_web.mp4" if web_clip.is_file() else None
        zoom_targets = list(scene.get("zoomTargets", []))
        if web_meta_path.is_file():
            wmeta = json.loads(web_meta_path.read_text(encoding="utf-8"))
            if wmeta.get("zoomTargets"):
                zoom_targets = wmeta["zoomTargets"]

        ios_clip = clips_dir / f"{sid}_ios.mp4"
        ios_video_path: str | None = f"clips/{sid}_ios.mp4" if ios_clip.is_file() else None

        manifest_scenes.append(
            {
                "id": sid,
                "layout": layout,
                "title": scene["title"],
                "badge": scene.get("badge", ""),
                "durationInFrames": duration_frames,
                "audioPath": audio_rel if (build_dir / audio_rel).is_file() else None,
                "webVideoPath": web_video_path,
                "iosVideoPath": ios_video_path,
                "captions": captions,
                "zoomTargets": zoom_targets,
                "metrics": list(scene.get("metrics", [])),
            }
        )

    max_frames = int(round(max_seconds * fps))
    if total_frames > max_frames:
        raise ValueError(
            f"Total manifest duration {total_frames} frames ({total_frames / fps:.2f}s) exceeds {max_seconds}s ({max_frames} frames)"
        )

    manifest = {
        "fps": fps,
        "width": width,
        "height": height,
        "brand": storyboard.get("brand", "Countersign"),
        "subtitle": storyboard.get("subtitle", "The agent does the work. Fiona countersigns it."),
        "totalDurationInFrames": total_frames,
        "scenes": manifest_scenes,
    }
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Synthesize narration & dialogue audio for demo scenes.")
    parser.add_argument("--storyboard", type=Path, default=DEFAULT_STORYBOARD)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_BUILD_DIR)
    parser.add_argument("--scene", type=str, default=None, help="Only process a single scene ID")
    parser.add_argument("--dry-run", action="store_true", help="Use macOS say + ffmpeg instead of ElevenLabs API")
    parser.add_argument("--build-manifest", action="store_true", help="Only build demo/build/manifest.json")
    args = parser.parse_args()

    if args.build_manifest:
        manifest = build_manifest(storyboard_path=args.storyboard, build_dir=args.out_dir)
        print(f"[01_narrate] Wrote manifest.json ({manifest['totalDurationInFrames']} frames / {manifest['totalDurationInFrames'] / manifest['fps']:.2f}s)")
        return 0

    process_storyboard(
        storyboard_path=args.storyboard,
        build_dir=args.out_dir,
        dry_run=args.dry_run,
        scene_filter=args.scene,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
