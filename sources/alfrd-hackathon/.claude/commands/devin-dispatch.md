---
description: Draft a bounded, self-contained Devin Max task prompt from SPEC.md and .devin/playbooks/.
---

Prepare a high-signal Devin Max dispatch:

1. Read `docs/DEVIN-PLAYBOOK.md` and the matching playbook in `.devin/playbooks/` (`data-pipeline.md`, `integration-worker.md`, or `pr-reviewer.md`).
2. Read `SPEC.md` and `.memory/state.md` to verify exact data contracts and ensure zero file overlap with local worktrees.
3. Output a copy-pasteable Devin Max prompt containing:
   - **Target branch & owned files** (and explicit Do-Not-Touch list)
   - **Exact input/output schemas**
   - **Deterministic math & security rules**
   - **Exact verification command** that must pass before opening the PR
4. Log the dispatched task in `.memory/state.md` under Active Waves.
