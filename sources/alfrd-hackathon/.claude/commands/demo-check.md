---
description: Audit the repo against ALFRD judge criteria, FinOps UI rules, deterministic math, and 2-min demo readiness.
---

Run a full pre-submission demo check:

1. Run `/usr/bin/env python3 scripts/verify-setup.py` (or project test suite) and report exact exit codes.
2. Scan the codebase for:
   - `float` used on currency/money or LLM-computed arithmetic
   - Hardcoded user home paths or leaked secrets
   - AI-slop UI telltales (purple/cyan gradients, neon glow, emoji headers, hardcoded fake metrics)
3. Invoke `judge-reviewer` (or apply its rubric) against `docs/JUDGES-AND-STRATEGY.md`:
   - End-to-end demo flow works in `< 90s`
   - Audit trail is visible and exportable
   - BuilderBase `<= 2 min` video + live pitch talking points are ready
4. Report a concise PASS/FAIL checklist with only concrete fixes remaining.
