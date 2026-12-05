/**
 * Validates docs/script/spine.yaml and docs/qa-bank/answers.yaml with the server's own loaders (the same checks the
 * live server runs): schema, cue lists, dataset references, the no-hand-typed-numbers rule and on-screen lengths.
 *
 *   cd app && npx tsx ../docs/script/check-spine.ts            # against docs/script/contract (the data contract)
 *   cd app && npx tsx ../docs/script/check-spine.ts data/clean  # against the real datasets
 *
 * On top of the server's checks it enforces:
 *   - the 11 locked slide ids, a speaker on every slide, and that each cue phrase is said in `say`;
 *   - no slide cue is said during either of the two slides before it (the deck cannot skip ahead);
 *   - `demoActions` (slide- or bullet-level) are valid CloseOsDemoCommand payloads for the embedded CloseOS app;
 *   - the 3-minute clock: each speaker window ends on time and the whole pitch fits in 2:55 (TIMING.md).
 */
import path from 'node:path';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import { words } from '../../app/shared/words.ts';
import { loadBank } from '../../app/server/bank.ts';
import { loadDatasets, loadSpine, SPINE_FILE } from '../../app/server/state.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
const { parse: parseYaml } = createRequire(path.join(ROOT, 'app/package.json'))('yaml') as typeof import('yaml');
const dir = path.resolve(ROOT, process.argv[2] ?? 'docs/script/contract');
const LOCKED = ['hook-pain', 'closeos-intro', 'q2-calibration', 'q3-reconciliation', 'this-week-chase', 'trust-shield', 'pqc-seal', 'pocket-fd', 'practice-triage', 'assure-ecosystem', 'close-mic-drop'];
const SPEAKERS = new Set(['Panshul', 'Gabriel', 'Clinton', 'Rob']);

// ---- The 3:00 clock (keep in step with TIMING.md) ----
const WPM = 150; // brisk, clear stage pace
const HANDOFF_S = 1; // "Gabriel?" and the next speaker stepping in
const TARGET_MIN_S = 165; // 2:45
const TARGET_MAX_S = 175; // 2:55: a 5 s buffer under the strict 3:00
/** Seconds the speaker lets the live app land on screen (other commands happen while they keep talking). */
const HOLD_S: Record<string, number> = { ingest_this_week: 3, verify_pqc: 1, tamper_test: 2 };
/** Speaker windows: the estimated clock must have reached the end of each window's slides by `end`. */
const WINDOWS: { label: string; slides: string[]; start: number; end: number }[] = [
  { label: 'Panshul: pain, meet CloseOS', slides: ['hook-pain', 'closeos-intro'], start: 0, end: 30 },
  { label: 'Gabriel: 26A2 to the penny, Q3', slides: ['q2-calibration', 'q3-reconciliation'], start: 30, end: 65 },
  { label: 'Rob: live app, Ingest This Week', slides: ['this-week-chase'], start: 65, end: 100 },
  { label: 'Clinton: live app, Trust Shield + PQC', slides: ['trust-shield', 'pqc-seal'], start: 100, end: 135 },
  { label: 'Panshul + Gabriel: Pocket FD, practice', slides: ['pocket-fd', 'practice-triage'], start: 135, end: 160 },
  { label: 'Rob: ASSURE ecosystem, the close', slides: ['assure-ecosystem', 'close-mic-drop'], start: 160, end: 175 },
];

