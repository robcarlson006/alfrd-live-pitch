#!/usr/bin/env python3
"""SessionStart / PreCompact context-recall hook for Claude Code.

Reads .memory/state.md (and current git branch) from CLAUDE_PROJECT_DIR or CWD
and emits a compact JSON hook payload so state survives compaction.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def _git_branch(project_dir: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(project_dir), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return "unknown"


def main() -> int:
    # Consume hook stdin if present without failing on empty input.
    event_name = "SessionStart"
    try:
        raw = sys.stdin.read().strip()
        if raw:
            payload = json.loads(raw)
            event_name = payload.get("hook_event_name", event_name)
    except Exception:
        pass

    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    state_path = project_dir / ".memory" / "state.md"
    branch = _git_branch(project_dir)

    lines = [
        f"[context-recall:{event_name}] branch={branch}",
        "Rules: deterministic Decimal/cents math only; portable paths only; FinOps UI tokens only.",
    ]

    if state_path.is_file():
        content = state_path.read_text(encoding="utf-8").strip()
        if len(content) > 2500:
            content = content[:2500] + "\n...[truncated; read .memory/state.md]"
        lines.append("--- .memory/state.md ---")
        lines.append(content)
    else:
        lines.append("Note: .memory/state.md not found. Run /kickoff to initialize.")

    output = {
        "hookSpecificOutput": {
            "hookEventName": event_name,
            "additionalContext": "\n".join(lines),
        }
    }
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
