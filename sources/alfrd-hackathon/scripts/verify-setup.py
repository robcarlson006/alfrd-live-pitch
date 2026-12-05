#!/usr/bin/env python3
"""Verify ALFRD Hackathon starter kit integrity, portability, and git/GitHub state."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "AGENTS.md",
    "CLAUDE.md",
    "SPEC.md",
    ".mcp.json",
    ".env.example",
    ".gitignore",
    ".claude/settings.json",
    ".claude/hooks/context-recall.py",
    ".claude/agents/scout.md",
    ".claude/agents/backend-builder.md",
    ".claude/agents/frontend-builder.md",
    ".claude/agents/judge-reviewer.md",
    ".claude/commands/kickoff.md",
    ".claude/commands/devin-dispatch.md",
    ".claude/commands/demo-check.md",
    ".codex/config.toml",
    ".codex/agents/scout.toml",
    ".codex/agents/backend.toml",
    ".codex/agents/frontend.toml",
    ".codex/agents/reviewer.toml",
    ".devin/playbooks/data-pipeline.md",
    ".devin/playbooks/integration-worker.md",
    ".devin/playbooks/pr-reviewer.md",
    "docs/DEVIN-PLAYBOOK.md",
    "docs/JUDGES-AND-STRATEGY.md",
    "docs/DUO-WORKFLOW.md",
    "docs/UI-DESIGN-SYSTEM.md",
    "templates/fintech-tokens.css",
    ".memory/state.md",
    "scripts/worktree.sh",
    "scripts/verify-setup.py",
]

JSON_FILES = [
    ".mcp.json",
    ".claude/settings.json",
]

TOML_FILES = [
    ".codex/config.toml",
    ".codex/agents/scout.toml",
    ".codex/agents/backend.toml",
    ".codex/agents/frontend.toml",
    ".codex/agents/reviewer.toml",
]

SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"),
    re.compile(r"sk-proj-[A-Za-z0-9_-]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

# Built dynamically so this script does not trigger its own portability scan.
FORBIDDEN_HOME_PREFIX = "/" + "Users" + "/"

IGNORED_DIRS = {
    ".git",
    ".worktrees",
    ".stress",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".next",
    ".mypy_cache",
}

SKIPPED_FILENAMES = {".env", ".env.local"}


def check_files(errors: list[str]) -> None:
    for rel in REQUIRED_FILES:
        path = REPO_ROOT / rel
        if not path.is_file():
            errors.append(f"Missing required file: {rel}")


def check_agents_size(errors: list[str]) -> None:
    agents_md = REPO_ROOT / "AGENTS.md"
    if agents_md.is_file():
        size = agents_md.stat().st_size
        if size >= 14000:
            errors.append(f"AGENTS.md is {size} bytes (must be < 14000 bytes)")


def check_json(errors: list[str]) -> None:
    for rel in JSON_FILES:
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {rel}: {exc}")
            continue

        if rel == ".claude/settings.json":
            if data.get("model") != "claude-sonnet-5-5":
                errors.append(".claude/settings.json: model must be 'claude-sonnet-5-5'")
            if data.get("effortLevel") != "medium":
                errors.append(".claude/settings.json: effortLevel must be 'medium'")
            env = data.get("env", {})
            if env.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE") != "60":
                errors.append(".claude/settings.json: CLAUDE_AUTOCOMPACT_PCT_OVERRIDE must be '60'")
            if env.get("CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS") != "1":
                errors.append(".claude/settings.json: CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS must be '1'")
            deny = data.get("permissions", {}).get("deny", [])
            if not any(".env" in str(item) for item in deny):
                errors.append(".claude/settings.json: permissions.deny must block .env*")
            hooks = data.get("hooks", {})
            expected_cmd = '/usr/bin/env python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/context-recall.py"'
            for event in ("SessionStart", "PreCompact"):
                entries = hooks.get(event, [])
                cmds = [
                    h.get("command")
                    for entry in entries
                    for h in entry.get("hooks", [])
                ]
                if expected_cmd not in cmds:
                    errors.append(f".claude/settings.json: {event} hook command mismatch")


def check_toml(errors: list[str]) -> None:
    for rel in TOML_FILES:
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        try:
            tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"Invalid TOML in {rel}: {exc}")


def check_portability_and_secrets(errors: list[str]) -> None:
    for root, dirnames, filenames in os.walk(REPO_ROOT):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        root_path = Path(root)
        for filename in filenames:
            if filename in SKIPPED_FILENAMES:
                continue
            path = root_path / filename
            if not path.is_file():
                continue
            rel = path.relative_to(REPO_ROOT)
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if FORBIDDEN_HOME_PREFIX in text:
                errors.append(f"Hardcoded home path '{FORBIDDEN_HOME_PREFIX}' found in {rel}")
            for pat in SECRET_PATTERNS:
                if pat.search(text):
                    errors.append(f"Potential secret matching {pat.pattern} found in {rel}")


def check_executables_and_hooks(errors: list[str]) -> None:
    wt = REPO_ROOT / "scripts" / "worktree.sh"
    if wt.is_file() and not os.access(wt, os.X_OK):
        errors.append("scripts/worktree.sh is not executable")

    hook = REPO_ROOT / ".claude" / "hooks" / "context-recall.py"
    if hook.is_file():
        res = subprocess.run(
            ["/usr/bin/env", "python3", str(hook)],
            input='{"hook_event_name": "SessionStart"}',
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(REPO_ROOT)},
            check=False,
        )
        if res.returncode != 0:
            errors.append(f"context-recall.py exited with {res.returncode}: {res.stderr.strip()}")
        else:
            try:
                payload = json.loads(res.stdout)
                if "hookSpecificOutput" not in payload:
                    errors.append("context-recall.py output missing hookSpecificOutput")
            except json.JSONDecodeError as exc:
                errors.append(f"context-recall.py emitted invalid JSON: {exc}")


def check_git(errors: list[str]) -> None:
    res_status = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res_status.returncode != 0:
        errors.append("Not a valid git repository")
        return
    if res_status.stdout.strip():
        errors.append(f"Git working tree is not clean:\n{res_status.stdout.strip()}")

    res_remote = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res_remote.returncode != 0 or not res_remote.stdout.strip():
        errors.append("Git 'origin' remote is not configured")


def main() -> int:
    errors: list[str] = []
    check_files(errors)
    check_agents_size(errors)
    check_json(errors)
    check_toml(errors)
    check_portability_and_secrets(errors)
    check_executables_and_hooks(errors)
    check_git(errors)

    if errors:
        print("VERIFICATION FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    agents_bytes = (REPO_ROOT / "AGENTS.md").stat().st_size
    print(f"VERIFICATION PASSED: {len(REQUIRED_FILES)} files, AGENTS.md={agents_bytes}B (<14000B), JSON/TOML valid, portable, clean git + origin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
