# Code audit — 2026-12-05

**What this repo does:** It is a hackathon accounting tool with a Python (FastAPI) backend and a React screen. It prepares a VAT return for Larkhall Coffee Roasters Ltd from bank, Stripe, till, PDF and Peppol e-invoice files, flags suspicious documents, and ranks five accountancy clients in a Monday work queue. I assumed one person running it on their own computer for a demo. At that load, speed and two people using it at once don't matter.

All 511 backend tests pass. `.memory/state.md` still says 199 and the last commit says 301, so both are out of date. The main screens answer in under 20 ms.

## Must fix

### 1. The supplier price table shows invoice totals as unit prices
`backend/api/main.py:L348-369`

- **What this is:** This endpoint fills the "Agreed unit prices vs. Q3 invoice lines" table on screen.
- **Problem:** It turns every finding into a table row, not just the price ones. So invoice BCI-5512 appears as "agreed £3,600.00, billed £4,320.00, overcharge £720". Those are the invoice totals from the PDF and the e-invoice, not unit prices. The VAT-rate finding (£720 VAT vs £0) is also shown as a price.
- **Fix:** Build rows only from findings with `f.code == "price_variance"`. The VAT and e-invoice findings stay in `findings` and the totals. Alternatively, have the screen label each row by its `code`.
- **If we skip it:** A judge or accountant reads a £4,320 "unit price" in a demo that promises every number is traceable.

### 2. The practice queue ignores the `as_of` date
`backend/api/main.py:L306-317`

- **What this is:** `GET /api/practice/queue?as_of=…` should rank clients as of a given date.
- **Problem:** It calls `mod.get_practice_queue()` without the date. `?as_of=2027-03-01` returns the same `as_of: 2026-12-07` and the same days-to-deadline (55, -18, 0, 15, 62). Checked.
- **Fix:** `mod.get_practice_queue(as_of=as_of)`.
- **If we skip it:** Any date picker or test using another date gets the wrong ranking without any error.

### 3. The queue's backup path breaks the screen it is meant to protect
`backend/api/main.py:L211-300`

- **What this is:** If the main queue code (`practice_triage`) fails, the endpoint switches to a second, hand-built queue so the screen keeps working.
- **Problem:** That backup returns a different shape. It has `rag` instead of `risk_level`, and `next_deadline` is an object instead of a date string. The screen's checker (`frontend/src/api.ts:L159-187`) rejects both, so the queue panel shows an error anyway. The tests only check the backup's own shape, not what the screen accepts.
- **Fix:** Delete the backup, `_xlsx_rows`, `_dmy`, `PRACTICE_CLIENTS`, `DONE_STATUSES` and the `importlib` handling. Call `practice_triage.get_practice_queue(as_of=as_of)` directly and delete the two backup tests. That is about 100 lines gone.
- **If we skip it:** You keep 100 lines whose only job never works.

## Should fix

### 4. Two price audits give different answers: £192 vs £912
`backend/engine/trust_shield.py:L210-250` vs `backend/ingest/price_audit.py`

- **What this is:** The security alerts and exceptions come from Trust Shield's price check. The Supplier Price Audit panel comes from a second, separate audit.
- **Problem:** Trust Shield finds 1 overcharge (£192, invoice PM-2026-1018). The other audit finds £912 (the same £160 net plus BCI-5512's £752 in VAT findings). The exceptions queue therefore never shows the BCI-5512 VAT error the README highlights. Checked.
- **Fix:** Build Trust Shield's price alerts from `audit_price_lists().findings`, then delete `scan_price_variance`, `_best_match`, `_tokens` and `price_list` (about 60 lines).
- **If we skip it:** Two screens show different overcharge totals for the same invoices.

### 5. The "post-quantum seal" signs with a key that is written in the code
`backend/api/main.py:L399-404`

- **What this is:** The audit log is signed so that anyone can check offline that it was not changed. ML-DSA-65 is the post-quantum signature standard used.
- **Problem:** The private signing key comes from `_PQC_SEED`, a fixed string in the repo. Anyone with the code can change an audit event, sign it again, and it will still verify. Also, `/verify-pqc` checks against the key it just used, so it can never fail.
- **Fix:** Load the key with the existing `PQCAuditLedger.load_seed_file()` from a file that is not committed. Pin the public-key fingerprint in a committed file and check against that. Or, at least, label it "demo key" on screen.
- **If we skip it:** A judge who reads the code can show the seal proves nothing.

### 6. A second set of file parsers that the app never uses
`backend/ingest/larkhall.py`, `bank_lloyds.py`, `stripe_csv.py`, `tillpoint.py`

- **What this is:** These read the same Lloyds, Stripe and TillPoint files that `backend/engine/loaders.py` already reads for the real VAT numbers.
- **Problem:** Nothing in the app imports them; only tests do. They follow the same file rules in a second place, so a fix in one silently leaves the other wrong.
- **Fix:** Delete the four modules (about 384 lines) and their tests in `tests/test_ingest_larkhall.py` and `test_stress_synthetic.py`. Or make `loaders.py` call them. Don't keep both.
- **If we skip it:** You maintain about 1,000 lines (code and tests) that the demo never runs.

## Nice to have

### 7. Small dead code
`backend/api/main.py:L66`, `L342`, last line of `backend/engine/audit.py`

- **What this is:** `_itw()` returns its input unchanged. `/api/receipts/…` is a copy of `/api/files/…` that the screen never calls. `FROZEN = MappingProxyType` is never used.
- **Problem:** Extra names to read and keep working, for no gain.
- **Fix:** Delete all three and the receipts row in `test_api_contracts.py`.
- **If we skip it:** Nothing breaks; there is just more code to read.

---

**Verdict:** Fix 1–3 before recording the demo. They are small, and 1 and 3 are visible on screen.

**Lean:** -555 lines (plus about 650 test lines), -0 dependencies possible.

**Not checked:** Only skimmed the frontend (`secondary.tsx`, `demo.ts`, `Close.tsx`), and didn't run `npm run build`. Only read parts of `advise_engine.py`, `resolver.py`, `reconcile.py`, `loaders.py`, the ElevenLabs and n8n clients, and `pqc_mldsa.py`. Assumed one local user, so did not flag that `Workspace.summary()` reads shared state without the lock that `decide()` holds.
