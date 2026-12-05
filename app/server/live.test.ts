import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import Anthropic from '@anthropic-ai/sdk';
import { elementCount, type ShowState, type Slide } from '../shared/schema.ts';
import { Ai, toSlide, usable, type Reply } from './ai.ts';
import { findAnswer, loadBank } from './bank.ts';
import { pageText, researchUrl, toWebSlide } from './research.ts';
import { Budget } from './budget.ts';
import { addDraft, apply, emptyState, isCovered, offScript, relocate } from './state.ts';

import { datasets, spine } from './closeos-fixture.test.ts';

const preparedBank = () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'closeos-bank-'));
  const file = path.join(dir, 'answers.yaml');
  try {
    fs.writeFileSync(file, JSON.stringify([{
      id: 'calibration',
      question: 'How did you calibrate your VAT engine?',
      ask: ['VAT calibration', 'penny exact validation'],
      slide: { title: 'VAT calibration', layout: 'statement', bullets: ['Net VAT: {{q2_calibration | Amount | Net VAT}}'] },
    }]));
    return loadBank(datasets, file);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
};
const ctx = { datasets, spine };
const idx = (id: string) => spine.findIndex((s) => s.id === id);
const run = (s: ShowState, ...msgs: unknown[]) =>
  msgs.reduce<ShowState>((acc, m) => {
    const r = apply(acc, m, ctx);
    assert.ok(typeof r !== 'string', r as string);
    return r;
  }, s);
const say = (text: string, final = true) => ({ type: 'transcript', text, final });
const reply = (o: Partial<Reply> = {}): Reply => ({ show: true, answered: true, layout: 'split', title: 'VAT calibration', bullets: ['Net VAT was {{q2_calibration | Amount | Net VAT}}'], chart: { type: 'line', datasetKey: 'q2_calibration', series: ['Amount'], highlight: 'Net VAT', from: null, to: null }, stat: null, icons: [], ...o });
const tmp = () => path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'budget-')), 'spend.json');
const message = (r: unknown) => ({ stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify(r) }], usage: { input_tokens: 1000, output_tokens: 300 } }) as unknown as Anthropic.Message;
const job = { kind: 'answer', heard: 'How much is the net VAT?', onScreen: 'nothing' } as const;
const go = (ai: Ai, j: any = job) => ai.build(j, datasets, spine, new AbortController().signal);

test('Claude cannot put its own numbers on a slide, in digits or words', () => {
  assert.equal(typeof toSlide(reply(), datasets, 'gen-1'), 'object');
  for (const bullets of [['The VAT result is penny exact'], ['Q2 calibration was completed']])
    assert.equal(typeof toSlide(reply({ bullets }), datasets, 'gen-1'), 'object', bullets[0]);
  assert.equal(typeof toSlide(reply({ bullets: ['VAT rose 55'] }), datasets, 'gen-1'), 'string');
  for (const bullets of [['Up 55% this year'], ['VAT doubled'], ['About ninety percent'], ['A million pounds'], ['{{q2_calibration | Amount | Net VAT}} is up threefold'], ['{{q2_calibration | Amount | Unknown}}']])
    assert.equal(typeof toSlide(reply({ bullets }), datasets, 'gen-1'), 'string', bullets[0]);
  assert.match(toSlide(reply({ chart: { ...reply().chart!, datasetKey: 'made_up' } }), datasets, 'gen-1') as string, /Unknown dataset/);
  assert.match(toSlide(reply({ bullets: ['{{unverified_fixture | Amount | Net VAT}}'] }), datasets, 'gen-1') as string, /may not be used/);
  assert.ok(!usable(datasets).some((d) => d.key === 'unverified_fixture'));
});

