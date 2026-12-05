import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { Teleprompter } from '../src/Teleprompter.tsx';
import { SpineSlide, type Rehearsal } from '../shared/schema.ts';

const speakers = ['Panshul', 'Gabriel', 'Clinton', 'Rob'];
const spine = speakers.map((speaker) => SpineSlide.parse({
  id: speaker === 'Clinton' ? 'live-demo' : speaker.toLowerCase(),
  title: `${speaker}'s section`,
  speaker,
  layout: 'statement',
  say: 'Trace the ledger. Open the source. Check the evidence.',
  cues: ['trace the ledger', 'open the source'],
  bullets: ['Check the evidence'],
  elementCues: [['check the evidence']],
}));

const render = (index: number, demoMode = false, readOnly = false, rehearsal: Rehearsal | null = null) => renderToStaticMarkup(createElement(Teleprompter, {
  spine, index, demoMode, readOnly, reveal: 1, onScript: true, skipped: [], paused: false,
  cueActive: true, rehearsal, connected: true, standalone: true,
  resolve: (text) => text, send: () => {},
}));

test('the teleprompter renders four presenter accents, speaker filters, handoff and pacing', () => {
  const html = render(0);
  for (const speaker of speakers) {
    assert.match(html, new RegExp(`data-speaker="${speaker.toLowerCase()}"`));
    assert.match(html, new RegExp(`aria-pressed="false">${speaker}</button>`));
  }
  assert.match(html, /aria-label="Highlight My Lines"/);
  assert.match(html, /UP NEXT:<\/span><span[^>]+>Gabriel</);
  assert.match(html, /<time dateTime="PT180S">3:00<\/time>/i);
  assert.match(html, /<progress[^>]+max="180"/);
  assert.match(html, /Panshul<strong class="sr-only"> speaking<\/strong>/);
  assert.equal((html.match(/aria-label="0:00 used of 0:45 planned"/g) ?? []).length, 4);
  assert.match(html, /<mark[^>]*><span>Trace the ledger<\/span><\/mark>/);
  assert.match(html, /<mark[^>]*><span>Open the source<\/span><\/mark>/);
  assert.match(html, /<mark[^>]*><span>Check the evidence<\/span><\/mark>/);
});

test('the pitch clock warns at 30 seconds and stops at zero', (t) => {
  const startedAt = 1_000_000;
  const rehearsal = { startedAt, entries: [{ id: 'panshul', index: 0, at: startedAt, via: 'goto' as const }] };
  t.mock.timers.enable({ apis: ['Date'], now: startedAt + 149_000 });
  assert.match(render(0, false, false, rehearsal), /data-expiring="false"><time dateTime="PT31S">0:31<\/time>/);
  t.mock.timers.setTime(startedAt + 150_000);
  assert.match(render(0, false, false, rehearsal), /data-expiring="true"><time dateTime="PT30S">0:30<\/time><span>Final 30 seconds/);
  t.mock.timers.setTime(startedAt + 181_000);
  assert.match(render(0, false, false, rehearsal), /<time dateTime="PT0S">0:00<\/time><span>Time up/);
});

test('demo mode pins the current notes and omits handoff and write controls for remote presenters', () => {
  const html = render(2, true, true);
  assert.match(html, /FREE-DRIVE DEMO MODE/);
  assert.match(html, /Clinton&#x27;s section/);
  assert.match(html, /Voice cues paused/);
  assert.doesNotMatch(html, /UP NEXT:|Start pitch clock|>Next<|>Back<|Rob&#x27;s section/);
});
