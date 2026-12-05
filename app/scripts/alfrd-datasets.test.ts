import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { buildAll, serialize } from './build-alfrd-datasets.ts';
import { CLEAN, fixed2, pence } from './alfrd-lib.ts';
import { validate } from './validate-datasets.ts';

const ds = (k: string) => JSON.parse(fs.readFileSync(path.join(CLEAN, `${k}.json`), 'utf8'));
const val = (k: string, s: string, x = 'value') => {
  const d = ds(k);
  return d.series[s][d.x.indexOf(x)];
};

test('data/clean passes the strict validator', () => {
  assert.deepEqual(validate(), []);
});

test('the build is deterministic and matches the committed files', () => {
  const a = buildAll().map(serialize), b = buildAll().map(serialize);
  assert.deepEqual(a, b);
  for (const d of buildAll()) assert.equal(fs.readFileSync(path.join(CLEAN, `${d.key}.json`), 'utf8'), serialize(d), d.key);
});

test('Q2 26A2 matches HMRC to the penny', () => {
  assert.equal(fixed2(val('q2_calibration', 'CloseOS computed', 'vatDueSales')), '3436.27');
  assert.equal(fixed2(val('q2_calibration', 'CloseOS computed', 'vatReclaimedCurrPeriod')), '1904.10');
  assert.equal(fixed2(val('q2_calibration', 'CloseOS computed', 'netVatDue')), '1532.17');
  assert.ok(ds('q2_calibration').series.Variance.every((v: number) => v === 0));
});

test('verified pitch figures are present', () => {
  assert.equal(val('q3_vat_breakdown', 'Gross', 'CapEx: EK43S grinder (capitalised)'), 4800);
  assert.equal(val('q3_vat_breakdown', 'VAT rate', 'VFOOD7720 roasted beans (0%)'), 0);
  assert.equal(val('q3_vat_breakdown', 'VAT rate', 'VFOOD4220 hot drinks (20%)'), 20);
  assert.deepEqual(ds('this_week_delta').series['Box 4 VAT reclaimed'], [3316.2, 3348.6, 32.4]);
  assert.equal(val('this_week_delta', 'EXC-Q1: £300.00 ATM cash withdrawal 14 Nov (ATM Brixton): purpose unknown', 'After ingest'), 0);
  assert.deepEqual(ds('trust_shield_threats').x.slice(0, 2), ['THREAT-INJ-001', 'THREAT-BEC-001']);
  assert.match(ds('trust_shield_threats').source, /12-39-99 \/ 99887766.*12-35-10 \/ 81002345/);
  assert.match(ds('pqc_audit_metrics').source, /FIPS-204-ML-DSA-65.*SHA3-256.*Fiona Keane, ACA.*InvalidSignature/);
  assert.equal(val('pqc_audit_metrics', 'Tamper test: amount changed'), 0.01);
  assert.equal(val('pocket_fd_bridge', 'Running total', 'Q3 bank net change'), -9299.09);
  assert.equal(Math.min(...ds('pocket_fd_steamline').series['60-day terms (offer)']), -8542);
  assert.equal(val('practice_queue', 'Lie-detector discrepancy', 'Jordan Lee'), 3000);
  assert.equal(val('engineering_proof', 'Tests passing at submission (W6)'), 582);
  assert.equal(val('engineering_proof', 'Tests collected at submission (W6)'), 582);
});

test('pence helpers are exact', () => {
  assert.equal(pence('-1532.17'), -153217n);
  assert.equal(pence('104679'), 10467900n);
  assert.equal(fixed2(1904.1), '1904.10');
  assert.throws(() => pence('1.005'));
  assert.throws(() => fixed2(0.001));
});

test('the validator rejects bad datasets', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'alfrd-'));
  const q2 = ds('q2_calibration');
  fs.writeFileSync(path.join(dir, 'q2_calibration.json'), JSON.stringify({ ...q2, source: ' ', asOf: '', extra: 1, series: { ...q2.series, 'CloseOS computed': [3436.28, ...q2.series['CloseOS computed'].slice(1)] } }));
  const errs = validate(dir).join('\n');
  assert.match(errs, /Unrecognized key/);
  fs.writeFileSync(path.join(dir, 'q2_calibration.json'), JSON.stringify({ ...q2, source: ' ', asOf: '', series: { ...q2.series, 'CloseOS computed': [3436.28, ...q2.series['CloseOS computed'].slice(1)] } }));
  const errs2 = validate(dir).join('\n');
  assert.match(errs2, /empty source/);
  assert.match(errs2, /empty asOf/);
  assert.match(errs2, /vatDueSales computed = 3436.28, expected 3436.27/);
  assert.match(errs2, /trust_shield_threats.json: missing/);
  fs.rmSync(dir, { recursive: true });
});
