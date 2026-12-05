# CLAUDE.md

Read `AGENTS.md` before doing any work in this repository.

## Mandatory Rules for Claude Code Terminals
1. **Follow `AGENTS.md`**: Respect the mission, verified CloseOS numbers, and read-only `sources/` rule.
2. **Strict Lane Isolation**: Work only on your assigned branch (`feat/visual-scenes` for Claude Code #1, `feat/director-script` for Claude Code #2) and touch only the files listed in your lane in `AGENTS.md`.
3. **Reuse the Animation Engine**: Preserve and adapt the `app/` animation and cue-driven stage architecture from `nvda-live-pitch` using the CloseOS FinOps palette—remove all NVIDIA branding.
4. **Zero Invented Numbers**: Never fabricate financial figures, test counts, or threat IDs. Use only verified CloseOS figures from `AGENTS.md` and `data/clean/`.
5. **Verify Before Done**: Always run:
   ```bash
   cd app && npm test && npm run build
   ```
