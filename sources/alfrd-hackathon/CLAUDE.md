# CLAUDE.md — Claude Code Project Instructions

Read `AGENTS.md` first for shared tri-agent rules, repository layout, and hackathon constraints.

## Claude Code Specifics
- **Model & Effort**: Configured in `.claude/settings.json` (`claude-sonnet-5-5`, `effortLevel: "medium"`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE: "60"`).
- **Memory Hook**: `.claude/hooks/context-recall.py` runs automatically on `SessionStart` and `PreCompact` to inject `.memory/state.md`. Keep `.memory/state.md` concise and current.
- **Subagents**: Use `.claude/agents/` (`scout`, `backend-builder`, `frontend-builder`, `judge-reviewer`) to keep the main context window clean.
- **Slash Commands**:
  - `/kickoff` — Lock track, scope, and duo ownership in `SPEC.md` and `.memory/state.md`.
  - `/devin-dispatch` — Draft a bounded, self-contained Devin Max task prompt with exact acceptance criteria.
  - `/demo-check` — Run pre-submission audit against judge criteria, FinOps UI rules, and 2-min demo readiness.

## Verification
- After changing any starter config, run:
  ```bash
  /usr/bin/env python3 scripts/verify-setup.py
  ```
- Never read or print `.env` files (enforced by `permissions.deny` in `.claude/settings.json`).
