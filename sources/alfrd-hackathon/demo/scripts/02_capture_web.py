#!/usr/bin/env python3
"""Capture 1920x1080 web scenes via Playwright + DOM boundingBox telemetry + CFR 60fps ffmpeg transcode.

In `--dry-run` mode, if `http://localhost:5173` (or `--url`) is unavailable, generates a clean
1920x1080 60fps CFR FinOps placeholder clip via ffmpeg so downstream Remotion mastering succeeds.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_STORYBOARD = REPO_ROOT / "demo" / "storyboard.json"
DEFAULT_BUILD_DIR = REPO_ROOT / "demo" / "build"
DEFAULT_WEB_URL = "http://localhost:5173"


def is_url_reachable(url: str, timeout_s: float = 1.5) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= resp.status < 500
    except Exception:
        return False


def transcode_to_cfr60(src_video: Path, dst_mp4: Path) -> None:
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src_video),
            "-vf",
            "fps=60,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0B0F17",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "60",
            "-an",
            str(dst_mp4),
        ],
        check=True,
    )


def generate_placeholder_clip(dst_mp4: Path, duration_s: float) -> None:
    """Generate a deterministic 1920x1080 60fps CFR FinOps slate clip via ffmpeg."""
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = max(1.0, float(duration_s))
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#0B0F17:s=1920x1080:r=60:d={dur:.2f}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "60",
            "-an",
            str(dst_mp4),
        ],
        check=True,
    )


def compute_zoom_from_bbox(
    bbox: dict[str, float] | None,
    fallback_targets: list[dict[str, Any]],
    width: int = 1920,
    height: int = 1080,
) -> list[dict[str, Any]]:
    if not bbox or bbox.get("width", 0) <= 0 or bbox.get("height", 0) <= 0:
        return fallback_targets
    cx = min(0.9, max(0.1, (bbox["x"] + bbox["width"] / 2.0) / float(width)))
    cy = min(0.9, max(0.1, (bbox["y"] + bbox["height"] / 2.0) / float(height)))
    base = dict(fallback_targets[0]) if fallback_targets else {"frame": 180, "scale": 1.35, "holdFrames": 180}
    base["x"] = round(cx, 4)
    base["y"] = round(cy, 4)
    return [base] + list(fallback_targets[1:])


def capture_scene_playwright(
    *,
    base_url: str,
    scene: dict[str, Any],
    duration_s: float,
    dst_mp4: Path,
) -> list[dict[str, Any]]:
    from playwright.sync_api import sync_playwright  # type: ignore

    web_path = scene.get("webPath", "/")
    target_url = base_url.rstrip("/") + web_path
    wait_selector = scene.get("webWaitSelector", "main")
    action = scene.get("webAction")

    with tempfile.TemporaryDirectory() as tmp_dir:
        raw_dir = Path(tmp_dir)
        bbox: dict[str, float] | None = None

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(raw_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = context.new_page()
            page.goto(target_url, wait_until="domcontentloaded", timeout=15000)
            try:
                page.wait_for_selector(wait_selector, timeout=4000)
            except Exception:
                pass

            if action == "ingest_this_week":
                btn = page.locator("button:has-text('Ingest')").first
                try:
                    if btn.is_visible(timeout=1500):
                        btn.click()
                except Exception:
                    pass

            # Collect DOM boundingBox telemetry on primary card/panel for Remotion zoom
            for sel in ("[data-demo-focus]", "section", "table", "main"):
                try:
                    loc = page.locator(sel).first
                    if loc.is_visible(timeout=500):
                        box = loc.bounding_box()
                        if box:
                            bbox = box
                            break
                except Exception:
                    continue

            page.wait_for_timeout(int(max(1.0, duration_s) * 1000))
            video = page.video
            context.close()
            browser.close()
            raw_webm = Path(video.path()) if video else next(raw_dir.glob("*.webm"))

        transcode_to_cfr60(raw_webm, dst_mp4)

    return compute_zoom_from_bbox(bbox, scene.get("zoomTargets", []))


def process_web_captures(
    *,
    storyboard_path: Path,
    build_dir: Path,
    base_url: str,
    dry_run: bool,
    scene_filter: str | None = None,
) -> list[dict[str, Any]]:
    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    clips_dir = build_dir / "clips"
    audio_dir = build_dir / "audio"
    clips_dir.mkdir(parents=True, exist_ok=True)

    reachable = is_url_reachable(base_url)
    if not reachable and not dry_run:
        raise RuntimeError(f"Web UI not reachable at {base_url}; start frontend or pass --dry-run")

    results: list[dict[str, Any]] = []
    for scene in storyboard["scenes"]:
        scene_id = scene["id"]
        if scene_filter and scene_id != scene_filter:
            continue
        if scene.get("layout") in ("card", "ios") or not scene.get("webPath"):
            continue

        duration_s = float(scene.get("targetSeconds", 14))
        audio_meta = audio_dir / f"{scene_id}.json"
        if audio_meta.is_file():
            dur_ms = int(json.loads(audio_meta.read_text(encoding="utf-8")).get("durationMs", 0))
            if dur_ms > 0:
                duration_s = max(duration_s, dur_ms / 1000.0)

        out_mp4 = clips_dir / f"{scene_id}_web.mp4"
        out_meta = clips_dir / f"{scene_id}_web.json"
        zoom_targets = list(scene.get("zoomTargets", []))

        if reachable:
            try:
                zoom_targets = capture_scene_playwright(
                    base_url=base_url,
                    scene=scene,
                    duration_s=duration_s,
                    dst_mp4=out_mp4,
                )
                mode = "playwright"
            except Exception as exc:
                if not dry_run:
                    raise
                print(f"[02_capture_web] {scene_id}: Playwright fallback ({exc}); generating placeholder")
                generate_placeholder_clip(out_mp4, duration_s)
                mode = "placeholder"
        else:
            print(f"[02_capture_web] {scene_id}: {base_url} unavailable (--dry-run); generating placeholder ({duration_s:.1f}s)")
            generate_placeholder_clip(out_mp4, duration_s)
            mode = "placeholder"

        meta = {
            "id": scene_id,
            "mode": mode,
            "webVideoPath": f"clips/{scene_id}_web.mp4",
            "zoomTargets": zoom_targets,
        }
        out_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        results.append(meta)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture 1920x1080 60fps web clips for demo scenes.")
    parser.add_argument("--storyboard", type=Path, default=DEFAULT_STORYBOARD)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_BUILD_DIR)
    parser.add_argument("--url", type=str, default=DEFAULT_WEB_URL)
    parser.add_argument("--scene", type=str, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    process_web_captures(
        storyboard_path=args.storyboard,
        build_dir=args.out_dir,
        base_url=args.url,
        dry_run=args.dry_run,
        scene_filter=args.scene,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
