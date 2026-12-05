#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

DRY_RUN=0
SCENE_FILTER=""
WEB_URL="${DEMO_WEB_URL:-http://localhost:5173}"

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
    --url)
      WEB_URL="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

NARRATE_ARGS=(--storyboard "${REPO_ROOT}/demo/storyboard.json" --out-dir "${REPO_ROOT}/demo/build")
WEB_ARGS=(--storyboard "${REPO_ROOT}/demo/storyboard.json" --out-dir "${REPO_ROOT}/demo/build" --url "${WEB_URL}")
IOS_ARGS=()
MASTER_ARGS=()

if [[ "${DRY_RUN}" -eq 1 ]]; then
  NARRATE_ARGS+=(--dry-run)
  WEB_ARGS+=(--dry-run)
  IOS_ARGS+=(--dry-run)
  MASTER_ARGS+=(--dry-run)
fi

if [[ -n "${SCENE_FILTER}" ]]; then
  NARRATE_ARGS+=(--scene "${SCENE_FILTER}")
  WEB_ARGS+=(--scene "${SCENE_FILTER}")
  IOS_ARGS+=(--scene "${SCENE_FILTER}")
fi

echo "=== [1/4] Narration & Timestamps ==="
python3 "${REPO_ROOT}/demo/scripts/01_narrate.py" ${NARRATE_ARGS[@]+"${NARRATE_ARGS[@]}"}

echo "=== [2/4] Web Capture (1920x1080 @ 60fps) ==="
python3 "${REPO_ROOT}/demo/scripts/02_capture_web.py" ${WEB_ARGS[@]+"${WEB_ARGS[@]}"}

echo "=== [3/4] iOS Simulator Capture ==="
"${REPO_ROOT}/demo/scripts/03_capture_ios.sh" ${IOS_ARGS[@]+"${IOS_ARGS[@]}"}

echo "=== [4/4] Remotion Render & -14 LUFS Master ==="
"${REPO_ROOT}/demo/scripts/04_master.sh" ${MASTER_ARGS[@]+"${MASTER_ARGS[@]}"}
