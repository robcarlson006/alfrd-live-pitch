# Timing and handoffs (target: 2:00 before Q&A)

Judges' golden rule: about **20s pain, 70s live product, 30s architecture & viability**. Spoken words are counted from
`say` by `check-spine.ts`. About 160 words a minute is a brisk but clear stage pace; rehearse with a stopwatch.

| # | Slide | Speaker | Section | Words (approx.) | Seconds at 160 wpm | Handoff line (no cue: the next speaker's first words fire their slide) |
| :-: | :--- | :--- | :--- | :-: | :-: | :--- |
| 1 | `hook-pain` | Panshul | Pain | 40 | 15 | — |
| 2 | `closeos-intro` | Panshul | Pain → product | 24 | 9 | "Gabriel?" |
| 3 | `q2-calibration` | Gabriel | Product | 34 | 13 | — |
| 4 | `q3-reconciliation` | Gabriel | Product | 36 | 13 | "Rob?" |
| 5 | `this-week-chase` | Rob (drives the live app) | Product | 40 | 15 | "Clinton?" |
| 6 | `trust-shield` | Clinton | Product | 42 | 16 | — |
| 7 | `pqc-seal` | Clinton | Product | 36 | 13 | "Panshul?" |
| 8 | `pocket-fd` | Panshul | Product | 35 | 13 | (pass to Gabriel, or straight to Rob if slide 9 is off) |
| 9 | `practice-triage` *(optional)* | Gabriel | Product | 32 | 12 | "Rob?" |
| 10 | `assure-ecosystem` | Rob | Architecture | 23 | 9 | — |
| 11 | `close-mic-drop` | Rob | Architecture & close | 46 | 17 | — |

Total about **2:25 with every slide, about 2:13 without `practice-triage`** at 160 wpm (`check-spine.ts` counts a looked-up
figure such as "£1,532.17" as several words, so the spoken total is a little lower). If the rehearsal runs long, cut in
this order:

1. Switch off `practice-triage` on the operator panel (it is `optional: true`). Panshul hands straight to Rob: "Rob?"
2. Gabriel drops the three VAT codes in `q3-reconciliation` and says "every UK VAT rule, from beans to exports".
3. Clinton drops the price-list sentence in `trust-shield`.

## Live demo (Rob, `this-week-chase`)

Rob drives the embedded CloseOS app while the slide builds: **Ingest This Week** → Maya's `.opus` note clears the £300
float → two receipt photos clear two card receipts, and Box 4 updates → one WhatsApp chase is drafted. If the CloseOS
backend is down, the slide still tells the story: every point has its own cue.

Clinton's slides (`trust-shield`, `pqc-seal`) can be shown live in the same app (Trust Shield panel; **Run 1p Tamper
Test** → `InvalidSignature`) if time allows. Clinton narrates, Rob clicks.

## The loop pedal

Each slide fires on its speaker's first words (column "fires on" in `check-spine.ts`). Each bullet waits for its own
phrase, so the points land as they are said. The teleprompter highlights those phrases. If a cue is missed, the operator
presses **Next**: the same thing happens.
