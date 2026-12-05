import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { ClientMsg, CloseOsDatasetKey, CloseOsSlideId, Dataset, SpineSlide as SpineSchema, elementCount, isUnverified, stepsOf, zoomAt, type ShowState, type SpineSlide } from '../shared/schema.ts';
import { JUDGE_TOPICS } from '../shared/judges.ts';
import { cueScore, findCue, words } from './cues.ts';
import { addDraft, apply, checkSlide, emptyState, isIgnoringUtterance, loadSpine, probeCloseOsStatus, relocate, runReport, type Ctx } from './state.ts';
import { datasets, q2, slideIds, spine } from './closeos-fixture.test.ts';

const ctx: Ctx = { datasets, spine };
const runWith = (context: Ctx, s: ShowState, ...msgs: unknown[]) =>
  msgs.reduce<ShowState>((acc, m) => {
    const r = apply(acc, m, context);
    assert.ok(typeof r !== 'string', r as string);
    return r;
  }, s);
const run = (s: ShowState, ...msgs: unknown[]) => runWith(ctx, s, ...msgs);
const say = (text: string) => ({ type: 'transcript', text, final: true });
const interim = (text: string) => ({ type: 'transcript', text, final: false });
const idx = (id: string) => spine.findIndex((s) => s.id === id);
const go = (id: string) => run(emptyState(), { type: 'goto', index: idx(id) });
const calibration = spine[idx('q2-calibration')];
const answer = { id: 'qa-evidence', answer: true as const, layout: 'statement' as const, title: 'VAT evidence', bullets: [], sources: [] };

test('the locked CloseOS identifiers validate without narrowing shared slides and charts', () => {
  assert.deepEqual(CloseOsSlideId.options, slideIds);
  assert.deepEqual(CloseOsDatasetKey.options, [
    'q2_calibration', 'q3_vat_breakdown', 'this_week_delta', 'trust_shield_threats',
    'pqc_audit_metrics', 'pocket_fd_bridge', 'practice_queue', 'engineering_proof',
  ]);
  assert.equal(CloseOsSlideId.safeParse('qa-live').success, false);
  assert.equal(CloseOsDatasetKey.safeParse('missing_dataset').success, false);
  assert.equal(Dataset.safeParse({ ...q2, series: { Amount: ['1532.17'] } }).success, false);
  assert.equal(SpineSchema.safeParse({ ...calibration, cues: [] }).success, false);
  assert.equal(ClientMsg.safeParse({ type: 'draft', action: 'publish', id: 'x' }).success, false);
});

test('the local health probe reports validated connectivity beside verified demo metrics', async () => {
  const status = await probeCloseOsStatus(async (url, init) => {
    assert.equal(String(url), 'http://localhost:8000/api/health');
    assert.ok(init?.signal);
    return Response.json({ status: 'ok', client: 'larkhall', this_week_ingested: true });
  });
  assert.deepEqual(status, {
    connection: 'online', client: 'Larkhall Q3', tests: '582/582 tests', seal: 'ML-DSA-65 Sealed', thisWeekIngested: true,
  });
});

test('failed and malformed health responses retain the verified cached metrics', async () => {
  for (const request of [
    async () => { throw new Error('connection refused'); },
    async () => new Response('bad', { status: 503 }),
    async () => new Response('not JSON'),
    async () => Response.json({ status: 'ok', client: 'larkhall', this_week_ingested: 'yes' }),
  ]) {
    assert.deepEqual(await probeCloseOsStatus(request), {
      connection: 'offline', client: 'Larkhall Q3', tests: '582/582 tests', seal: 'ML-DSA-65 Sealed',
    });
  }
});

test('spine files resolve spoken values and reject duplicate IDs and missing evidence', (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'closeos-spine-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const file = path.join(dir, 'spine.yaml');
  const raw = { ...spine[0], say: 'Net VAT is {{q2_calibration | Amount | Net VAT}}.' };
  const read = (entries: unknown[]) => {
    fs.writeFileSync(file, JSON.stringify(entries));
    return loadSpine(datasets, file);
  };
  assert.equal(read([raw])[0].say, 'Net VAT is £1,532.17.');
  assert.throws(() => read([raw, raw]), /duplicate id/);
  assert.throws(() => read([{ ...raw, say: '{{q2_calibration | Missing | Net VAT}}' }]), /No spoken value/);
});

