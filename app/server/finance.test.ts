import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatValue, lookup, slideSources } from '../shared/schema.ts';
import { datasets, q2, spine } from './closeos-fixture.test.ts';

test('Q2 calibration balances to the verified penny and preserves its provenance on stage', () => {
  const [sales, reclaim, net] = q2.series.Amount.map((value) => Math.round(value! * 100));
  assert.equal(sales, 343627);
  assert.equal(reclaim, 190410);
  assert.equal(net, 153217);
  assert.equal(sales - reclaim, net);
  assert.equal(lookup(datasets, q2.key, 'Amount', 'Net VAT'), '£1,532.17');
  assert.ok(slideSources(spine.find((s) => s.id === 'q2-calibration')!, Object.fromEntries(datasets)).some((source) => source.includes(q2.source)));
});

test('GBP labels show signs, thousands separators and exact pence', () => {
  assert.equal(formatValue(1904.10, 'GBP'), '£1,904.10');
  assert.equal(formatValue(-0.01, 'GBP'), '-£0.01');
  assert.equal(formatValue(0, 'GBP'), '£0.00');
});
