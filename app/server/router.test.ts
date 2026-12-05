import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cueMarks } from '../shared/cueMarks.ts';
import { findSlide } from '../shared/router.ts';
import { spine } from './closeos-fixture.test.ts';

const hit = (q: string) => findSlide(q, spine);
const id = (q: string) => {
  const match = hit(q);
  return match ? spine[match.index].id : null;
};

test('explicit judge requests find the right slides without AI', () => {
  for (const [question, expected] of [
    ['Show me the penny match', 'q2-calibration'],
    ['Bring up the VAT breakdown', 'q3-reconciliation'],
    ['Can we see profit to cash again?', 'pocket-fd'],
  ]) {
    assert.equal(id(question), expected, question);
    assert.equal(hit(question)?.explicit, true, question);
  }
});

test('slide numbers accept digits and words', () => {
  assert.deepEqual(hit('go back to slide 10'), { index: 9, score: 99, explicit: true, alternatives: [] });
  assert.equal(hit('slide eleven please')?.index, 10);
  assert.equal(hit('show slide number five')?.index, 4);
  assert.equal(hit('show slide 12'), null);
});

test('topical questions only suggest a slide, and unrelated questions find nothing', () => {
  const question = 'How does your post-quantum audit seal work?';
  assert.equal(id(question), 'pqc-seal');
  assert.equal(hit(question)?.explicit, false);
  assert.equal(id('How do polar bears survive the winter?'), null);
});

test('the teleprompter marks spoken trigger alternatives and their following points', () => {
  const text = 'Receipts are missing. Chase the client. Screen the receipts.';
  assert.deepEqual(cueMarks(text, ['chase the client', 'receipts are missing'], [['screen the receipts']])
    .map(({ start, end, step }) => [step, text.slice(start, end)]), [[-1, 'Receipts are missing'], [-1, 'Chase the client'], [0, 'Screen the receipts']]);
});