test('zoom waits for its chart and chart data must exist', () => {
  const start = go(calibration.id);
  assert.deepEqual(stepsOf(calibration).at(-1), { zoom: 'Net VAT' });
  assert.equal(start.reveal, 2);
  assert.equal(zoomAt(calibration, start.reveal), null);
  assert.equal(zoomAt(calibration, run(start, say('net VAT reconciles')).reveal), 'Net VAT');
  const steps = stepsOf(calibration);
  assert.match(checkSlide({ ...calibration, steps: [steps.at(-1)!, ...steps.slice(0, -1)] }, datasets)!, /before the chart/);
  assert.match(checkSlide({ ...calibration, steps: [...steps.slice(0, -1), { zoom: 'Unknown' }] }, datasets)!, /not an x value/);
  assert.match(checkSlide({ ...calibration, steps: [{ chart: true }] }, datasets)!, /every bullet/);
  assert.match(checkSlide({ ...calibration, chart: { ...calibration.chart!, datasetKey: 'missing' } }, datasets)!, /Unknown dataset/);
});

test('slide values must be sourced and the operator sees unverified data', () => {
  assert.match(checkSlide({ ...calibration, title: 'Net VAT was £1,532.17' }, datasets)!, /Hand-typed number/);
  assert.match(checkSlide({ ...calibration, title: '{{q2_calibration | Missing | Net VAT}}' }, datasets)!, /No value/);
  assert.equal(checkSlide(calibration, datasets), null);
  assert.equal(isUnverified(calibration, Object.fromEntries(datasets)), false);
  assert.equal(isUnverified({ ...calibration, bullets: ['{{unverified_fixture | Amount | Net VAT}}'] }, Object.fromEntries(datasets)), true);
});

test('only current approval queue entries can put an answer on the stage', () => {
  const start = go('q2-calibration');
  for (const slide of [answer, { ...answer, id: 'gen-answer', answer: undefined }]) {
    assert.match(apply(start, { type: 'push', slide }, ctx) as string, /approval queue/);
  }
  const prepared = { id: 'prepared', kind: 'answer', heard: 'How was VAT matched?', from: 'prepared', at: 0, slide: answer } as const;
  const queued = addDraft(addDraft({ ...start, autoShow: true }, prepared), { ...prepared, id: 'web', from: 'web' });
  assert.equal(queued.live, start.live);
  assert.deepEqual(queued.drafts.map(({ id }) => id), ['prepared', 'web']);
  const rejected = run(queued, { type: 'draft', action: 'reject', id: 'web' });
  assert.equal(rejected.live, start.live);
  assert.deepEqual(rejected.drafts.map(({ id }) => id), ['prepared']);
  assert.match(apply(rejected, { type: 'draft', action: 'show', id: 'web' }, ctx) as string, /no longer in the queue/);
  const approved = run(rejected, { type: 'draft', action: 'show', id: 'prepared' });
  assert.equal(approved.live?.id, answer.id);
  assert.deepEqual(approved.drafts, []);
  const resumed = run(approved, { type: 'resume' });
  assert.deepEqual([resumed.live?.id, resumed.reveal], [start.live?.id, start.reveal]);
});

test('each judge quick-fire topic queues one valid prepared answer and waits for approval', () => {
  const start = go('closeos-intro');
  for (const topic of JUDGE_TOPICS) {
    const msg = { type: 'judge', topic };
    const queued = run({ ...start, autoShow: true }, msg);
    assert.equal(queued.live, start.live);
    assert.equal(queued.drafts.length, 1);
    const [draft] = queued.drafts;
    assert.equal(draft.from, 'prepared');
    assert.equal(draft.slide.id, `qa-judge-${topic}`);
    assert.equal(checkSlide(draft.slide, datasets), null);
    assert.equal(run(queued, msg), queued);
    const approved = run(queued, { type: 'draft', action: 'show', id: draft.id });
    assert.equal(approved.live?.id, draft.slide.id);
    assert.deepEqual(approved.drafts, []);
  }
  assert.equal(ClientMsg.safeParse({ type: 'judge', topic: 'unknown' }).success, false);
});

