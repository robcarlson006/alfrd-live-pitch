# alfrd-live-pitch

Live-built, voice-driven presentation app for the **ALFRD Hackathon (CloseOS)** pitch, powered by the `nvda-live-pitch` cue-driven animation engine and re-themed to the CloseOS FinOps palette.

## Repository Map

- `app/` — Vite + React frontend (`/stage`, `/operator`) and Node/WebSocket backend (`server/`), shared types (`shared/`), and build/data scripts (`scripts/`).
- `data/` — Normalized datasets (`data/clean/`) used by charts and live Q&A slides.
- `docs/` — Scripted pitch spine (`docs/script/`) and pre-cached Q&A bank (`docs/qa-bank/`).
- `sources/` — Read-only reference materials from `alfrd-hackathon`.
- `start.sh` — Convenience launcher for local development.

## Quick Start

```bash
git clone https://github.com/robcarlson006/alfrd-live-pitch.git
cd alfrd-live-pitch/app
cp .env.example .env
npm install
npm run dev
```

Run tests and production build:

```bash
cd app && npm test && npm run build
```

## 4-Lane Parallel Development

| Lane | Owner | Branch | Scope |
| :--- | :--- | :--- | :--- |
| 1 | Claude Code #1 (Opus 5.5 Medium) | `feat/visual-scenes` | Stage scenes, visual effects, FinOps CSS, figures, answer visuals |
| 2 | Claude Code #2 (Opus 5.5 Medium) | `feat/director-script` | Server AI/director/cues/deepgram/evidence, pitch script, Q&A bank |
| 3 | Codex CLI | `feat/operator-charts` | Operator UI, teleprompter, charts, hooks, shared types, server state/index/tests |
| 4 | Devin Max | `feat/devin-data-qa` | Clean datasets (`data/clean/`), data scripts (`app/scripts/`), fallback deck |
