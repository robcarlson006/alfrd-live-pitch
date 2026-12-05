# Keane & Keith CloseOS — Autonomous Finance Operations

**Track:** Alfrd x Cognition — *Agents in the Middle (Autonomous Finance Operations)*  
**Event:** ALFRD Hackathon (*"Building the Financial Infrastructure of Tomorrow"*), December 5, 2026 @ University of Westminster  
**Route:** `Close (Level 3) + Chase (Level 2→3) + Advise (Level 2)`  
**Clients:** `Larkhall Coffee Roasters Ltd + 5-Client Practice Queue`  
**Already existed before 10:00:** `Starter kit only: agent configs (AGENTS.md, .claude/, .codex/, .devin/playbooks/), design tokens/docs (docs/UI-DESIGN-SYSTEM.md, templates/fintech-tokens.css, docs/DEVIN-PLAYBOOK.md, docs/DUO-WORKFLOW.md, docs/JUDGES-AND-STRATEGY.md), helper scripts (scripts/worktree.sh, scripts/verify-setup.py), and blank SPEC.md template.`  
**Showcase:** `yes`  
**Dataset Attribution:** `"Keane & Keith synthetic data, Alfrd"` (CC BY 4.0)

### Pre-Hackathon Prep vs. Built During Hackathon
- **Before 10:00 (Prep Only):** Agent instructions/configs (`AGENTS.md`, `.claude/`, `.codex/`, `.devin/playbooks/`), UI design tokens & workflow docs (`docs/UI-DESIGN-SYSTEM.md`, `templates/fintech-tokens.css`, `docs/DEVIN-PLAYBOOK.md`, `docs/DUO-WORKFLOW.md`, `docs/JUDGES-AND-STRATEGY.md`), helper scripts (`scripts/worktree.sh`, `scripts/verify-setup.py`), and the blank `SPEC.md` template.
- **Built During Hackathon (10:00–15:00):** **Zero product code, data parsers, VAT rules, security checks, frontend UI, iOS app, voice modules, or tests existed before 10:00.**
- **100% Post-10:00 Deliverables:** Every line of `backend/`, `frontend/`, `ios/`, `demo/`, `tests/`, `PROGRESS.md`, and `docs/CloseOS-Interactive-Guide.pdf` was built from scratch during the hackathon (verifiable in git history).

---

## Problem Overview

Small-business accounting sits in a messy middle: raw bank downloads, platform payouts (Stripe) net of fees and refunds, till exports splitting 20% hot drinks vs. 0% beans, Peppol UBL XML e-invoices, WhatsApp voice notes, receipt photos, mid-quarter invoice template changes (`LCR-1238+`), and hidden BEC/AI fraud. Accountants spend hours chasing missing evidence and reconciling figures by hand.

**CloseOS** is an institutional-grade **"Agent in the Middle"** FinOps platform that ingests raw client packs, computes every ledger and UK VAT figure deterministically in Python `decimal.Decimal` (zero LLM arithmetic), traces every pound to its exact source row, and escalates ambiguity with named human accountability.

---

## What CloseOS Does

