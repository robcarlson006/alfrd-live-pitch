# Playbook: Third-Party Integration Worker (Devin Max)

## When to Use
- Connecting external APIs/perks: **n8n Cloud Pro** webhooks, **ElevenLabs Creator** voice briefs/alerts, or **GitHub** PR automation.

## Required Guardrails
1. Read `AGENTS.md` and `SPEC.md` before writing code.
2. Read all credentials from environment variables (`os.environ`). Never hardcode keys or commit `.env`.
3. Wrap every external API call with explicit timeouts, structured error handling, and a deterministic mock/dry-run mode for reliable live demos even on flaky conference Wi-Fi.
4. Log every outbound action to the audit trail (`action`, `target`, `status`, `timestamp`).

## Acceptance Criteria
- Integration adapter + dry-run test suite passes without live network dependency.
- Documented env vars added to `.env.example` (empty placeholders only).