test('the approval queue retains only the five latest answers', () => {
  let state = go('hook-pain');
  for (let i = 0; i < 6; i++) state = addDraft(state, { id: String(i), kind: 'answer', heard: 'Question', slide: answer, from: 'prepared', at: i });
  assert.deepEqual(state.drafts.map(({ id }) => id), ['1', '2', '3', '4', '5']);
  assert.equal(state.live?.id, 'hook-pain');
});

test('push-to-talk and pending answers suppress cue triggers through the trailing final', () => {
  const start = go('closeos-intro');
  const held = run(start, { type: 'question', action: 'start' }, say('Why does this work?'), interim('HMRC exact penny'));
  assert.equal(held.question, 'Why does this work?');
  assert.equal(held.questionTail, 'HMRC exact penny');
  assert.equal(held.index, start.index);
  const released = run(held, { type: 'question', action: 'answer' });
  assert.ok(isIgnoringUtterance(released));
  const final = run(released, say('HMRC exact penny match'));
  assert.equal(final.index, start.index);
  assert.equal(final.stray, '');
  assert.ok(!isIgnoringUtterance(final));
  assert.equal(run(final, say('HMRC exact penny match')).live?.id, calibration.id);
});

test('manual Next builds elements and Back returns the fully built previous slide', () => {
  let state = go('q2-calibration');
  assert.equal(run(state, { type: 'next' }).reveal, 3);
  while (state.reveal < elementCount(calibration)) state = run(state, { type: 'next' });
  assert.equal(run(state, { type: 'next' }).live?.id, 'q3-reconciliation');
  assert.equal(run(go('q3-reconciliation'), { type: 'back' }).reveal, elementCount(calibration));
});

test('speech travels forward and a paused microphone cannot advance the deck', () => {
  const start = go('closeos-intro');
  assert.equal(run(start, say('partner sign-off')).index, start.index);
  assert.equal(run(start, { type: 'autoCue', on: false }, say('HMRC exact penny match')).index, start.index);
  const heard = run(start, interim('HMRC exact penny match'));
  assert.equal(heard.live?.id, calibration.id);
  assert.equal(run(heard, say('HMRC exact penny match')).reveal, heard.reveal);
  assert.equal(run(start, say('HMRC exact penny match and match the ledger')).reveal, 3);
  assert.equal(run(start, say(`HMRC exact penny match ${'then came more talk '.repeat(9)}`)).live?.id, calibration.id);
});

test('demo mode pauses speech cues, keeps manual navigation and ignores the trailing final', () => {
  const start = go('closeos-intro');
  const demo = run(start, { type: 'demoMode', on: true }, interim('HMRC exact penny match'));
  assert.equal(demo.index, start.index);
  assert.equal(demo.autoCue, true);
  assert.equal(demo.demoMode, true);
  assert.ok(isIgnoringUtterance(demo));
  assert.equal(run(demo, { type: 'next' }).live?.id, calibration.id);
  const stopped = run(demo, { type: 'demoMode', on: false }, say('HMRC exact penny match'));
  assert.equal(stopped.index, start.index);
  assert.equal(run(stopped, say('HMRC exact penny match')).live?.id, calibration.id);
  assert.equal(run(demo, { type: 'backup', on: true }).demoMode, false);
});

test('a live-demo slide keeps speech cues active without a mode toggle', () => {
  const demo = { ...spine[1], id: 'live-demo' };
  const context = { ...ctx, spine: [spine[0], demo, ...spine.slice(2)] };
  const start = runWith(context, emptyState(), { type: 'goto', index: 1 });
  assert.equal(runWith(context, start, say('HMRC exact penny match')).live?.id, calibration.id);
  assert.equal(runWith(context, start, { type: 'next' }).live?.id, calibration.id);
});