test('a rejected judge claim needs research; a riff can keep its valid bullet', async () => {
  const ai = new Ai(new Budget(tmp(), 4), async () => message(reply({ bullets: ['Up 55%', 'Receipts are reviewed'] })), () => true);
  const r = await go(ai);
  assert.ok('slide' in r && !r.answered);
  const riff = await go(ai, { ...job, kind: 'riff' });
  assert.deepEqual('slide' in riff && riff.slide.bullets, ['Receipts are reviewed']);
  assert.ok('error' in (await go(new Ai(new Budget(tmp(), 4), async () => message(reply({ title: 'Up 55%' })), () => true))), 'a bad title is never shown');
});

test('a garbled judge question asks the operator to clarify instead of guessing; a riff ignores clarify', async () => {
  const confused = reply({ answered: false, clarify: 'Only heard "what about the"; ask them to finish the question.' });
  const r = await go(new Ai(new Budget(tmp(), 4), async () => message(confused), () => true));
  assert.deepEqual(r, { clarify: 'Only heard "what about the"; ask them to finish the question.' });
  const riff = await go(new Ai(new Budget(tmp(), 4), async () => message(confused), () => true), { ...job, kind: 'riff' });
  assert.ok('slide' in riff, 'clarify only applies to judge questions');
});

test('a line chart drops series too small to see', () => {
  const q2 = datasets.get('q2_calibration')!;
  const mixed = new Map(datasets).set(q2.key, { ...q2, series: { ...q2.series, 'Tamper test': [0.01, null, null] } });
  const s = toSlide(reply({ chart: { ...reply().chart!, series: ['Tamper test', 'Amount'] } }), mixed, 'gen-1') as Slide;
  assert.deepEqual(s.chart!.series, ['Amount']);
});

test('an answer with no data says so; a presenter aside just gets its graphic', async () => {
  const r = reply({ layout: 'statement', bullets: ['We do not have that figure'], chart: null, icons: ['robot', 'hospital'] });
  const a = await go(new Ai(new Budget(tmp(), 4), async () => message(r), () => true));
  assert.ok('slide' in a && !a.answered);
  assert.deepEqual(a.slide.sources, ['Pitch evidence bank · no supporting source for this question']);
  const t = await go(new Ai(new Budget(tmp(), 4), async () => message(r), () => true), { ...job, kind: 'riff' });
  assert.ok('slide' in t);
  assert.deepEqual([t.slide.sources, t.slide.icons], [[], ['robot', 'hospital']]);
});

test('spending: capped before the call, kept across restarts, uncertain means spent', async () => {
  const file = tmp();
  let calls = 0;
  const ai = new Ai(new Budget(file, 4), async () => (calls++, message(reply())), () => true);
  assert.ok('slide' in (await go(ai)));
  assert.ok(Math.abs(new Budget(file, 4).spent - 0.005) < 1e-9, 'real cost is saved');
  const broke = new Ai(new Budget(file, 0.02), async () => (calls++, message(reply())), () => true);
  assert.match(((await go(broke)) as any).error, /cap reached/);
  assert.equal(calls, 1, 'no call is made once the cap could be passed');
  fs.writeFileSync(file, 'garbage');
  assert.equal(new Budget(file, 4).spent, 4);
  const lost = new Ai(new Budget(tmp(), 4), async () => { throw new Anthropic.APIConnectionError({ message: 'x' }); }, () => true);
  assert.match(((await go(lost)) as any).error, /Could not reach/);
  assert.ok(lost.budget.spent > 0, 'a dropped call counts as spent');
});

test('a bad slide gets one correction, then an error; a pointless reaction is skipped', async () => {
  const seq = [reply({ bullets: ['Up 55%'] }), reply()];
  let n = 0;
  assert.ok('slide' in (await go(new Ai(new Budget(tmp(), 4), async () => message(seq[n++]), () => true))));
  assert.equal(n, 2);
  n = 0;
  const r = await go(new Ai(new Budget(tmp(), 4), async () => (n++, message({ nope: 1 })), () => true));
  assert.ok('error' in r && n === 2);
  assert.deepEqual(await go(new Ai(new Budget(tmp(), 4), async () => message(reply({ show: false })), () => true), { ...job, kind: 'riff' }), { skip: true });
});

