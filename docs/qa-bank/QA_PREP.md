# Judge Q&A prep: CloseOS, ALFRD Hackathon

Each answer below has an **owner** (who speaks), a **spoken answer** (about 20 seconds), and the **slide** that appears
(the `id` in `answers.yaml`). The slide comes up by itself when the question matches; the operator can also pick it
from the bank. Every figure here is verified (`AGENTS.md`, `SPEC.md`, `PROGRESS.md`). If a judge asks for a figure we
don't have, say so. Never estimate it.

**Golden rules for the room**
- Answer first, then the proof, then (only if true) the limit. Never open with a concession.
- Figures we can say: £3,436.27 · £1,904.10 · £1,532.17 (Q2, penny-exact) · 582/582 tests · 5 clients · £3,000 (Jordan
  Lee) · £300 float · 5 → 3 missing card receipts · 60 → 30 days (Steamline) · FIPS 204 ML-DSA-65 + SHA3-256 · 1p tamper test.
- Figures we **cannot** say: hours saved, pricing, customers, revenue, market size. Say "we haven't measured that yet,
  and here's how we would".

---

## ALFRD (Sammi Teki): deterministic accuracy, human accountability, audit

### "How do you stop the LLM hallucinating numbers?" · `llm-maths` · Gabriel
"It never gets the chance. Every sum runs in Python `Decimal`, rounded half-up, and money travels as decimal strings.
The model reads documents, triages and drafts the chase. It never does arithmetic. The proof is the Q2 return: recomputed
from raw records, £1,532.17 net VAT, a zero difference from what was filed with HMRC."
*Follow-up "what if the model misreads a document?"*: "A misread can't change a total without a source row. Anything
ambiguous becomes an exception for a named human."

### "Who is accountable when the agent gets something wrong?" · `accountability` · Clinton
"A named person, always. We removed every bare 'auto' label. Each audit event says whether a rule engine, AI triage or a
human acted, and who owns it: Fiona Keane, ACA, as engagement partner, or Tom Harlow, AAT, for bookkeeping. When Fiona
signs off, that's an event too, and the ledger is re-sealed."

### "Could someone use the voice agent to change the books?" · `voice-guardrail` · Rob
"No. ASSURE Voice is read-only by design: callers are authenticated, and it answers from the engine's own figures. It
can explain; it cannot approve. Approvals happen in the console, by a named human, and land in the sealed audit log."

### "Does Trust Shield only catch the attacks you planted?" · `injection-coverage` · Clinton
"The rule is general: text inside a document can never approve a payment, only a named human can. Bank-detail changes
are always checked against the verified Peppol e-invoice. Honestly, we've tested the threats in this pack; wider
red-teaming is the next step."

## McKinsey: measurable ROI, buyer, scale

### "How many hours does this save a practice?" · `roi-hours` · Panshul
"We haven't timed it yet, and we won't make a number up. What we can count: this week alone, missing card receipts went
from five to three with no chase, and one Monday queue covers all five clients instead of client-by-client review. The
measure is a pilot: reviewer time per close, exceptions outstanding, and corrections."

### "Does this scale beyond one practice?" · `scale` · Gabriel
"It already runs across every client in the Keane & Keith pack: five, ranked by HMRC deadline and risk. The inputs are
standard UK formats: bank CSVs, Stripe, Peppol UBL, HMRC VAT boxes. And every new client starts with the same gate: match
a filed return to the penny before we trust anything else."

### "Who buys this, and who uses it?" · `buyer` · Panshul
"UK accounting practices. The user is the senior bookkeeper closing the quarter, like Tom. The buyer is the partner who
carries the sign-off risk, like Fiona. And the founder gets the answer she actually wanted: why cash is down."
*Follow-up "pricing?"*: "Not set yet. We'd test it in the pilot."

## Wise: multi-currency precision, zero float, payment-detail fraud

### "How do you handle the USD export invoices?" · `multi-currency` · Gabriel
"USD exports are converted at HMRC's published monthly exchange rates, in `Decimal`, and zero-rated under VAT Notice 703.
Each converted line keeps its rate, its source row and its rule, so you can audit the conversion, not just the total."

### "How do you avoid floating-point rounding errors?" · `zero-float` · Gabriel
"There are no floats for money anywhere. Python `Decimal` with ROUND_HALF_UP, and decimal strings across the API, guarded
by zero-float API contract tests. That's why the Q2 difference is exactly zero, not zero point zero zero zero one."

### "How do you verify a supplier's bank details aren't fraudulent?" · `bank-detail-fraud` · Clinton
"An email asking to change bank details is checked against the supplier's verified Peppol UBL invoice. Bluebell's email
came from a look-alike domain with sort code 12-39-99; the Peppol invoice says 12-35-10. Blocked, critical alert, and
the details only change after a named human approves."

## Kickstart: speed, real pain, live end to end

### "How much of this did you build today?" · `build-speed` · Rob
"All of it, in logged waves. We locked a contract first, then four AI coding agents built in parallel, each in its own
lane. Every wave and merge is in our build ledger with its commit, and we finished with 582 of 582 tests passing."

### "Is this a real problem founders have?" · `real-pain` · Panshul
"It's the question every founder asks at quarter end: sales are up, so why is cash down? Pocket FD answers it with a
profit-to-cash bridge, then tests a real decision: Steamline's 60-day terms open a cash cliff, and 30 days closes it."

### "Is the demo real, or is it mocked?" · `live-or-mocked` · Rob
"Real files, a real engine and a real filed return. Every figure comes from the raw Keane & Keith pack, and the Q2 result
matches what was filed with HMRC. The voice and webhook integrations have dry-run modes, so the demo also works offline."

## Meta: architecture, orchestration, engineering discipline

### "Walk us through the architecture." · `architecture` · Rob
"Raw files go into deterministic parsers, which produce typed records with a source row and a hash. A `Decimal` close
engine computes; agents only triage, chase and explain. Trust Shield sits in front of anything that moves money, and
every step emits an immutable audit event, sealed post-quantum. FastAPI on top; a React console, voice and iOS as clients."

### "How did four agents build it without conflicts?" · `agent-orchestration` · Rob
"Contract first: data shapes and endpoints locked before any code. Then each agent owned disjoint files on its own
branch, and merges were serial, behind a passing test gate. This deck was built the same way."

### "What do the tests actually cover?" · `tests` · Gabriel
"582 of 582 passing: engine, ingest, API contract, post-quantum and voice suites, plus seeded synthetic stress tests. The
Q2 penny match is itself a test, against the filed HMRC return."

### "Why post-quantum, and how can an auditor verify the seal?" · `post-quantum` · Clinton
"Audit trails have to outlive today's signatures, so we use NIST's post-quantum standard: FIPS 204, ML-DSA-65, over a
SHA3-256 hash chain. The bundle downloads as JSON and verifies offline, without us. Change one penny and verification
returns InvalidSignature. We run that test live."

## The meta-question

### "Wait, is this presentation actually building itself live?" · `live-deck` · Rob
"Yes. It's been listening the whole time. Speech-to-text hears our script's cue phrases and builds each point as we say
it, and your question was matched to a prepared answer. Same rule as CloseOS: the AI picks what to show, but every
number is looked up. It never writes one."

---

## If nothing matches

The app searches our evidence and builds an answer live, or tells the operator it needs a clarification. Whoever owns
the topic answers out loud while it builds. If the answer is "we don't know", say: "That isn't in our dataset. Here is
what we can show." Then name the nearest verified figure.