| Surface / Capability | What It Delivers | Key Evidence & Targets |
| :--- | :--- | :--- |
| **Practice Queue** | Fiona's Monday morning triage across all **5 Keane & Keith clients** (`jordan-lee`, `hughes`, `marram-moth`, `larkhall`, `carter`) ranked by HMRC deadline and risk. | `GET /api/practice/queue`, **Jordan Lee £3,000 Lie Detector** (AI assistant email claiming client income vs. Jordan's voice note saying personal savings transfer). |
| **Close & VAT Return** | **Q2 Calibration** + **Q3 9-Box HMRC VAT Return** across Lloyds CSV, Stripe, TillPoint (`VFOOD4220` 20% vs `VFOOD7720` 0%), Peppol XML, USD exports (`VAT Notice 703`), and `LCR-1238+` template switch. | Exact Q2 match to `vat-return-26A2-larkhall.json` (**£1,532.17** net VAT due); click-through **Evidence Drawer**; one-click **Ingest This Week (1–4 Dec)** clearing Q1 (£300 float) + 2 receipts + 1 consolidated WhatsApp chase. |
| **Trust Shield** | Adversarial security quarantine & supplier price-list audit. | Quarantines `brewline_equipment_BE-4289.pdf` (**prompt injection**); blocks `bluebell_bank_update.eml` (**BEC wire fraud** `12-39-99` vs Peppol `BCI-5549.xml` `12-35-10`); flags **£912.00** in Pressmark/Bluebell overcharges. |
| **Pocket FD (Advise)** | Deterministic **Profit-to-Cash Bridge** + interactive 12-week **Steamline Coffee Deal Simulator**. | Bridges £17,245 Q3 profit to −£9,299 bank movement; models 1,400 kg/mo 60-day terms (**−£8,542 cash cliff**) vs. safe counter-offer (≤27d terms or 10% deposit). |
| **Audit Trail & 2048 PQC Seal** | Partner accountability (`Executed By` vs `Accountable Owner` — zero bare `"auto"`), one-click **Fiona Keane, ACA** sign-off, and offline **NIST FIPS 204 ML-DSA-65** cryptographic seal. | `POST /api/audit/sign-off`, `POST /api/audit/verify-pqc`, `POST /api/audit/tamper-test` (`InvalidSignature` on 1p tamper), `GET /api/audit/pqc-bundle.json`, **ElevenLabs** morning briefing. |
| **Working Papers Export** | Tom Harlow-style 6-sheet Excel workbook (`W0..W5`) with live formulas. | `GET /api/exports/working-papers.xlsx` |
| **Native iOS Companion & ASSURE Voice** | SwiftUI iPhone app (`ios/CloseOSCompanion/`) + authenticated read-only voice Q&A (`backend/voice/`). | Live Monday Queue, Shield, Sign-Off, and Voice Call views synced to FastAPI. |
| **Interactive PDF Guide & Demo Pipeline** | Daymark-style 6-page clickable PDF guide (`docs/CloseOS-Interactive-Guide.pdf`) + automated narration/capture pipeline (`demo/`). | 33 internal PDF `/Link` annotations; Remotion + ElevenLabs TTS storyboard. |

---

## Repository Layout

```text
.
├── AGENTS.md                        # Shared operating rules for Antigravity, Claude Code, Codex CLI, Devin
├── SPEC.md                          # Locked architecture, Decimal JSON schemas, FastAPI contracts
├── PROGRESS.md                      # Timestamped Wave 0–6 engineering & verification ledger
├── backend/
│   ├── api/main.py                  # FastAPI server (:8000) with CORS & immutable audit log
│   ├── engine/                      # Decimal close engine, Trust Shield, Pocket FD, workspace
│   ├── ingest/                      # Deterministic CSV/XML/PDF/EML/WhatsApp parsers, price audit, .xlsx, practice triage
│   ├── integrations/                # ElevenLabs TTS/STT (with cache) & n8n webhook adapters (dry-run safe)
│   ├── security/pqc_mldsa.py        # Offline-verifiable NIST FIPS 204 ML-DSA-65 + SHA3-256 audit seal
│   └── voice/                       # ASSURE Voice authenticated read-only Q&A & Twilio adapter
├── frontend/                        # Vite + React + TypeScript Institutional FinOps Console (:5173)
├── ios/CloseOSCompanion/            # Native SwiftUI iOS companion app
├── demo/                            # Automated 2-minute demo narration, capture & Remotion pipeline
├── docs/CloseOS-Interactive-Guide.pdf # 6-page Daymark-style clickable product guide
├── data/keane-keith-pack/           # Keane & Keith synthetic accounting dataset (CC BY 4.0)
└── tests/                           # 10 automated pytest suites (409 tests)
```

---

## Quick Start & Verification

Requires **Python 3.10+** and **Node.js 18+**. Run from the repository root:

```bash
# 0. Install backend dependencies
python3 -m pip install -r requirements.txt

# 1. Run full backend & integration test suite (verified: 409 passed, 0 failed)
python3 -m pytest

# 2. Build institutional FinOps console (TypeScript + Vite)
cd frontend && npm install && npm run build

# 3. Run live stack locally
uvicorn backend.api.main:app --port 8000
cd frontend && npm run dev

# 4. Verify starter kit integrity & portability
python3 scripts/verify-setup.py
```
