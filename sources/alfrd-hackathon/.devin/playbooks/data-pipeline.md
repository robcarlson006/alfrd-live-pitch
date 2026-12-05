# Playbook: Data Pipeline & Ingestion Worker (Devin Max)

## When to Use
- Parsing messy bank CSVs, PDF invoices, ERP exports, or webhook payloads into normalized schemas.

## Required Guardrails
1. Read `AGENTS.md` and `SPEC.md` before writing any code.
2. Parse all monetary values as strings into `decimal.Decimal` (or integer minor units). Never cast money through `float`.
3. Preserve raw source references (`source_file`, `row_number`, `raw_hash`) on every normalized record for auditability.
4. Include deterministic fixture tests (valid, malformed, duplicate, multi-currency, negative/credit-note rows).

## Acceptance Criteria
- New ingestion module + unit tests in isolated branch/PR.
- Zero modifications outside the assigned `ingest/` or `pipelines/` directory.
- Test suite passes cleanly before PR is marked ready.
