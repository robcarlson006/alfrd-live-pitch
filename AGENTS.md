# AGENTS.md — ALFRD Live Pitch (CloseOS)

## Mission
Live-built, voice-driven presentation app for the **ALFRD Hackathon (CloseOS)** pitch. Reuses the `nvda-live-pitch` animation and streaming cue engine in `app/`, rebranded to the **CloseOS FinOps palette** with **zero NVIDIA branding**.

## Core Rules (Non-Negotiable)
1. **Read-Only Reference**: Keep `sources/` strictly read-only. Never modify files in `sources/`.
2. **Zero Invented Numbers**: Every financial figure, threat ID, and metric must come from `data/clean/` or the verified CloseOS numbers below. Never let an LLM invent numbers.
3. **Zero NVIDIA Branding**: Strip all NVIDIA, NVDA, Blackwell, CUDA, and green-GPU references from scenes, styles, scripts, and Q&A. Use CloseOS FinOps branding and palette.
4. **Lane Isolation**: Edit only the files assigned to your lane below. Never edit another lane's files.
5. **Verification Gate**: Before merging any branch to `main`, run `cd app && npm test && npm run build`.

## Verified CloseOS Numbers (Source of Truth)
- **Q2 VAT Exact Penny Match**:
  - `vatDueSales`: `£3,436.27`
  - `vatReclaimed`: `£1,904.10`
  - `netVatDue`: `£1,532.17`
- **Trust Shield**:
  - `THREAT-INJ-001`: `brewline_equipment_BE-4289.pdf` (prompt injection caught & quarantined)
  - `THREAT-BEC-001`: `bluebell_bank_update.eml` (spoofed bank details `12-39-99` / `99887766` vs Peppol verified `12-35-10` / `81002345`)
- **Cryptographic Audit Proof**:
  - `NIST FIPS 204 ML-DSA-65` + `SHA3-256` with `1p` tamper test
- **Engineering Verification**:
  - `582/582` tests passing

## 4 Zero-Conflict Parallel Lanes

| Agent / Tool | Model / Mode | Branch | Owned Files |
| :--- | :--- | :--- | :--- |
| **Claude Code #1** | Opus 5.5 Medium | `feat/visual-scenes` | `app/src/scenes/**`, `app/src/styles.css`, `app/src/effects.css`, `app/src/Effects.tsx`, `app/src/Stage.tsx`, `app/src/CoreArray.tsx`, `app/src/Figures.tsx`, `app/src/AnswerVisual.tsx`, `app/src/answer-visual.css` |
| **Claude Code #2** | Opus 5.5 Medium | `feat/director-script` | `app/server/{ai,director,cues,evidence,bank,research,deepgram}.ts`, `docs/script/**`, `docs/qa-bank/**` |
| **Codex CLI** | — | `feat/operator-charts` | `app/src/{Operator,Teleprompter,LivePanel,Chart,ChartLibrary}.tsx`, `app/src/live-panel.css`, `app/src/teleprompter.css`, `app/src/useShow.ts`, `app/src/useSpeech.ts`, `app/shared/**`, `app/server/{state,index}.ts`, `app/server/*.test.ts` |
| **Devin Max** | — | `feat/devin-data-qa` | `data/clean/**`, `app/scripts/**`, `fallback/**` |