test('the built-in CloseOS walkthrough dispatches entry commands and the two PQC beats in order', () => {
  const commands = (state: ShowState) => state.demoDispatches?.flatMap((batch) => batch.commands.map(({ command }) => command)) ?? [];
  const action = (action: string, fields = {}) => ({ type: 'CLOSEOS_DEMO_ACTION', action, ...fields });
  for (const [id, expected] of [
    ['q2-calibration', [action('navigate', { tab: 'close' }), action('show_calibration', { open: true })]],
    ['q3-reconciliation', [action('show_calibration', { open: false }), action('select_vat_box', { box: 5 })]],
    ['this-week-chase', [action('navigate', { tab: 'close' }), action('ingest_this_week')]],
    ['trust-shield', [action('navigate', { tab: 'shield' })]],
    ['pocket-fd', [action('navigate', { tab: 'advise' })]],
    ['practice-triage', [action('navigate', { tab: 'practice' })]],
  ] as const) {
    assert.deepEqual(commands(go(id)), expected, id);
  }

  const pqc = SpineSchema.parse({
    id: 'pqc-seal', title: 'Audit trail', layout: 'statement', cues: ['audit trail'],
    bullets: ['Hash chain', 'Partner signs', 'One penny'],
    elementCues: [['hash chain'], ['partner signs'], ['one penny']],
  });
  const context = { ...ctx, spine: [pqc] };
  const entry = runWith(context, emptyState(), say('audit trail'));
  const audit = action('navigate', { tab: 'audit' });
  const verify = action('verify_pqc');
  const tamper = action('tamper_test');
  assert.deepEqual(commands(entry), [audit]);
  const beatOne = runWith(context, entry, { type: 'next' });
  assert.deepEqual(commands(beatOne), [audit]);
  const beatTwo = runWith(context, beatOne, { type: 'next' });
  assert.deepEqual(commands(beatTwo), [audit, verify]);
  assert.deepEqual(commands(runWith(context, beatTwo, { type: 'next' })), [audit, verify, tamper]);
  assert.deepEqual(commands(runWith(context, entry, say('one penny'))), [audit, verify, tamper]);
  assert.deepEqual(commands(runWith(context, emptyState(), say('audit trail, hash chain, partner signs, one penny'))), [audit, verify, tamper]);
  assert.deepEqual(commands(runWith(context, beatOne, { type: 'demoMode', on: true }, say('one penny'))), [audit]);
});

test('spine metadata can assign actions to a spoken beat and operator ACKs match their request', () => {
  const custom = SpineSchema.parse({
    ...spine[1], demoActions: [{ beat: 1, action: 'navigate', tab: 'shield' }],
    bullets: ['Check evidence'], steps: [{ bullet: 0 }], elementCues: [['check evidence']],
  });
  const invalid = { ...custom, demoActions: [{ beat: 1, action: 'select_vat_box', box: 10 }] };
  assert.equal(SpineSchema.safeParse(invalid).success, false);
  const context = { ...ctx, spine: [custom] };
  const entry = runWith(context, emptyState(), { type: 'next' });
  assert.equal(entry.demoDispatches, undefined);
  const built = runWith(context, entry, say('check evidence'));
  assert.deepEqual(built.demoDispatches?.[0].commands[0].command, { type: 'CLOSEOS_DEMO_ACTION', action: 'navigate', tab: 'shield' });

  const command = { type: 'CLOSEOS_DEMO_ACTION', action: 'reset_demo' };
  const manual = run(built, { type: 'demoActions', commands: [command] });
  assert.ok(manual.demoPreview);
  assert.equal(manual.demoMode, undefined);
  assert.equal(manual.autoCue, true);
  const { requestId } = manual.demoDispatches!.at(-1)!.commands[0];
  const ack = { type: 'CLOSEOS_DEMO_ACK', action: 'reset_demo', requestId, ok: true };
  assert.equal(run(manual, { ...ack, requestId: 'unknown' }), manual);
  assert.equal(run(manual, { ...ack, action: 'verify_pqc' }), manual);
  const acknowledged = run(manual, ack);
  assert.deepEqual(acknowledged.demoDispatches!.at(-1)!.commands[0].ack, ack);
  assert.equal(run(acknowledged, ack), acknowledged);
  assert.equal(run(acknowledged, { type: 'clear' }).demoDispatches, undefined);
});

