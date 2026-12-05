# .memory/state.md — Live Hackathon State

> Read automatically by `.claude/hooks/context-recall.py` on `SessionStart` and `PreCompact`. Keep concise and up to date.

## Current Phase
- **Status**: Wave 4 Integrated on `main` — All 4 agent streams merged (`199/199` pytest passing, `npm run build` exit 0, live endpoints wired).
- **Next Action**: Record 2-minute BuilderBase demo video (`uvicorn backend.api.main:app --port 8000` + `cd frontend && npm run dev`) and submit.

## Active Waves
| Wave | Owner | Branch / Worktree | Owned Files | Status |
| :--- | :--- | :--- | :--- | :--- |
| W0 | Antigravity | `main` | `SPEC.md`, `PROGRESS.md`, `.memory/state.md` | done |
| W1 | Claude Code | `feat-engine` -> `main` | `backend/engine/**`, `backend/api/**`, `tests/test_engine_*.py` | merged (`e889125`) |
| W1-W2 | Devin Max | `feat/devin-*` -> `main` | `backend/ingest/**`, `backend/integrations/**`, `backend/security/**` | merged (`75860ed`, `f5871d2`, `7c1ae41`) |
| W1 | Codex CLI | `feat/feat-ui` -> `main` | `frontend/**` | merged (`3b2b49d`) |
| W3-W4 | Antigravity | `main` | Integration wiring, `pypdf 6.x` fix, `PROGRESS.md` | done |

## Decisions & Contracts
- **Deterministic Math**: All monetary math in Python `decimal.Decimal` (`ROUND_HALF_UP`). JSON monetary fields serialized as decimal strings (never `float`).
- **Q2 Calibration Target**: `netVatDue = "1532.17"` (`vatDueSales = "3436.27"`, `vatReclaimedCurrPeriod = "1904.10"`).
- **Trust Shield & PQC**: `BE-4289.pdf` (`THREAT-INJ-001`), `bluebell_bank_update.eml` (`THREAT-BEC-001`), Price-List Audit (`/api/security/price-audit`), and FIPS 204 ML-DSA-65 (`/api/audit/verify-pqc`, `/api/audit/tamper-test`, `/api/audit/pqc-bundle.json`).
- **UI**: Vite + React + TypeScript console in `frontend/` using `templates/fintech-tokens.css` (Wise / Linear / Stripe aesthetic).

## Blockers / Open Questions
- Note: `docs/reference/` untracked local reference PDF exists outside commit scope; `verify-setup.py` reports only that untracked directory.