test('a question fires no cues, and its trailing words are ignored', () => {
  let s = run(emptyState(), { type: 'goto', index: idx('closeos-intro') }, { type: 'question', action: 'start' }, say('how do you reconcile sales'), say('what about', false));
  assert.equal(spine[s.index].id, 'closeos-intro');
  assert.equal(`${s.question} ${s.questionTail}`, 'how do you reconcile sales what about');
  s = run(s, { type: 'question', action: 'answer' }, say('what about the HMRC exact penny match'));
  assert.equal(spine[s.index].id, 'closeos-intro', "the question's trailing words fire nothing");
  s = run(s, say('HMRC exact penny match'));
  assert.equal(spine[s.index].id, 'q2-calibration', 'and listening carries on afterwards');
});

test('a live-built slide covers the script without losing its place', () => {
  const slide = { ...toSlide(reply(), datasets, 'gen-1') as Slide, answer: true as const };
  const d = { id: 'd1', kind: 'answer', heard: 'q', slide, from: 'claude', at: 0 } as const;
  let s = run(emptyState(), { type: 'goto', index: idx('q2-calibration') });
  const reveal = s.reveal;
  s = addDraft(s, d);
  assert.equal(s.live!.id, 'q2-calibration', 'waits for approval');
  const shown = run(s, { type: 'draft', action: 'show', id: 'd1' });
  assert.ok(isCovered(shown) && shown.drafts.length === 0);
  assert.equal(spine[relocate(shown, spine).index].id, 'q2-calibration');
  const back = run(shown, { type: 'resume' });
  assert.deepEqual([back.live!.id, back.reveal], ['q2-calibration', reveal]);
  assert.equal(run(shown, say('VAT evidence lineage')).live!.id, slide.id, 'the answer blocks pitch cues');
  assert.equal(run(back, say('VAT evidence lineage')).live!.id, 'q3-reconciliation');
  assert.equal(run(s, { type: 'draft', action: 'reject', id: 'd1' }).drafts.length, 0);
  assert.equal(addDraft({ ...s, autoShow: true, drafts: [] }, d).drafts[0]?.id, d.id, 'answers always wait for approval');
});

test('off script is noticed; reading any slide is not', () => {
  for (const slide of spine) {
    if (!slide.say) continue;
    const s = { ...emptyState(), index: spine.indexOf(slide), stray: slide.say };
    assert.equal(offScript(s, spine), false, slide.id);
  }
  const s = { ...emptyState(), index: idx('q3-reconciliation'), stray: 'let me tell you about something different my grandmother grows orchids in a greenhouse and the neighbours help pollinate flowers because the insects disappear during winter' };
  assert.equal(offScript(s, spine), true);
});

test('prepared answers are valid and matched by their question, and never by unrelated ones', () => {
  const bank = preparedBank();
  assert.equal(bank.length, 1);
  for (const e of bank) assert.equal(findAnswer(bank, e.question)?.id, e.id, e.question);
  for (const q of ['what is your favourite product', 'how do you spot duplicate invoices', 'can you check an export invoice', 'is the audit signed']) assert.equal(findAnswer(bank, q), null, q);
});

test('prepared matches do not answer only one part of a compound question', () => {
  const bank = preparedBank();
  assert.ok(findAnswer(bank, 'Could you talk about VAT calibration?'));
  for (const question of [
    'What about VAT calibration? What is your forecast for battery storage?',
    'What about VAT calibration and how do you block forged invoices?',
    'What about VAT calibration and how much cash is available?',
    'Which governance policies apply to a private company in Brazil?',
  ]) assert.equal(findAnswer(bank, question), null, question);
});

test('a sourced local reply with one evidence line cannot pass as a complete compound answer', async () => {
  const ai = new Ai(new Budget(tmp(), 4), async () => message(reply()), () => true);
  const result = await go(ai, { ...job, heard: 'What about VAT calibration? What is the forecast for battery storage?' });
  assert.ok('slide' in result && !result.answered);
  assert.match(result.slide.title, /need to check/);
});

