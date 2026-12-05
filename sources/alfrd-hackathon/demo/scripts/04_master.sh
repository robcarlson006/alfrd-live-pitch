#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${REPO_ROOT}/demo/build"
OUT_DIR="${REPO_ROOT}/demo/out"
REMOTION_DIR="${REPO_ROOT}/demo/remotion"
RAW_MP4="${BUILD_DIR}/raw_remotion.mp4"
FINAL_MP4="${OUT_DIR}/closeos-demo.mp4"

DRY_RUN=0
COMPOSITION_ID="${REMOTION_COMPOSITION_ID:-CloseOSDemo}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

mkdir -p "${BUILD_DIR}" "${OUT_DIR}"

echo "[04_master] Building demo/build/manifest.json..."
python3 "${REPO_ROOT}/demo/scripts/01_narrate.py" \
  --storyboard "${REPO_ROOT}/demo/storyboard.json" \
  --out-dir "${BUILD_DIR}" \
  --build-manifest

# Symlink demo/build -> demo/remotion/public/build using relative path for Remotion staticFile()
mkdir -p "${REMOTION_DIR}/public"
ln -sfn "../../build" "${REMOTION_DIR}/public/build"

if [[ -f "${REMOTION_DIR}/package.json" && -d "${REMOTION_DIR}/node_modules" ]]; then
  echo "[04_master] Rendering Remotion composition (${COMPOSITION_ID})..."
  (
    cd "${REMOTION_DIR}"
    npx remotion render "${COMPOSITION_ID}" "${RAW_MP4}" --props="${BUILD_DIR}/manifest.json"
  )
else
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[04_master] Remotion dependencies not installed yet; assembling dry-run master from build clips + audio..."
    TOTAL_S="$(python3 -c "import json; m=json.load(open('${BUILD_DIR}/manifest.json')); print(f\"{m['totalDurationInFrames']/m['fps']:.2f}\")")"
    ffmpeg -y -v error \
      -f lavfi -i "color=c=#0B0F17:s=1920x1080:r=60:d=${TOTAL_S}" \
      -f lavfi -i "anullsrc=r=44100:cl=stereo:d=${TOTAL_S}" \
      -c:v libx264 -preset ultrafast -pix_fmt yuv420p -r 60 \
      -c:a aac -b:a 192k -shortest \
      "${RAW_MP4}"
  else
    echo "[04_master] Error: demo/remotion/node_modules missing. Run 'cd demo/remotion && npm install' first." >&2
    exit 1
  fi
fi

echo "[04_master] Applying FFmpeg -14 LUFS loudnorm -> ${FINAL_MP4}..."
ffmpeg -y -v error -i "${RAW_MP4}" \
  -af "loudnorm=I=-14:TP=-1.5:LRA=11" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -r 60 \
  -c:a aac -ar 48000 -b:a 192k \
  -movflags +faststart \
  "${FINAL_MP4}"

DURATION_S="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "${FINAL_MP4}")"
python3 - "${DURATION_S}" <<'PY'
import sys
dur = float(sys.argv[1])
print(f"[04_master] Final duration: {dur:.2f}s (limit <= 119.50s)")
if dur > 119.5:
    print(f"ERROR: Demo duration {dur:.2f}s exceeds 119.5s limit!", file=sys.stderr)
    sys.exit(1)
PY

echo "[04_master] Master complete: ${FINAL_MP4}"
