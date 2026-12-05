# Timing and handoffs: strict 3:00 finalist clock

**Target 2:45–2:55 spoken** (a 5–15 s buffer under the hard 3:00 stop). Current estimate: **2:52 with every slide,
2:40 with `practice-triage` switched off.**

`check-spine.ts` estimates the clock and **fails** if any speaker window ends late or the total passes 2:55:

- spoken words from `say` at **150 wpm** (a looked-up figure such as "£1,532.17" counts as several words, so the real
  spoken time is a little shorter, which is extra buffer);
- **+1 s per handoff** ("Gabriel?" and the next speaker stepping in);
- **+ live-app holds**, a pause where the speaker lets the app land on screen: `ingest_this_week` 3 s, `tamper_test`
  2 s, `verify_pqc` 1 s. Other commands (view switches, the calibration panel, the VAT box) happen while the speaker keeps talking.

```bash
cd app && npx tsx ../docs/script/check-spine.ts data/clean
```

## Per-speaker schedule

| Window | Speaker | Slide | Words | Est. s | Ends at | Live CloseOS app (autopilot) | Handoff |
| :-- | :-- | :-- | :-: | :-: | :-: | :-- | :-- |
| **0:00–0:30** | Panshul | `hook-pain` | 43 | 17.2 | 0:17 | — | — |
| | Panshul | `closeos-intro` | 29 | 11.6 | **0:29** | — | "Gabriel?" |
| **0:30–1:05** | Gabriel | `q2-calibration` | 38 | 16.2 | 0:45 | slide: `navigate close`, `show_calibration true` | — |
| | Gabriel | `q3-reconciliation` | 39 | 15.6 | **1:01** | slide: `show_calibration false` · on "**click any VAT box**": `select_vat_box 5` | "Rob?" |
| **1:05–1:40** | Rob | `this-week-chase` | 65 | 30.0 | **1:31** | slide: `navigate close` · on "**Ingest this week**": `ingest_this_week` (3 s hold) | "Clinton?" |
| **1:40–2:15** | Clinton | `trust-shield` | 42 | 17.8 | 1:48 | slide: `navigate shield` (THREAT-INJ-001, THREAT-BEC-001) | — |
| | Clinton | `pqc-seal` | 41 | 19.4 | **2:08** | slide: `navigate audit` · on "**hash chain**": `verify_pqc` · on "**one penny**": `tamper_test` → InvalidSignature | "Panshul?" |
| **2:15–2:40** | Panshul | `pocket-fd` | 31 | 13.4 | 2:21 | slide: `navigate advise` (Steamline 60 vs 30 days) | "Gabriel?" |
| | Gabriel | `practice-triage` *(optional)* | 29 | 12.6 | **2:34** | slide: `navigate practice` | "Rob?" |
| **2:40–2:55** | Rob | `assure-ecosystem` | 15 | 7.0 | 2:41 | — | — |
| | Rob | `close-mic-drop` | 29 | 11.6 | **2:52** | — | — |

**Total: 401 words, about 2:52 (172 s).** Per speaker: Panshul about 42 s, Gabriel about 44 s, Rob about 49 s,
Clinton about 37 s. Rob's and Clinton's windows each finish a few seconds early, so the live app can be slow by
that much without pushing anyone later.

## The live-app autopilot

Each `demoActions` entry in `spine.yaml` is a `CloseOsDemoCommand` payload plus a `beat`. Beat 0 is sent when the slide
fires. Beat N is sent when bullet N's cue is heard, so the click lands on the spoken word. Nobody touches the mouse:

1. **Gabriel**: "First, trust" → CloseOS opens the Q2 calibration (26A2, £1,532.17 net VAT). "Click any VAT box" → Box 5 opens its source rows.
2. **Rob**: "the live app" → Close view. "**Ingest this week**" → the app clicks **Ingest This Week**: Maya's `.opus` voice note
   clears the £300 float, two receipt photos clear two card receipts, and Box 4 VAT reclaimed updates live. Rob pauses about 3 s here.
3. **Clinton**: "Trust Shield" → Trust Shield view (THREAT-INJ-001 quarantined, THREAT-BEC-001 blocked). "Audit trail" →
   Audit Trail. "Hash chain" → **Verify PQC Seal**. "One penny" → **Run 1p Tamper Test** → `InvalidSignature`.
4. **Panshul** "Pocket FD" → Advise view. **Gabriel** "Monday queue" → Practice view.

The operator panel's demo buttons (Q2 Proof, Ingest This Week, Trust Shield, Verify PQC, 1p Tamper Test, Pocket FD,
Practice Queue, Reset Demo) send the same commands if a cue is missed. Press **Reset Demo** before going on stage.
If the CloseOS app is down, every point still has its own cue, so the slides tell the story without it.

## If the rehearsal runs long, cut in this order

1. Switch off `practice-triage` on the operator panel (it is `optional: true`): saves about 13 s. Panshul hands straight to Rob: "Rob?"
2. Rob drops "Open exceptions: 21 down to 18" in `this-week-chase` (the bullet still shows it): saves about 4 s.
3. Gabriel drops the three VAT codes in `q3-reconciliation` and says "every UK VAT rule, from beans to exports": saves about 3 s.

Never cut the cue words (bold in the teleprompter): they build the slide and click the app.

## The loop pedal

Each slide fires on its speaker's first bold words ("fires on" in the checker). Each bullet waits for its own phrase,
so the points land as they are said, and any `demoActions` on that beat click the app at the same moment. If a cue is
missed, the operator presses **Next**, and the same thing happens. The server sends the demo beats crossed by any build,
whether it came from a cue or from Next (`demoActionsBetween` in `app/shared/schema.ts`, on the `feat/3min-autopilot-stage` lane).
