# UI-DESIGN-SYSTEM.md — Institutional FinOps Design System

> **Target Aesthetic**: **Wise / Ramp / Stripe / Linear / Mercury**. Calm, high-density, audit-ready financial software.

## 1. Visual Tokens (Defined in `templates/fintech-tokens.css`)
- **Surfaces**:
  - Canvas background: `#F8F9FA`
  - Elevated card / table surface: `#FFFFFF`
  - Subtle header / zebra row: `#F3F4F6`
- **Borders**:
  - Hairline 1px borders: `#E5E7EB` (no heavy drop shadows)
- **Semantic Colors**:
  - Primary Action / Matched: **Emerald** `#0F766E` (tint `#ECFDF5`)
  - Warning / Tolerance Review: **Amber** `#B45309` (tint `#FFFBEB`)
  - Hard Mismatch / Exception: **Crimson** `#B91C1C` (tint `#FEF2F2`)
  - Primary Ink: `#111827`, Secondary Ink: `#4B5563`, Muted Ink: `#6B7280`

## 2. Typography & Numbers
- **UI Sans**: `Inter`, system-ui, sans-serif
- **Financial & ID Mono**: `JetBrains Mono`, ui-monospace, monospace
- **Mandatory Rule**: Apply `font-variant-numeric: tabular-nums` to **every** amount, variance, percentage, timestamp, and transaction ID so ledger columns align vertically.

## 3. Strictly Banned AI-Slop Telltales
Do **NOT** ship any of the following—`judge-reviewer` will fail the PR:
1. Purple/cyan/indigo SaaS gradients or dark-mode neon glow cards.
2. Emoji headers (`🚀`, `✨`, `💰`) in navigation, KPI cards, or section titles.
3. Fake hardcoded KPI numbers (`"$1.2M saved"`, `"99.9% accuracy"`) not computed from live backend records.
4. LLM-computed arithmetic—every sum, delta, and variance shown in the UI must come from deterministic backend `Decimal` / integer minor-unit calculations.
5. Gratuitous charts that hide the actual line-item reconciliation evidence.

## 4. Core FinOps Screen Layout
1. **Top Bar (48px)**: Workspace name, active reconciliation period/batch, deterministic status pill, primary CTA (`Run Reconciliation` / `Export Audit CSV`).
2. **KPI Strip (4 compact cards max)**: Total Volume, Auto-Matched %, Open Exceptions, Net Unreconciled Delta (all `tabular-nums`).
3. **Split Ledger & Exception Queue**:
   - Left/Main (65%): Dense data table with status pill, source ID, counterparty, expected vs. actual, deterministic delta, rule/confidence.
   - Right Drawer (35%): Selected exception evidence, audit trail timeline, and 1-click actions (`Approve Match`, `Flag Discrepancy`, `Settle`).
