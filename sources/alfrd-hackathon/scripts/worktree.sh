#!/usr/bin/env bash
set -euo pipefail

# Duo git worktree helper for ALFRD Hackathon.
# Usage:
#   ./scripts/worktree.sh create <name>
#   ./scripts/worktree.sh list
#   ./scripts/worktree.sh remove <name>

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKTREE_DIR="${REPO_ROOT}/.worktrees"

cmd="${1:-}"
name="${2:-}"

case "${cmd}" in
  create)
    if [[ -z "${name}" ]]; then
      echo "Usage: $0 create <feature-name>" >&2
      exit 1
    fi
    mkdir -p "${WORKTREE_DIR}"
    branch="feat/${name}"
    target="${WORKTREE_DIR}/${name}"
    if git -C "${REPO_ROOT}" show-ref --verify --quiet "refs/heads/${branch}"; then
      git -C "${REPO_ROOT}" worktree add "${target}" "${branch}"
    else
      git -C "${REPO_ROOT}" worktree add -b "${branch}" "${target}"
    fi
    echo "Worktree ready: ${target} (branch ${branch})"
    ;;
  list)
    git -C "${REPO_ROOT}" worktree list
    ;;
  remove)
    if [[ -z "${name}" ]]; then
      echo "Usage: $0 remove <feature-name>" >&2
      exit 1
    fi
    target="${WORKTREE_DIR}/${name}"
    git -C "${REPO_ROOT}" worktree remove "${target}"
    echo "Removed worktree: ${target}"
    ;;
  *)
    echo "Usage: $0 {create <name>|list|remove <name>}" >&2
    exit 1
    ;;
esac
