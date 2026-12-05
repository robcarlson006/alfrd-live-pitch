import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import type Anthropic from '@anthropic-ai/sdk';
import { Ai, dropRepeatedUnits, toSlide, type Reply } from './ai.ts';
import { Budget } from './budget.ts';
import { Evidence, type VaultIndex } from './evidence.ts';
import { datasets, q2, spine } from './closeos-fixture.test.ts';

const fact = {
  id: 'F0001', topic: 'vat-calibration', tags: ['Larkhall', 'VAT'],
  claim: 'The Q2 calibration matched the HMRC return exactly.',
  quote: 'The Q2 calibration matched the HMRC return exactly.',
  period: 'Q2', confidence: 'verified', hasValue: true,
  source: { publisher: 'Keane & Keith', title: 'HMRC return reference', url: 'https://www.gov.uk/vat-returns', published: '2026-12-05' },
};
const index: VaultIndex = {
  built: fact.source.published, facts: [fact], qa: [], visuals: [],
};
const vault = new Map(datasets).set('vault_facts', {
  ...q2, key: 'vault_facts', x: ['value'], series: { [fact.id]: [1532.17] },
  seriesSources: { [fact.id]: q2.source },
});
const evidence = new Evidence(index, vault);
const answer: Reply = {
  show: true, answered: true, layout: 'statement', title: 'VAT calibration',
  bullets: ['The Q2 return matched at {{vault_facts | F0001 | value}}'],
  chart: null, stat: null, icons: [], factIds: [fact.id],
};

test('offline evidence search finds the sourced fact and its chart', () => {
  const hit = evidence.search('What did the Larkhall VAT calibration return?');
  assert.equal(hit.facts[0]?.id, fact.id);
  assert.ok(hit.charts.some(({ key }) => key === q2.key));
  assert.ok(!hit.charts.some(({ key }) => key === 'unverified_fixture'));
});

test('a vault figure is resolved and cited, and an unknown fact or typed amount is refused', () => {
  const slide = toSlide(answer, vault, 'gen-1', evidence);
  assert.ok(typeof slide !== 'string');
  assert.ok(slide.sources.some((source) => source.includes(fact.source.publisher)));
  assert.match(toSlide({ ...answer, factIds: ['F9999'] }, vault, 'gen-1', evidence) as string, /not in EVIDENCE/);
  assert.equal(typeof toSlide({ ...answer, bullets: ['Net VAT was £1,532.17'] }, vault, 'gen-1', evidence), 'string');
});

test('a judge question gets retrieved evidence in one call and comes back with citations', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'closeos-evidence-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  let calls = 0;
  const ai = new Ai(new Budget(path.join(dir, 'spend.json'), 4), async (body) => {
    calls++;
    assert.match(JSON.stringify(body.messages), /EVIDENCE/);
    assert.match(JSON.stringify(body.messages), /F0001/);
    return { stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify(answer) }], usage: { input_tokens: 1000, output_tokens: 200 } } as unknown as Anthropic.Message;
  }, () => true);
  const result = await ai.build({ kind: 'answer', heard: 'What did the VAT calibration return?', onScreen: 'nothing' }, vault, spine, new AbortController().signal, evidence);
  assert.equal(calls, 1);
  assert.ok('slide' in result && result.answered && result.slide.sources.length > 0, JSON.stringify(result));
  assert.ok('links' in result && result.links?.some(({ url }) => url === fact.source.url));
});

test('a unit written after a token is removed while surrounding text remains', () => {
  const token = '{{q2_calibration | Amount | Net VAT}}';
  assert.equal(dropRepeatedUnits(`${token} GBP is due`, vault), `${token} is due`);
  assert.equal(dropRepeatedUnits(`${token} is due`, vault), `${token} is due`);
});
