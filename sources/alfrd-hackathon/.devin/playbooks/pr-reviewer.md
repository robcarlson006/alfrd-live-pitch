# Playbook: Autonomous PR Reviewer (Devin Max)

## When to Use
- Reviewing a feature PR from Claude Code, Codex CLI, or a teammate before merging to `main`.

## Review Checklist
1. **Deterministic Financial Math**: Flag any `float` used for amounts, rates, or totals, or any LLM prompt asked to sum/subtract numbers.
2. **Auditability**: Confirm every state change emits a structured audit event.
3. **Security & Portability**: Flag any hardcoded secrets, `.env` edits, or absolute user home paths.
4. **UI Compliance**: Flag any purple/cyan gradients, neon cards, emoji headers, or missing `tabular-nums` on numbers.
5. **Test Coverage**: Verify unit tests cover edge cases and pass.

## Output Format
- Post a concise review comment with `[BLOCKER]` vs `[NIT]` tags and exact `file:line` references.
