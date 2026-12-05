import assert from 'node:assert/strict';
import { test } from 'node:test';
import { splitFigures } from '../src/Figures.tsx';

const figs = (text: string) => splitFigures(text).filter((part) => part.figure).map((part) => part.text);

test('counts up monetary figures and rates while leaving dates and identifiers alone', () => {
  assert.deepEqual(figs('Input VAT changed by -£0.01'), ['-£0.01']);
  assert.deepEqual(figs('Standard VAT rate: 20%'), ['20%']);
  assert.deepEqual(figs('Larkhall Q3 2026 and ML-DSA-65'), []);
});

test('figure parsing preserves the text, GBP sign, commas and exact decimals', () => {
  const text = 'The net VAT due in Q2 is £1,532.17.';
  const parts = splitFigures(text);
  assert.equal(parts.map((part) => part.text).join(''), text);
  assert.deepEqual(parts.find((part) => part.figure)?.figure, {
    value: 1532.17, decimals: 2, sign: '£', suffix: '', whole: 1,
  });
});
