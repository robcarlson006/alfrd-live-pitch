// Strict gate for data/clean/: every file must be an exact Dataset (no unknown keys), sourced, dated,
// rectangular and finite; the CloseOS files must match a fresh rebuild byte for byte, and the Q2 26A2
// calibration must match HMRC's filed return to the penny. Exits 1 on the first list of failures.
//   npx tsx scripts/validate-datasets.ts
import fs from 'node:fs';
import path from 'node:path';
import { Dataset } from '../shared/schema.ts';
import { buildAll, HMRC_FIELDS, serialize } from './build-alfrd-datasets.ts';
import { CLEAN, fixed2, isMain, packPath, readJson } from './alfrd-lib.ts';

// The verified CloseOS numbers in AGENTS.md / SPEC.md §2.1, as exact decimal strings.
const Q2_EXPECTED: Record<(typeof HMRC_FIELDS)[number], string> = {
  vatDueSales: '3436.27', vatDueAcquisitions: '0.00', totalVatDue: '3436.27', vatReclaimedCurrPeriod: '1904.10', netVatDue: '1532.17',
  totalValueSalesExVAT: '104679.00', totalValuePurchasesExVAT: '63187.00', totalValueGoodsSuppliedExVAT: '0.00', totalAcquisitionsExVAT: '0.00',
};
const ISO = /^\d{4}-\d{2}-\d{2}$/;

export function validate(dir = CLEAN): string[] {
  const errs: string[] = [];
  const fail = (f: string, m: string) => errs.push(`${f}: ${m}`);
  if (!fs.existsSync(dir)) return [`${dir} does not exist`];
  const files = fs.readdirSync(dir).filter((f) => f.endsWith('.json')).sort();
  const seen = new Map<string, Dataset>();
  for (const f of files) {
    let raw: unknown;
    try { raw = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')); } catch (e) { fail(f, `invalid JSON: ${(e as Error).message}`); continue; }
    const p = Dataset.strict().safeParse(raw);
    if (!p.success) { for (const i of p.error.issues) fail(f, `schema: ${i.path.join('.') || '(root)'} ${i.message}`); continue; }
    const d = p.data;
    if (`${d.key}.json` !== f) fail(f, `key "${d.key}" does not match the file name`);
    if (!d.source.trim()) fail(f, 'empty source');
    if (!d.asOf.trim()) fail(f, 'empty asOf');
    else if (!ISO.test(d.asOf) || Number.isNaN(Date.parse(d.asOf))) fail(f, `asOf "${d.asOf}" is not YYYY-MM-DD`);
    if (!d.title.trim()) fail(f, 'empty title');
    if (d.placeholder) fail(f, 'placeholder data');
    if (!d.x.length || !Object.keys(d.series).length) fail(f, 'no data');
    if (new Set(d.x).size !== d.x.length) fail(f, 'duplicate x labels');
    for (const [s, v] of Object.entries(d.series)) {
      if (v.length !== d.x.length) fail(f, `series "${s}" has ${v.length} values for ${d.x.length} x labels`);
      if (v.some((n) => n !== null && !Number.isFinite(n))) fail(f, `series "${s}" has a non-finite value`);
    }
    for (const m of ['units', 'seriesSources', 'seriesVerified'] as const)
      for (const k of Object.keys(d[m] ?? {})) if (!(k in d.series)) fail(f, `${m} names unknown series "${k}"`);
    for (const [k, s] of Object.entries(d.seriesSources ?? {})) if (!s.trim()) fail(f, `empty seriesSources["${k}"]`);
    for (const [s, v] of Object.entries(d.series)) {
      const u = d.units?.[s] ?? d.unit;
      if (u === 'GBP') for (const n of v) if (n !== null) { try { fixed2(n); } catch { fail(f, `series "${s}" has a fraction of a penny: ${n}`); } }
    }
    seen.set(d.key, d);
  }

  // Q2 26A2 penny checks: HMRC raw file, CloseOS computed, and the AGENTS.md figures all agree exactly.
  const q2 = seen.get('q2_calibration');
  if (!q2) fail('q2_calibration.json', 'missing');
  else {
    const hmrc = readJson<Record<string, number>>(packPath('firm/hmrc-api/vat-return-26A2-larkhall.json'));
    if (q2.x.join() !== HMRC_FIELDS.join()) fail('q2_calibration.json', `x must be ${HMRC_FIELDS.join(', ')}`);
    HMRC_FIELDS.forEach((field, i) => {
      const want = Q2_EXPECTED[field];
      const got = { filed: q2.series['HMRC filed (26A2)']?.[i], computed: q2.series['CloseOS computed']?.[i], raw: hmrc[field] };
      for (const [k, v] of Object.entries(got)) if (v == null || fixed2(v) !== want) fail('q2_calibration.json', `${field} ${k} = ${v}, expected ${want}`);
      if (q2.series.Variance?.[i] !== 0) fail('q2_calibration.json', `${field} variance ${q2.series.Variance?.[i]}, expected 0.00`);
    });
  }

  // Every CloseOS dataset must be exactly what the generator produces from the sources now.
  let built: Dataset[] = [];
  try { built = buildAll(); } catch (e) { fail('build-alfrd-datasets.ts', (e as Error).message); }
  for (const d of built) {
    const f = `${d.key}.json`;
    if (!files.includes(f)) fail(f, 'missing (run npm run data:alfrd)');
    else if (fs.readFileSync(path.join(dir, f), 'utf8') !== serialize(d)) fail(f, 'differs from a fresh build (run npm run data:alfrd)');
  }
  return errs;
}

if (isMain(import.meta.url)) {
  const errs = validate();
  if (errs.length) {
    console.error(`✗ data/clean failed validation (${errs.length}):\n  ${errs.join('\n  ')}`);
    process.exit(1);
  }
  console.log(`✓ data/clean: ${fs.readdirSync(CLEAN).filter((f) => f.endsWith('.json')).length} datasets valid; Q2 26A2 matches HMRC to the penny`);
}
