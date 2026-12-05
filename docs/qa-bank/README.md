# Q&A bank

- [`answers.yaml`](answers.yaml): 18 pre-approved judge answers, loaded by `app/server/bank.ts`. Each appears instantly
  (no AI call, no internet) when a judge's question matches one of its `ask` phrases, or when the operator picks it.
- [`QA_PREP.md`](QA_PREP.md): the spoken answer, owner and follow-ups for each one, grouped by judge (ALFRD, McKinsey,
  Wise, Kickstart, Meta) plus the meta-question "is this presentation building itself live?".

The rules are the same as the spine's: figures only as `{{dataset | series | x}}` from `data/clean`, never typed. Check
with `cd app && npx tsx ../docs/script/check-spine.ts`.
