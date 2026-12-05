# DEVIN-PLAYBOOK.md — Devin Max + Claude Code / Codex CLI Integration

> **Perk**: Devin Max (1 month, $200 value) is included in the ALFRD Hackathon perks. Use Devin as an asynchronous background teammate—not as a replacement for local rapid iteration.

## 1. When to Dispatch to Devin vs. Keep Local
| Task Type | Owner | Why |
| :--- | :--- | :--- |
| Core reconciliation engine & live UI | **Claude Code / Codex** | Tight interactive feedback loop, instant local preview |
| Messy CSV/PDF ingestion & normalizers | **Devin Max** | Self-contained, well-tested, easy to specify via `SPEC.md` |
| n8n / ElevenLabs adapters | **Devin Max** | Bounded API wrapper + dry-run mocks |
| Edge-case test suites & PR review | **Devin Max** | Runs autonomously in background while duo builds |

## 2. The 4-Part Devin Dispatch Contract
Never send Devin a vague prompt ("build the backend"). Use `/devin-dispatch` to generate a bounded prompt with:
1. **Branch & Owned Files**: Exact directory Devin owns + explicit **Do-Not-Touch** list.
2. **Playbook Reference**: Point to `.devin/playbooks/<playbook>.md` and `AGENTS.md` (<14 KiB so Devin auto-loads it cleanly).
3. **Exact Schema**: Copy the JSON/Pydantic/TypeScript contract from `SPEC.md`.
4. **Verification Command**: Exact test command that must exit `0` before Devin opens a PR.

## 3. Keeping Devin & Local Duo Collision-Free
- Never assign Devin to files currently open in a local worktree (`./scripts/worktree.sh list`).
- Merge Devin PRs into `main` only after running local tests + `/demo-check` verification.
- Record every active Devin session in `.memory/state.md` so Claude's `context-recall.py` hook knows what Devin is building.
