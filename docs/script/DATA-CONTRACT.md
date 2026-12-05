# Data contract: what the spine and Q&A bank read from `data/clean/`

`docs/script/spine.yaml` and `docs/qa-bank/answers.yaml` never type a figure. Every number on screen is a lookup,
`{{datasetKey | series | x}}`, into `data/clean/<key>.json` (Devin's lane). The server refuses to load the spine if a
referenced dataset, series or x value is missing, so **these names must match exactly**.

`docs/script/contract/*.json` holds a reference copy of each dataset in the app's `Dataset` format
(`app/shared/schema.ts`). Every value in it is a verified CloseOS figure from `AGENTS.md`, `sources/alfrd-hackathon/SPEC.md`
or `PROGRESS.md`. Values nobody has verified yet are `null`, and their series are flagged
`seriesVerified: false` (or the dataset `verified: false`), so Claude may not use them in live answers.

Devin's lane can copy these files into `data/clean/` and fill the `null`s from the CloseOS engine output. Extra series or
x values are fine; renaming or removing one that is referenced below breaks the spine.

Check it at any time, against the contract or against the real data:

```bash
cd app && npx tsx ../docs/script/check-spine.ts             # docs/script/contract
cd app && npx tsx ../docs/script/check-spine.ts data/clean  # the real datasets
```

The checker runs the server's own `loadSpine` and `loadBank`. It also checks the 11 locked ids, that every slide has one
of the four speakers, and that every cue is actually said in `say`.

## Referenced series and x values

| Dataset key | Series (unit) | x values used | Verified value | Source |
| :--- | :--- | :--- | :--- | :--- |
| `q2_calibration` | `CloseOS computed` (GBP) | `VAT due on sales`, `VAT reclaimed`, `Net VAT due` | £3,436.27 · £1,904.10 · £1,532.17 | HMRC return 26A2 / AGENTS.md |
| `q2_calibration` | `Difference` (GBP) | `Net VAT due` | £0.00 | SPEC.md `exact_match: true` |
| `this_week_delta` | `Missing card receipts` ('') | `Before ingest`, `After ingest` | 5 → 3 | SPEC.md 2.2 ("clears 2 of 5") |
| `this_week_delta` | `Amount` (GBP) | `Q1 ATM withdrawal` | £300 | SPEC.md 2.2 |
| `trust_shield_threats` | `Contained` ('') | `Prompt injection`, `BEC phishing` | 1 · 1 | AGENTS.md (quarantined / blocked) |
| `pocket_fd_bridge` | `Payment terms (days)` ('') | `Steamline ask`, `Counter-offer` | 60 · 30 | SPEC.md 2.4 and demo script |
| `pocket_fd_bridge` | `Monthly volume (kg)` ('') | `Steamline ask` | 1,400 | SPEC.md 2.4 (in the contract, not on screen) |
| `practice_queue` | `Clients` ('') | `Practice` | 5 | PROGRESS.md, README |
| `practice_queue` | `Disputed amount` (GBP) | `jordan-lee` | £3,000 | PROGRESS.md (Jordan Lee lie detector) |
| `engineering_proof` | `Tests passed`, `Tests run` ('') | `CloseOS` | 582 · 582 | AGENTS.md |
| `engineering_proof` | `Build agents` ('') | `CloseOS` | 4 | SPEC.md section 3 (quad-agent) |

Also in the contract but not yet referenced on screen: the full Q2 return (`Filed with HMRC` series, sales and purchases
ex VAT), `q3_vat_breakdown` (boxes 1–9, before and after this week, **all `null` until the engine output is exported**),
`this_week_delta` receipt amounts (£68.40, £126.00, £84), `pocket_fd_bridge` cash outflows (£4,800, £1,800, £1,532.17),
`pqc_audit_metrics` (FIPS 204, ML-DSA-65, SHA3-256, 1p tamper amount) and `trust_shield_threats` counts.

## Not in any dataset (so never on screen, and never estimated by the AI)

Hours saved per close, pricing, customer counts, revenue, market size and production error rates. The Q&A bank and
`app/server/ai.ts` (`CLOSEOS_CONTEXT`, "NOT KNOWN") answer these honestly: "we haven't measured that yet".

## Units

Money series use the unit `GBP`. On `main`, `formatValue` (`app/shared/schema.ts`) has no `GBP` case, so £1,904.10
would print as "1,904.1 GBP". Codex's `feat/operator-charts` adds `Intl` GBP formatting (£1,904.10). **Merge that before
rehearsal**, or the penny-exact slide will not show its pennies.
