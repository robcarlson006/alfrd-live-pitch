import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseBuyer, parseConcentration, parseGroup } from '../src/scenes/parse.ts';

test('grouped inputs preserve source labels and names', () => {
  assert.deepEqual(parseGroup('Sales channels: Stripe, TillPoint and Peppol'), {
    label: 'Sales channels', names: ['Stripe', 'TillPoint', 'Peppol'],
  });
  assert.deepEqual(parseGroup('Suppliers: Bluebell, which the practice verified'), {
    label: 'Suppliers', names: ['Bluebell'],
  });
  assert.equal(parseGroup('The receipts match the bank statement'), null);
});

test('evidence labels preserve narrative detail and do not treat a VAT rate as a customer concentration', () => {
  assert.deepEqual(parseBuyer('Bank ledger: Lloyds statement reconciled'), {
    label: 'Bank ledger', detail: 'Lloyds statement reconciled',
  });
  assert.equal(parseBuyer('Show the original source file'), null);
  assert.equal(parseConcentration('VAT applied at 20%'), null);
  assert.deepEqual(parseConcentration('Wholesale customers make up 20% of revenue'), {
    pct: 20, text: '20%', caption: 'Wholesale customers: share of revenue',
  });
});
