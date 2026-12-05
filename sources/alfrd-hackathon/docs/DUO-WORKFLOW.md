# DUO-WORKFLOW.md — Parallel Two-Developer Workflow

Two developers + Claude Code + Codex CLI + Devin Max can move 4x faster if they never collide on files or break `main`.

## 1. Golden Rules for a Hackathon Duo
1. **Lock Contracts First (`/kickoff`)**: Agree on `SPEC.md` data schemas (`Invoice`, `Transaction`, `MatchResult`, `AuditEvent`) in the first 20 minutes.
2. **Never Code Directly on `main`**: Every feature lives in an isolated git worktree managed by `./scripts/worktree.sh`.
3. **Strict File Ownership**:
   - **Partner A**: `backend/` (matching engine, `Decimal` ledger, API, tests)
   - **Partner B**: `frontend/` (FinOps console, exception triage UI, audit export, demo script)
   - **Devin Max**: `ingest/` or `integrations/` (CSV/PDF parsers, n8n/ElevenLabs adapters)
4. **Update `.memory/state.md` on Every Merge**: Keeps both partners, Claude's `SessionStart`/`PreCompact` hook, and Devin aligned.

## 2. Worktree Commands (`scripts/worktree.sh`)
```bash
# Create an isolated worktree + branch (e.g. feat/reconcile-engine)
./scripts/worktree.sh create reconcile-engine

# List active worktrees
./scripts/worktree.sh list

# Clean up after merging to main
./scripts/worktree.sh remove reconcile-engine
```

## 3. Merge Cadence
- Merge small, working slices to `main` every **60–90 minutes**.
- Before merging:
  1. Run unit tests / build check in your worktree.
  2. `git fetch origin && git rebase origin/main` inside your worktree.
  3. Fast-forward or squash merge to `main`, push, and notify your partner.
- **Feature Freeze**: **90 minutes before submission**, freeze new features. Dedicate the final 90 minutes to end-to-end demo data, `/demo-check`, recording the `<= 2 min` BuilderBase video, and rehearsing the live pitch.
