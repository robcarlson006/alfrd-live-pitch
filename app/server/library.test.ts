import assert from 'node:assert/strict';
import test from 'node:test';
import { generic, libTitle } from '../src/ChartLibrary.tsx';
import { checkSlide } from './state.ts';
import { datasets } from './closeos-fixture.test.ts';

test('every dataset in the operator chart library is accepted by the stage', () => {
  const refused: string[] = [];
  for (const d of datasets.values()) {
    if (!d.x.length || !Object.keys(d.series).length) continue;
    const problem = checkSlide({ id: `lib-${d.key}`, layout: 'chart', title: libTitle(d.title), bullets: [], chart: generic(d), sources: [] }, datasets);
    if (problem) refused.push(`${d.key}: ${problem}`);
  }
  assert.deepEqual(refused, []);
});

test('library titles lose typed numbers but keep years', () => {
  assert.equal(libTitle('What 5 practices reconcile'), 'What practices reconcile');
  assert.equal(libTitle('Larkhall VAT calibration, 2026'), 'Larkhall VAT calibration, 2026');
});