// ---- CloseOsDemoCommand payloads (app/shared/schema.ts DemoAction) plus `beat` ----
// Checked here from the raw YAML too, so the spine is validated even on a build whose schema predates demoActions.
const TABS = new Set(['close', 'shield', 'audit', 'advise', 'practice']);
const BARE = new Set(['ingest_this_week', 'verify_pqc', 'tamper_test', 'reset_demo']);
type Beat = { action: string; beat: number; label: string };
function checkAction(a: any): { ok?: Beat; problem?: string } {
  if (!a || typeof a !== 'object' || Array.isArray(a)) return { problem: `not a command: ${JSON.stringify(a)}` };
  const { action, beat = 0, ...rest } = a;
  const keys = Object.keys(rest).join();
  if (!Number.isInteger(beat) || beat < 0 || beat > 4) return { problem: `beat must be 0–4: ${JSON.stringify(a)}` };
  const ok = (arg = '') => ({ ok: { action, beat, label: `${action}${arg}${beat ? ` @${beat}` : ''}` } });
  if (action === 'navigate') return keys === 'tab' && TABS.has(rest.tab) ? ok(` ${rest.tab}`) : { problem: `navigate needs tab: ${[...TABS].join(' | ')}` };
  if (action === 'show_calibration') return keys === 'open' && typeof rest.open === 'boolean' ? ok(` ${rest.open}`) : { problem: 'show_calibration needs open: true | false' };
  if (action === 'select_vat_box') return keys === 'box' && Number.isInteger(rest.box) && rest.box >= 1 && rest.box <= 9 ? ok(` ${rest.box}`) : { problem: 'select_vat_box needs box: 1–9' };
  if (BARE.has(action)) return keys === '' ? ok() : { problem: `${action} takes no arguments` };
  return { problem: `unknown action ${JSON.stringify(a)}` };
}

const datasets = loadDatasets(dir);
console.log(`datasets (${dir}): ${[...datasets.keys()].join(', ')}`);
const spine = loadSpine(datasets);
const raw: any[] = parseYaml(fs.readFileSync(SPINE_FILE, 'utf8'));
const problems: string[] = [];
const warnings: string[] = [];
if (spine.map((s) => s.id).join() !== LOCKED.join()) problems.push(`slide ids differ from the locked order: ${spine.map((s) => s.id).join(', ')}`);

const said = (phrase: string, text: string) => ` ${words(text).join(' ')} `.includes(` ${words(phrase).join(' ')} `);
const plainSay = (s: { say?: string }) => (s.say ?? '').replace(/\*/g, '');

// Per-slide seconds, and the demo commands each one sends.
const secs = new Map<string, number>();
const actionsOf = new Map<string, string[]>();
let wordsTotal = 0;
spine.forEach((s, i) => {
  if (!s.speaker || !SPEAKERS.has(s.speaker)) problems.push(`${s.id}: speaker "${s.speaker}" is not one of the four presenters`);
  const say = plainSay(s);
  const n = words(say).length;
  wordsTotal += n;
  const slideHeard = s.cues.filter((c) => said(c, say));
  if (!slideHeard.length) problems.push(`${s.id}: none of its slide cues is said in "say"`);
  s.elementCues.forEach((cs, k) => {
    if (cs && !cs.some((c) => said(c, say))) problems.push(`${s.id}: element ${k + 1} has no cue that is said in "say" (${cs.join(' / ')})`);
  });
  // The teleprompter's **bold** shows the speaker which words to land: one cue per slide and per point must be bold.
  const bold = [...(s.say ?? '').matchAll(/\*\*(.+?)\*\*/g)].map((m) => m[1]);
  const isBold = (cs: string[]) => cs.some((c) => bold.some((b) => said(c, b)));
  if (slideHeard.length && !isBold(s.cues)) problems.push(`${s.id}: no slide cue is **bold** in "say"`);
  s.elementCues.forEach((cs, k) => {
    if (cs && !isBold(cs)) problems.push(`${s.id}: element ${k + 1} has no **bold** cue in "say" (${cs.join(' / ')})`);
  });
  for (const prev of spine.slice(Math.max(0, i - 2), i))
    for (const c of s.cues) if (said(c, plainSay(prev))) problems.push(`${s.id}: slide cue "${c}" is already said in ${prev.id}, so the deck could skip ahead`);

  // demoActions: beat 0 fires with the slide; beat N with bullet N, which must exist and have its own cue.
  const r = raw[i] ?? {};
  if (r.demoActions != null && !Array.isArray(r.demoActions)) problems.push(`${s.id}: demoActions must be a list`);
  const beats: Beat[] = [];
  for (const a of Array.isArray(r.demoActions) ? r.demoActions : []) {
    const { ok, problem } = checkAction(a);
    if (problem) problems.push(`${s.id}: demoActions: ${problem}`);
    else beats.push(ok!);
  }
  const bullets: any[] = (r.bullets ?? []).filter((b: any) => !(b && typeof b === 'object' && 'zoom' in b));
  for (const b of beats) {
    if (b.beat === 0) continue;
    const bullet = bullets[b.beat - 1];
    if (!bullet) problems.push(`${s.id}: ${b.label} has no bullet ${b.beat} to fire on`);
    else if (typeof bullet !== 'object' || bullet.cue == null) problems.push(`${s.id}: ${b.label} fires on bullet ${b.beat}, which has no cue of its own`);
  }
  actionsOf.set(s.id, beats.map((b) => b.label));
  const hold = beats.reduce((x, b) => x + (HOLD_S[b.action] ?? 0), 0);
  const handoff = i > 0 && spine[i - 1].speaker !== s.speaker ? HANDOFF_S : 0;
  secs.set(s.id, (n / WPM) * 60 + hold + handoff);
});