test('rehearsal records cue latency and ignores receipt timestamps outside the valid window', () => {
  const start = run(go('closeos-intro'), { type: 'rehearsal', action: 'start' });
  const receivedAt = Date.now() - 50;
  const timed = run(start, { ...interim(calibration.cues[0]), receivedAt });
  assert.deepEqual(timed.rehearsal!.entries.map(({ id, via }) => [id, via]), [['closeos-intro', 'goto'], [calibration.id, 'cue']]);
  assert.equal(runReport(timed.rehearsal!, Date.now(), spine).medianCueDispatchMs, timed.lastCue!.at - receivedAt);
  for (const invalid of [Date.now() - 60_000, Date.now() + 60_000]) {
    const state = run(start, { ...interim(calibration.cues[0]), receivedAt: invalid });
    assert.equal(runReport(state.rehearsal!, Date.now(), spine).medianCueDispatchMs, null);
  }
  assert.equal(run(timed, { type: 'rehearsal', action: 'stop' }).rehearsal, null);
});

test('optional slides can be skipped by both manual and voice advance', () => {
  const alternate = spine.map((s) => s.id === 'closeos-intro' ? { ...s, optional: true } : s);
  const move = (state: ShowState, ...msgs: unknown[]) => runWith({ datasets, spine: alternate }, state, ...msgs);
  const start = move(go('hook-pain'), { type: 'skip', id: 'closeos-intro', on: true });
  const next = move(start, { type: 'next' });
  assert.equal(next.live?.id, calibration.id);
  assert.equal(move(next, { type: 'back' }).live?.id, 'hook-pain');
  assert.equal(move(start, say('Meet CloseOS')).live?.id, 'hook-pain');
  assert.equal(move(start, say('HMRC exact penny match')).live?.id, calibration.id);
});

test('cue scoring', () => {
  assert.deepEqual(words('Larkhall VAT, 2026!'), ['larkhall', 'vat', '2026']);
  assert.equal(cueScore('the accountant', words('so the accountant signed')), 1);
  assert.equal(cueScore('built live', words('we built this')), 0.5);
  // Deepgram writes US spellings even in en-GB mode.
  assert.equal(cueScore('highways and fibre', words('highways and fiber each took')), 1);
  assert.equal(cueScore('twenty five tonnes', words('weighs twenty five tons')), 1);
  assert.equal(findCue('nothing relevant here', [{ cue: 'sealed ledger', target: 1 }]), null);
  assert.equal(findCue('so they sealed ledger and then', [{ cue: 'sealed ledger', target: 1 }])!.end, 3);
  assert.equal(findCue('they ledger sealed', [{ cue: 'sealed ledger', target: 1 }]), null);
  assert.equal(findCue('hello', [{ cue: 'hello hello', target: 1 }]), null);
  assert.equal(findCue('sealed ledger last year new words', [{ cue: 'sealed ledger', target: 1 }], 0.75, 4), null);
  assert.equal(findCue('they sealed ledger', [{ cue: 'sealed ledger', target: 1 }], 0.75, 2)?.end, 2);
});

// ---------- The deck can't skip ahead ----------

/** Slide order as the deck walks it: everything, or with every optional slide switched off. */
const orders: [string, SpineSlide[]][] = [['full script', spine]];

test('no cue is shared by a slide and either of the next two slides', () => {
  for (const [name, order] of orders)
    order.forEach((a, i) => {
      for (const b of order.slice(i + 1, i + 3))
        for (const ca of [...a.cues, ...a.elementCues.flatMap((c) => c ?? [])])
          for (const cb of b.cues)
            assert.ok(cueScore(cb, words(ca)) < 0.75 && cueScore(ca, words(cb)) < 0.75, `${name}: "${a.id}" cue "${ca}" overlaps "${b.id}" cue "${cb}"`);
    });
});

/** Every run of 30 words in a slide's script, i.e. everything the matcher could ever see while that slide is live. */
const windows = (text: string) => {
  const w = words(text);
  return Array.from({ length: Math.max(1, w.length - 29) }, (_, i) => w.slice(i, i + 30));
};

test("reading a slide's script never triggers the next two slides", () => {
  for (const [name, order] of orders)
    order.forEach((a, i) => {
      for (const b of order.slice(i + 1, i + 3))
        for (const win of [...windows(a.say ?? ''), ...windows(spellOut(a.say ?? ''))])
          for (const cue of b.cues) assert.ok(cueScore(cue, win) < 0.75, `${name}: reading "${a.id}" fires "${b.id}" via "${cue}"`);
    });
});

const ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
const TENS = '- - twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');
function spoken(n: number): string {
  if (n < 20) return ONES[n];
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? ` ${ONES[n % 10]}` : '');
  if (n < 1000) return `${ONES[Math.floor(n / 100)]} hundred${n % 100 ? ` and ${spoken(n % 100)}` : ''}`;
  return `${spoken(Math.floor(n / 1000))} thousand${n % 1000 ? `${n % 1000 < 100 ? ' and' : ''} ${spoken(n % 1000)}` : ''}`;
}
/** Deepgram writes numbers as words: "1993" → "nineteen ninety three", "249,000" → "two hundred and forty nine thousand". */
const spellOut = (text: string) =>
  text.replace(/\d[\d,]*(\.\d+)?/g, (m) => {
    const [whole, dec] = m.replace(/,/g, '').split('.');
    const tail = m.endsWith(',') ? ',' : '';
    if (/^19\d\d$/.test(whole)) return `nineteen ${spoken(Number(whole.slice(2)))}${tail}`;
    return spoken(Number(whole)) + (dec ? ` point ${[...dec].map((d) => ONES[Number(d)]).join(' ')}` : '') + tail;
  });

const sentences = (text: string) => text.match(/[^.?!]+[.?!]*/g)!.map((t) => t.trim()).filter(Boolean);

/** Read the script out loud, one sentence per speech-to-text result, and check every slide builds in order. */
function readAloud(order: SpineSlide[], from: number, to: number, mode: 'final' | 'interim', start: ShowState, read = (t: string) => t) {
  let s = start;
  for (const slide of order.slice(from, to + 1)) {
    for (const sentence of sentences(slide.say!).map(read)) {
      if (mode === 'interim') {
        const w = sentence.split(' ');
        for (let n = 1; n <= w.length; n++) s = run(s, interim(w.slice(0, n).join(' ')));
      }
      s = run(s, say(sentence));
    }
    assert.equal(spine[s.index]?.id, slide.id, `after reading "${slide.id}" the deck is on "${spine[s.index]?.id}"`);
    assert.equal(s.reveal, elementCount(slide), `"${slide.id}" built ${s.reveal} of ${elementCount(slide)} elements: waiting for "${slide.elementCues[s.reveal - 1]?.join(' / ')}"`);
  }
}

for (const [name, order] of orders)
  for (const mode of ['final', 'interim'] as const)
    for (const [how, read] of [['as digits', (t: string) => t], ['as words', spellOut]] as const)
    test(`reading the four-presenter script builds every slide in order (${name}, ${mode} results, numbers ${how})`, () => {
      readAloud(order, 0, order.length - 1, mode, emptyState(), read);
    });

test('after editing the script, the current slide relocates by ID', () => {
  const state = go(calibration.id);
  assert.equal(relocate(state, [spine[0], ...spine]).index, state.index + 1);
  assert.equal(relocate(state, spine.filter(({ id }) => id !== calibration.id)).index, -1);
});

test('static backup advances whole pages and ignores speech', () => {
  const start = run(go('closeos-intro'), { type: 'backup', on: true }, { type: 'next' });
  assert.equal(start.live?.id, calibration.id);
  assert.equal(start.reveal, elementCount(calibration));
  assert.equal(run(start, say('VAT evidence lineage')).index, start.index);
  assert.equal(run(start, { type: 'back' }).live?.id, 'closeos-intro');
  assert.equal(run(start, { type: 'backup', on: false }).backup, false);
});

test('manual quick slides and full Q&A recalls are built immediately', () => {
  const alternate = spine.map((s) => s.id === calibration.id ? { ...s, quick: true } : s);
  const quick = runWith({ datasets, spine: alternate }, go('closeos-intro'), { type: 'next' });
  assert.equal(quick.reveal, elementCount(calibration));
  const full = run(emptyState(), { type: 'goto', index: idx(calibration.id), full: true });
  assert.equal(full.reveal, elementCount(calibration));
  assert.equal(full.instant, true);
  assert.equal(run(full, say('VAT evidence lineage')).index, full.index);
  assert.equal(run(full, { type: 'next' }).instant, false);
});