const visualInput: Slide = {
  id: 'qa-example', layout: 'statement', title: 'Sales VAT', bullets: ['Sales generate output VAT.', 'Receipts substantiate input VAT.'],
  sources: ['Keane & Keith HMRC reference'],
};

test('a visual uses verified series or exact answer phrases', async () => {
  const signal = new AbortController().signal;
  const chart = { type: 'line', datasetKey: 'q2_calibration', series: ['Amount'] };
  const diagram = { kind: 'comparison', nodes: ['Sales VAT', 'Input VAT'] };
  const pick = (reply: unknown) => new Ai(new Budget(tmp(), 4), async () => message(reply), () => true).visual(visualInput, datasets, signal);
  assert.deepEqual(await pick({ chart, diagram: null }), { chart });
  assert.deepEqual(await pick({ chart: { ...chart, datasetKey: 'unverified_fixture' }, diagram }), { diagram });
  assert.equal(await pick({ chart: { ...chart, series: ['Invented series'] }, diagram: null }), undefined);
  assert.equal(await pick({ chart: null, diagram: { ...diagram, nodes: ['Sales VAT', 'Input VAT rose'] } }), undefined);
});

test('late AI responses are ignored after cancellation and unavailable visuals leave the answer usable', async () => {
  const stop = new AbortController();
  let release: (result: Anthropic.Message) => void = () => assert.fail('missing response handler');
  const ai = new Ai(new Budget(tmp(), 4), (_, signal) => {
    assert.equal(signal.aborted, false);
    return new Promise((resolve) => { release = resolve; });
  }, () => true);
  const pending = ai.visual(visualInput, datasets, stop.signal);
  stop.abort();
  release(message({ chart: null, diagram: { kind: 'comparison', nodes: ['Sales VAT', 'Input VAT'] } }));
  assert.equal(await pending, undefined);
  assert.deepEqual(visualInput.bullets, ['Sales generate output VAT.', 'Receipts substantiate input VAT.']);

  const offline = new Ai(new Budget(tmp(), 4), async () => assert.fail('offline must not call the provider'), () => false);
  assert.match(((await go(offline)) as { error: string }).error, /No Anthropic key/);
  assert.equal(await offline.visual(visualInput, datasets, new AbortController().signal), undefined);
});

test('a provider visual timeout leaves the draft text and budget usable', async () => {
  const ai = new Ai(new Budget(tmp(), 4), async () => {
    throw new Anthropic.APIConnectionTimeoutError();
  }, () => true);
  assert.equal(await ai.visual(visualInput, datasets, new AbortController().signal), undefined);
  assert.ok(ai.budget.spent > 0 && ai.budget.spent < ai.budget.cap);
});

// ---------- Web research ----------

const cite = (cited_text: string, url = 'https://www.gov.uk/x') => ({ type: 'web_search_result_location', cited_text, url, title: 'UK Government', encrypted_index: '' }) as any;
const result = (url: string) => ({ type: 'web_search_result', url, title: 'VAT guidance', page_age: 'April 10, 2025' });
const found = { type: 'web_search_tool_result', tool_use_id: 't', content: [result('https://www.gov.uk/x')] };
const cited = (text: string, ...cites: any[]) => ({ type: 'text', text, citations: cites });
const plain = (text: string) => ({ type: 'text', text, citations: null });
const web = (blocks: unknown[], read = async (_url: string, _signal?: AbortSignal): Promise<{ text: string; date?: string }> => ({ text: '' }), signal?: AbortSignal) =>
  toWebSlide(blocks as any, '22 November 2026', read, signal);