const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.round(t % 60)).padStart(2, '0')}`;
let t = 0;
console.log(`\n  ${'slide'.padEnd(18)} ${'speaker'.padEnd(8)} words   secs   ends  live app`);
for (const w of WINDOWS) {
  console.log(`  -- ${clock(w.start)}–${clock(w.end)}  ${w.label}`);
  for (const id of w.slides) {
    const s = spine.find((x) => x.id === id);
    if (!s) {
      problems.push(`timing window "${w.label}" names a missing slide ${id}`);
      continue;
    }
    t += secs.get(id)!;
    const n = words(plainSay(s)).length;
    const acts = actionsOf.get(id)!;
    console.log(`  ${id.padEnd(18)} ${String(s.speaker).padEnd(8)} ${String(n).padStart(5)} ${secs.get(id)!.toFixed(1).padStart(6)} ${clock(t).padStart(6)}  ${acts.join(', ') || '—'}`);
  }
  if (t > w.end + 0.5) problems.push(`"${w.label}" runs to about ${clock(t)}, past its ${clock(w.end)} window end`);
}
const planned = new Set(WINDOWS.flatMap((w) => w.slides));
for (const s of spine) if (!planned.has(s.id)) problems.push(`${s.id} is in no timing window`);
const optional = spine.filter((s) => s.optional).reduce((x, s) => x + secs.get(s.id)!, 0);
console.log(`\nspoken words: ${wordsTotal}. Estimated run: ${clock(t)} (${t.toFixed(1)} s) at ${WPM} wpm with app holds and handoffs; ${clock(t - optional)} with optional slides off.`);
if (t > TARGET_MAX_S) problems.push(`the pitch runs about ${clock(t)}, over the ${clock(TARGET_MAX_S)} ceiling (3:00 hard stop)`);
if (t < TARGET_MIN_S) warnings.push(`the pitch runs about ${clock(t)}, under the ${clock(TARGET_MIN_S)} target: there is room to slow down`);

const bank = loadBank(datasets);
console.log(`Q&A bank: ${bank.length} prepared answers`);
const ids = new Set<string>();
for (const b of bank) {
  if (ids.has(b.id)) problems.push(`Q&A "${b.id}" is duplicated`);
  ids.add(b.id);
}

for (const w of warnings) console.warn(`warning: ${w}`);
if (problems.length) {
  console.error(`\n${problems.length} problem(s):\n- ${problems.join('\n- ')}`);
  process.exit(1);
}
console.log('OK');
