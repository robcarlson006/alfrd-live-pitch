#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
STORYBOARD="${REPO_ROOT}/demo/storyboard.json"
BUILD_DIR="${REPO_ROOT}/demo/build"
CLIPS_DIR="${BUILD_DIR}/clips"
AUDIO_DIR="${BUILD_DIR}/audio"

DRY_RUN=0
SCENE_FILTER=""
TAB_OVERRIDE=""
BUNDLE_ID="${IOS_BUNDLE_ID:-com.keaneandkeith.closeos.companion}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --scene)
      SCENE_FILTER="${2:-}"
      shift 2
      ;;
    --tab)
      TAB_OVERRIDE="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

mkdir -p "${CLIPS_DIR}"

# Discover scenes with iosTab (or layout == ios/split) from storyboard.json
SCENE_ROWS="$(python3 - "${STORYBOARD}" "${SCENE_FILTER}" "${AUDIO_DIR}" <<'PY'
import json, sys
from pathlib import Path

sb = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
scene_filter = sys.argv[2]
audio_dir = Path(sys.argv[3])

for sc in sb.get("scenes", []):
    sid = sc["id"]
    if scene_filter and sid != scene_filter:
        continue
    ios_tab = sc.get("iosTab")
    if ios_tab is None and sc.get("layout") not in ("ios", "split"):
        continue
    dur = float(sc.get("targetSeconds", 20))
    ameta = audio_dir / f"{sid}.json"
    if ameta.is_file():
        ms = int(json.loads(ameta.read_text(encoding="utf-8")).get("durationMs", 0))
        if ms > 0:
            dur = max(dur, ms / 1000.0)
    print(f"{sid}\t{ios_tab if ios_tab is not None else 0}\t{dur:.2f}")
PY
)"

if [[ -z "${SCENE_ROWS}" ]]; then
  echo "[03_capture_ios] No matching iOS scenes found."
  exit 0
fi

BOOTED_SIM=0
if command -v xcrun >/dev/null 2>&1; then
  if xcrun simctl list devices booted 2>/dev/null | grep -q "(Booted)"; then
    BOOTED_SIM=1
  fi
fi

while IFS=$'\t' read -r SCENE_ID IOS_TAB DURATION_S; do
  [[ -z "${SCENE_ID}" ]] && continue
  TARGET_TAB="${TAB_OVERRIDE:-${IOS_TAB}}"
  OUT_MP4="${CLIPS_DIR}/${SCENE_ID}_ios.mp4"

  if [[ "${BOOTED_SIM}" -eq 1 ]]; then
    echo "[03_capture_ios] Recording ${SCENE_ID} on booted simulator (-tab ${TARGET_TAB}, ${DURATION_S}s)..."
    RAW_MOV="$(mktemp -t "${SCENE_ID}_ios_XXXXXX").mov"
    xcrun simctl launch --terminate-running-process booted "${BUNDLE_ID}" -tab "${TARGET_TAB}" >/dev/null 2>&1 || true
    sleep 2
    xcrun simctl io booted recordVideo --codec=h264 --force "${RAW_MOV}" >/dev/null 2>&1 &
    REC_PID=$!
    sleep "${DURATION_S}"
    kill -INT "${REC_PID}" >/dev/null 2>&1 || true
    wait "${REC_PID}" >/dev/null 2>&1 || true

    if [[ -s "${RAW_MOV}" ]]; then
      # Normalize iOS simulator VFR -> 60fps CFR with tpad tail hold
      ffmpeg -y -v error -i "${RAW_MOV}" \
        -vf "fps=60,tpad=stop_mode=clone:stop_duration=1,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#0B0F17" \
        -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p -r 60 -an \
        "${OUT_MP4}"
      rm -f "${RAW_MOV}"
      echo "[03_capture_ios] Saved ${OUT_MP4}"
      continue
    fi
    rm -f "${RAW_MOV}"
  fi

  if [[ "${DRY_RUN}" -eq 1 || "${BOOTED_SIM}" -eq 0 ]]; then
    echo "[03_capture_ios] Simulator unavailable for ${SCENE_ID} (-tab ${TARGET_TAB}); generating 1080x1920 60fps CFR fallback."
    ffmpeg -y -v error -f lavfi -i "color=c=#0F172A:s=1080x1920:r=60:d=${DURATION_S}" \
      -c:v libx264 -preset ultrafast -pix_fmt yuv420p -r 60 -an \
      "${OUT_MP4}"
  fi
done <<< "${SCENE_ROWS}"
