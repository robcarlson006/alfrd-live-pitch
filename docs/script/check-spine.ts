/**
 * Validates docs/script/spine.yaml and docs/qa-bank/answers.yaml with the server's own loaders (the same checks the
 * live server runs): schema, cue lists, dataset references, the no-hand-typed-numbers rule and on-screen lengths.
 *
 *   cd app && npx tsx ../docs/script/check-spine.ts            # against docs/script/contract (the data contract)
 *   cd app && npx tsx ../docs/script/check-spine.ts data/clean  # against the real datasets, once they land
 *
 * It also checks the 11 locked slide ids, a speaker on every slide, and that each cue phrase is said in `say`.
 */
import path from 'node:path';
import { words } from '../../app/shared/words.ts';
import { loadBank } from '../../app/server/bank.ts';
import { loadDatasets, loadSpine } from '../../app/server/state.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
const dir = path.resolve(ROOT, process.argv[2] ?? 'docs/script/contract');
const LOCKED = ['hook-pain', 'closeos-intro', 'q2-calibration', 'q3-reconciliation', 'this-week-chase', 'trust-shield', 'pqc-seal', 'pocket-fd', 'practice-triage', 'assure-ecosystem', 'close-mic-drop'];
const SPEAKERS = new Set(['Panshul', 'Gabriel', 'Clinton', 'Rob']);

const datasets = loadDatasets(dir);
console.log(`datasets (${dir}): ${[...datasets.keys()].join(', ')}`);
const spine = loadSpine(datasets);
const problems: string[] = [];
if (spine.map((s) => s.id).join() !== LOCKED.join()) problems.push(`slide ids differ from the locked order: ${spine.map((s) => s.id).join(', ')}`);

const said = (phrase: string, text: string) => {
  const t = words(text).join(' ');
  return t.includes(words(phrase).join(' '));
};
let wordsTotal = 0;
for (const s of spine) {
  if (!s.speaker || !SPEAKERS.has(s.speaker)) problems.push(`${s.id}: speaker "${s.speaker}" is not one of the four presenters`);
  const say = (s.say ?? '').replace(/\*/g, '');
  const n = words(say).length;
  wordsTotal += n;
  const slideHeard = s.cues.filter((c) => said(c, say));
  if (!slideHeard.length) problems.push(`${s.id}: none of its slide cues is said in "say"`);
  s.elementCues.forEach((cs, i) => {
    if (cs && !cs.some((c) => said(c, say))) problems.push(`${s.id}: element ${i + 1} has no cue that is said in "say" (${cs.join(' / ')})`);
  });
  console.log(`  ${s.id.padEnd(18)} ${String(s.speaker).padEnd(8)} ${String(n).padStart(3)} words  fires on "${slideHeard[0] ?? '—'}"`);
}
// ~150 spoken words per minute on stage.
console.log(`spoken words: ${wordsTotal} (about ${Math.round((wordsTotal / 150) * 60)} s at 150 wpm)`);

const bank = loadBank(datasets);
console.log(`Q&A bank: ${bank.length} prepared answers`);
const ids = new Set<string>();
for (const b of bank) {
  if (ids.has(b.id)) problems.push(`Q&A "${b.id}" is duplicated`);
  ids.add(b.id);
}

if (problems.length) {
  console.error(`\n${problems.length} problem(s):\n- ${problems.join('\n- ')}`);
  process.exit(1);
}
console.log('OK');