test('a researched fact must match a sentence in its cited source, including figures, units and periods', async () => {
  const source = 'The standard VAT rate is 20% in 2026.';
  const check = (claim: string, excerpt = source) => web([found, cited(claim, cite(excerpt))]);
  assert.equal(typeof await check(source), 'object');
  for (const incorrect of [
    'The standard VAT rate is 20% in 2025.',
    'The standard VAT rate is 20 basis points in 2026.',
    'The standard VAT rate is 25% in 2026.',
    'The standard VAT rate is 20%.',
    'The reduced VAT rate is 20% in 2026.',
    'The standard rate will double.',
  ]) assert.match(await check(incorrect) as string, /No claim/, incorrect);
  assert.match(await check('The bill took effect.', 'A witness denied that The bill took effect.') as string, /No claim/);
  assert.match(await web([found, cited(source, cite(source, 'https://www.gov.uk/absent'))]) as string, /No claim/);
});

test('approved hosts use HTTPS and dot-boundary matching', () => {
  assert.equal(researchUrl('https://www.GOV.uk/report')?.publisher, 'UK Government');
  assert.equal(researchUrl('https://www.legislation.gov.uk/report')?.publisher, 'UK Legislation');
  for (const url of ['http://gov.uk', 'https://badgov.uk', 'https://gov.uk.evil.com', 'https://gov.uk:8443', 'https://name:secret@gov.uk', 'https://gov.uk@evil.com', 'https://127.0.0.1', 'not a link']) {
    assert.equal(researchUrl(url), null, url);
  }
});

test('unapproved citations cannot supply a claim or trigger a fetch even when returned by search', async () => {
  const bad = 'https://gov.uk.evil.com/result';
  const claim = 'The standard VAT rate is 20%.';
  const search = { ...found, content: [...found.content, result(bad)] };
  const noFetch = async () => assert.fail('must never fetch an unapproved URL');
  assert.match(await web([search, cited(claim, cite(claim, bad))], noFetch) as string, /No claim/);
  assert.match(await web([search, cited(claim, cite('Short excerpt.', bad))], noFetch) as string, /No claim/);
  const kept = await web([search, cited(claim, cite('Short excerpt.', bad), cite(claim))], noFetch);
  assert.ok(typeof kept !== 'string');
  assert.deepEqual(kept.links.map((link) => link.url), ['https://www.gov.uk/x']);
});

test('fallback checks only the cited page and keeps its date and claim with the source', async () => {
  const claim = 'The standard VAT rate is 20%.';
  const signal = new AbortController().signal;
  const r = await web([plain('Searching.'), found, plain('- '), cited(claim, cite('The standard VAT rate'))], async (url, received) => {
    assert.equal(url, 'https://www.gov.uk/x');
    assert.equal(received, signal);
    return { text: `VAT guidance. ${claim} Other news.`, date: '2025-04-10' };
  }, signal);
  assert.ok(typeof r !== 'string');
  assert.deepEqual(r.slide.bullets, [claim]);
  assert.deepEqual(r.slide.sources, ['Live web research · 22 November 2026 · UK Government']);
  assert.deepEqual(r.links, [{
    title: 'VAT guidance', url: 'https://www.gov.uk/x', publisher: 'UK Government',
    date: '2025-04-10', updated: 'April 10, 2025', claims: [claim],
  }]);
});

test('fallback page requests are bounded and cancelled with the job', async () => {
  const urls = Array.from({ length: 5 }, (_, i) => `https://www.gov.uk/${i}`);
  const claim = 'The standard VAT rate is 20%.';
  const search = { ...found, content: urls.map(result) };
  const blocks = [search, cited(claim, ...urls.map((url) => cite('Short excerpt.', url)))];
  const fetched: string[] = [];
  assert.match(await web(blocks, async (url) => {
    fetched.push(url);
    return { text: '' };
  }) as string, /No claim/);
  assert.deepEqual(fetched, urls.slice(0, 3));
  const abort = new AbortController();
  const cancelled = await web(blocks, async () => {
    abort.abort();
    return { text: claim };
  }, abort.signal);
  assert.match(cancelled as string, /cancelled/);
});

