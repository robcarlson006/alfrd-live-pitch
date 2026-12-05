# AGENTS.md — ALFRD Hackathon Starter Kit

> **Scope**: Shared operating manual for **Claude Code**, **Codex CLI (0.171.0)**, and **Devin Max**. Keep this file under **14 KiB** so Devin's auto-loader never truncates it.

## 1. Mission & Compliance
- **Event**: ALFRD Hackathon — *"Building the Financial Infrastructure of Tomorrow"* (Dec 5, 2026 @ University of Westminster).
- **Zero Pre-Built Product Code**: This repo is a clean starter kit. All product code must be built during the hackathon.
- **Track (Locked)**: **ALFRD Track — Agents in the Middle (Autonomous Finance Operations)**: Reconciliations, invoice/PO matching, month-end close, financial reporting.
- **Side Challenges**: ElevenLabs Creator (voice/audio), n8n Cloud Pro (workflow automation).

## 2. Hard Engineering Rules (Non-Negotiable)
1. **Deterministic Financial Math**: NEVER let an LLM perform arithmetic. Use Python `decimal.Decimal` (with explicit rounding) or integer minor units (cents/pence) for every ledger entry, reconciliation, fee, and total.
2. **Auditability First**: Every automated match, exception, or state transition must emit a structured audit record (`source_id`, `rule_or_confidence`, `delta`, `timestamp`, `actor`).
3. **No Secrets in Git**: Never commit `.env` or raw API keys. Reference `${ENV_VAR}` placeholders in `.mcp.json` and `.env.example`.
4. **Portable Paths Only**: Never hardcode user home directories (e.g. macOS/Linux absolute home paths). Use `$CLAUDE_PROJECT_DIR` or repo-relative paths.
5. **Institutional FinOps UI**: Follow `docs/UI-DESIGN-SYSTEM.md` and `templates/fintech-tokens.css` (Wise / Ramp / Stripe / Linear / Mercury aesthetic). Ban purple/cyan gradients, neon cards, emoji headers, and mocked placeholder numbers.

## 3. Repository Map
- `SPEC.md` — Active hackathon problem, architecture, data model, and 2-min demo script.
- `.memory/state.md` — Live duo handoff state, wave progress, and blockers (auto-recalled on Claude `SessionStart` / `PreCompact`).
- `.claude/` — Token-optimized Claude Code settings, hooks, subagents, and slash commands.
- `.codex/` — Codex CLI `0.171.0` config (`gpt-6.2-sol`, `gpt-6-luna`, `gpt-6.2-astra`) and role TOMLs.
- `.devin/playbooks/` & `docs/DEVIN-PLAYBOOK.md` — Devin Max autonomous worker playbooks and dispatch rules.
- `docs/JUDGES-AND-STRATEGY.md` — Judge profiles (ALFRD / Sammi Teki, McKinsey, Wise, Kickstart, Meta), rubric, and submission checklist.
- `docs/DUO-WORKFLOW.md` — Two-developer parallel git worktree workflow (`scripts/worktree.sh`).
- `docs/UI-DESIGN-SYSTEM.md` & `templates/fintech-tokens.css` — FinOps design tokens and component rules.
- `scripts/verify-setup.py` — Starter kit integrity & compliance verifier.

## 4. Tri-Agent Division of Labor
| Agent | Primary Strength | Best Tasks |
| :--- | :--- | :--- |
| **Claude Code** (`claude-sonnet-5-5`) | Deep repo context, hooks, multi-file refactors | Core engine, reconciliation logic, UI polish, integration |
| **Codex CLI** (`gpt-6.2-sol` / `luna` / `astra`) | Fast parallel exploration, targeted diffs, reviews | Schema/API scaffolding, edge-case tests, PR review |
| **Devin Max** | Async background execution in isolated sandboxes | Data-pipeline ingestion, third-party connectors, PR review |

## 5. Duo Workflow & Git Discipline
- **Worktrees**: Never work directly on `main` during the sprint. Create isolated feature worktrees with:
  ```bash
  ./scripts/worktree.sh create <feat-name>
  ```
- **Ownership**: Split work by directory/module in `.memory/state.md` before coding so two agents or two teammates never edit the same file simultaneously.
- **Verification Gate**: Before merging any branch to `main`, run tests + linters and verify zero hardcoded secrets or broken deterministic math.

## 6. Context & Token Hygiene
- Update `.memory/state.md` at the end of every milestone so `SessionStart` / `PreCompact` hooks keep context sharp.
- Keep `SPEC.md` as the single source of truth for API contracts and data schemas.
- Prefer targeted `rg` searches and line-ranged reads over dumping whole directories into context.
