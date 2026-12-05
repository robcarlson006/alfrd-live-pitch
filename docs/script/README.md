# Script spine

The whole scripted pitch lives in [`spine.yaml`](spine.yaml): 11 slides with locked ids, four speakers (Panshul, Gabriel,
Clinton, Rob), and the cue phrases that build each slide and point as it is said. The file explains its own fields.

- [`TIMING.md`](TIMING.md): who speaks when, word budgets against the 2:00 target, handoffs, and what to cut.
- [`DATA-CONTRACT.md`](DATA-CONTRACT.md): the exact datasets, series and x values the script reads from `data/clean`.
- [`contract/`](contract/): reference datasets holding verified CloseOS figures only (`null` where not yet verified).
- [`check-spine.ts`](check-spine.ts): validates the spine and the Q&A bank with the server's own loaders.

The server reloads `spine.yaml` when you save it. If a slide is invalid (for example, it names a dataset that doesn't
exist), the operator panel shows the error and keeps the last good version.