test('fallback page fetches check the URL again and disable redirects', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (_url: URL, options?: RequestInit) => {
    assert.equal(options?.redirect, 'error');
    assert.ok(options?.signal instanceof AbortSignal);
    return new Response('<meta content="2025-04-10T09:30:00Z" property="article:published_time"><h1>VAT</h1><p>The standard VAT rate is 20%.</p>', { headers: { 'content-type': 'text/html' } });
  });
  assert.equal((await pageText('https://gov.uk.evil.com/x')).text, '');
  assert.equal(fetch.mock.callCount(), 0);
  const page = await pageText('https://gov.uk/x');
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal(page.date, '2025-04-10');
  assert.match(page.text, /The standard VAT rate is 20%\./);
});

test('research fails closed when an answer is unsupported or partially unverified', async () => {
  const claim = 'The standard VAT rate is 20%.';
  assert.match(await web([found, plain('NOT FOUND')]) as string, /No reliable/);
  assert.match(await web([found, plain('- Uncited claim')]) as string, /No claim/);
  assert.match(await web([found, cited(`- ${claim}`, cite(claim)), plain('\n- A bill became law.')]) as string, /Part of the web answer/);
  assert.match(await web([found, cited(claim, cite(claim)), plain(' That is a lot.')]) as string, /No claim/);
});

test('a question our data cannot answer is flagged for research; a web slide always waits for approval', async () => {
  const r = await go(new Ai(new Budget(tmp(), 4), async () => message(reply({ answered: false, chart: null, layout: 'statement', bullets: ['We do not have that'] })), () => true));
  assert.equal('slide' in r && r.answered, false);
  const slide = toSlide(reply(), datasets, 'gen-web-1') as Slide;
  const s = addDraft({ ...emptyState(), autoShow: true }, { id: 'w', kind: 'answer', heard: 'q', slide, from: 'web', at: 0 });
  assert.ok(!isCovered(s) && s.drafts.length === 1);
});

test('research spends within the cap and counts searches', async () => {
  const file = tmp();
  const ai = new Ai(new Budget(file, 4), async () => ({ stop_reason: 'end_turn', content: [found, cited('The standard VAT rate is 20%.', cite('The standard VAT rate is 20%.'))], usage: { input_tokens: 10_000, output_tokens: 100, server_tool_use: { web_search_requests: 2 } } }) as any, () => true);
  const r = await ai.research('what is the standard VAT rate', new AbortController().signal);
  assert.ok('slide' in r && r.links?.length === 1);
  assert.ok(Math.abs(ai.budget.spent - 0.041) < 1e-9);
  const broke = new Ai(new Budget(tmp(), 0.1), async () => assert.fail('should not call'), () => true);
  assert.match(((await broke.research('q', new AbortController().signal)) as any).error, /cap reached/);
});

test('a repeated research question is answered from the session cache without a second search', async () => {
  let calls = 0;
  const ai = new Ai(new Budget(tmp(), 4), async () => {
    calls++;
    return { stop_reason: 'end_turn', content: [found, cited('The standard VAT rate is 20%.', cite('The standard VAT rate is 20%.'))], usage: { input_tokens: 1000, output_tokens: 20 } } as any;
  }, () => true);
  const first = await ai.research('What is the standard VAT rate?', new AbortController().signal);
  const again = await ai.research('what is the standard VAT rate', new AbortController().signal);
  assert.equal(calls, 1);
  assert.ok('slide' in first && 'slide' in again);
  assert.deepEqual(again.slide.bullets, first.slide.bullets);
  assert.notEqual(again.slide.id, first.slide.id);
  await ai.research('What is the standard VAT rate?', new AbortController().signal, 'Different context');
  assert.equal(calls, 2, 'different context is a different question');
});

test('a verified web sentence cannot stand in for multiple explicit questions', async () => {
  const ai = new Ai(new Budget(tmp(), 4), async () => ({
    stop_reason: 'end_turn',
    content: [found, cited('The standard VAT rate is 20%', cite('The standard VAT rate is 20%'))],
    usage: { input_tokens: 1000, output_tokens: 20 },
  }) as unknown as Anthropic.Message, () => true);
  const result = await ai.research('What is the standard VAT rate? What about the reduced rate?', new AbortController().signal);
  assert.ok('error' in result);
  assert.match(result.error, /every part/);
});

test('web search receives the scoped registry and carries a total search limit through continuation', async () => {
  const calls: Anthropic.MessageCreateParamsNonStreaming[] = [];
  const ai = new Ai(new Budget(tmp(), 4), async (body) => {
    calls.push(body);
    return {
      stop_reason: calls.length === 1 ? 'pause_turn' : 'end_turn', content: [],
      usage: { input_tokens: 2000, output_tokens: 40, server_tool_use: { web_search_requests: 2 } },
    } as unknown as Anthropic.Message;
  }, () => true);
  await ai.research('Question', new AbortController().signal, 'Previous sourced answer');
  assert.deepEqual(calls.map((body) => body.tools?.map((tool) => 'max_uses' in tool && tool.max_uses)), [[3], [1]]);
  const search = calls[0].tools?.[0];
  assert.ok(search && 'allowed_domains' in search);
  assert.ok(search.allowed_domains?.includes('legislation.gov.uk'));
  assert.ok(search.allowed_domains?.includes('gov.uk'));
  assert.ok(!search.allowed_domains?.includes('reuters.com'));
  assert.match(JSON.stringify(calls[0].messages), /Previous sourced answer/);
});

test('private lives and gossip are never shown', async () => {
  const line = (s: string) => cited(s, cite(s));
  for (const s of ['He admitted being unfaithful', 'Reports of relationships with two women', 'She is allegedly a spy', 'Scrutiny over his personal relationships'])
    assert.equal(typeof (await web([found, line(s)])), 'string', s);
  assert.notEqual(typeof (await web([found, line("The practice reviews VAT entries with its bookkeepers")])), 'string');

});

test('a slide card in the Q&A queue jumps the deck to our own slide, fully built, and pauses cues', () => {
  const i = idx('q2-calibration');
  const queued = addDraft(run(emptyState(), { type: 'goto', index: idx('close-mic-drop') }), { id: 'c', kind: 'answer', heard: 'can we see the exact penny match again', slide: spine[i], from: 'slide', goto: i, at: 0 });
  const s = run(queued, { type: 'draft', action: 'show', id: 'c' });
  assert.equal(s.index, i);
  assert.equal(s.live?.id, 'q2-calibration');
  assert.equal(s.reveal, elementCount(spine[i]));
  assert.equal(s.instant, true);
  assert.equal(isCovered(s), false, 'a real script slide, not a Q&A cover');
  assert.equal(run(s, say('VAT evidence lineage')).index, i, 'talking about it in Q&A moves nothing');
});

test('the fast router only ever returns our own slide and prepared-answer ids', async () => {
  const bank = preparedBank().map(({ id, question }) => ({ id, question }));
  const ask = (r: unknown) => new Ai(new Budget(tmp(), 1), async () => message(r), () => true).route('can we see the exact penny match', spine, bank, new AbortController().signal);
  assert.deepEqual(await ask({ slide: 'q2-calibration', bank: null }), { slide: 'q2-calibration', bank: null });
  assert.deepEqual(await ask({ slide: 'made-up-slide', bank: bank[0].id }), { slide: null, bank: bank[0].id });
  assert.deepEqual(await ask({ slide: null, bank: 'no-such-answer' }), { slide: null, bank: null });
  const failing = new Ai(new Budget(tmp(), 1), async () => { throw new Error('down'); }, () => true);
  assert.deepEqual(await failing.route('anything', spine, bank, new AbortController().signal), { slide: null, bank: null }, 'an error means no opinion');
});
