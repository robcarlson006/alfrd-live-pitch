// Builds the CloseOS pitch datasets in data/clean/ from sources/alfrd-hackathon (read-only).
//   npx tsx scripts/build-alfrd-datasets.ts            # from the committed engine snapshot + raw source files
//   npx tsx scripts/build-alfrd-datasets.ts --refresh  # first re-run the CloseOS Python engine (needs its requirements.txt)
// Every amount is either read from a raw source file or produced by the CloseOS Decimal engine
// (alfrd_engine_extract.py). Arithmetic here is integer pence only, and each derived total is checked
// against the engine's own figure. Output is deterministic: no timestamps, stable key order.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import type { Dataset } from '../shared/schema.ts';
import { CLEAN, gbp, isMain, match, must, num, packPath, pence, readJson, readText, ROOT, SNAPSHOT, SRC, srcPath } from './alfrd-lib.ts';

const SPEC = srcPath('SPEC.md');
const PROGRESS = srcPath('PROGRESS.md');
const README = srcPath('README.md');
const HMRC_Q2 = packPath('firm/hmrc-api/vat-return-26A2-larkhall.json');
const OBLIGATIONS = packPath('firm/hmrc-api/vat-obligations-larkhall.json');
const ENGINE = 'app/scripts/alfrd-engine-snapshot.json (CloseOS engine run by app/scripts/alfrd_engine_extract.py)';

export const HMRC_FIELDS = ['vatDueSales', 'vatDueAcquisitions', 'totalVatDue', 'vatReclaimedCurrPeriod', 'netVatDue',
  'totalValueSalesExVAT', 'totalValuePurchasesExVAT', 'totalValueGoodsSuppliedExVAT', 'totalAcquisitionsExVAT'] as const;

export function refreshSnapshot() {
  const venv = path.join(SRC, '.venv/bin/python');
  const py = process.env.ALFRD_PYTHON || (fs.existsSync(venv) ? venv : 'python3');
  const out = execFileSync(py, [path.join(import.meta.dirname, 'alfrd_engine_extract.py')], { encoding: 'utf8', maxBuffer: 64 << 20 });
  JSON.parse(out);
  fs.writeFileSync(SNAPSHOT, out);
}

const ds = (d: Omit<Dataset, 'placeholder' | 'curated' | 'verified'> & { verified?: boolean }): Dataset => ({
  key: d.key, title: d.title, unit: d.unit, ...(d.units && { units: d.units }), source: d.source,
  ...(d.seriesSources && { seriesSources: d.seriesSources }), asOf: d.asOf, placeholder: false, curated: false,
  verified: d.verified ?? true, ...(d.seriesVerified && { seriesVerified: d.seriesVerified }), x: d.x, series: d.series,
});

function periodEnd(periodKey: string) {
  const ob = readJson<{ obligations: { periodKey: string; end: string }[] }>(OBLIGATIONS).obligations;
  return must(ob.find((o) => o.periodKey === periodKey), `${periodKey} in ${OBLIGATIONS}`).end;
}

export function buildAll(S = readJson(path.relative(ROOT, SNAPSHOT))): Dataset[] {
  const spec = readText(SPEC), progress = readText(PROGRESS), readme = readText(README);

  // 1. Q2 calibration: HMRC filed return (raw JSON) vs CloseOS computed (engine), variance in pence.
  const hmrc = readJson<Record<string, number | string>>(HMRC_Q2);
  const cal = S.q2_calibration;
  if (hmrc.periodKey !== '26A2' || cal.period_key !== '26A2' || cal.exact_match !== true) throw new Error('Q2 26A2 calibration is not an exact match');
  const filed = HMRC_FIELDS.map((f) => pence(must(hmrc[f], `${f} in ${HMRC_Q2}`)));
  const computed = HMRC_FIELDS.map((f) => pence(must(cal.computed[f], `computed ${f}`)));
  const variance = HMRC_FIELDS.map((_, i) => computed[i] - filed[i]);
  if (variance.some((v) => v !== 0n)) throw new Error(`Q2 variance is not zero: ${variance}`);
  for (const f of ['vatDueSales', 'vatReclaimedCurrPeriod', 'netVatDue'] as const)
    match(spec, new RegExp('`' + f + '`: `"' + cal.computed[f].replace('.', '\\.') + '"`'), `SPEC.md ${f}`);
  const q2 = ds({
    key: 'q2_calibration', title: 'Q2 VAT calibration: HMRC 26A2 filed vs CloseOS (Larkhall Coffee Roasters)', unit: 'GBP',
    source: `${HMRC_Q2} (HMRC filed return, periodKey 26A2) vs CloseOS close engine over ${packPath('worked-examples/larkhall/')}; exact targets in ${SPEC} §2.1`,
    seriesSources: { 'HMRC filed (26A2)': HMRC_Q2, 'CloseOS computed': `${ENGINE}: q2_calibration().computed`, Variance: 'CloseOS computed − HMRC filed, integer pence' },
    asOf: periodEnd('26A2'), x: [...HMRC_FIELDS],
    series: { 'HMRC filed (26A2)': filed.map(num), 'CloseOS computed': computed.map(num), Variance: variance.map(num) },
  });

  // 2. Q3 VAT breakdown by UK rule (engine close lines grouped by uk_rule, before this-week).
  const LABELS: Record<string, string> = {
    VFOOD7720: 'VFOOD7720 roasted beans (0%)',
    VFOOD4220: 'VFOOD4220 hot drinks (20%)',
    'VFOOD7720 + VAT 20% standard-rated (equipment rental / consumables)': 'Wholesale invoices, beans 0% + rental/consumables 20%',
    'VAT Notice 703': 'VAT Notice 703 USD exports (0%)',
    'CapEx: capitalised equipment, input VAT reclaimable': 'CapEx: EK43S grinder (capitalised)',
    'Input VAT 20% reclaimable (VATA 1994 s.24-26)': 'Standard-rated purchases (20% reclaimable)',
    'VAT Notice 701/14 zero-rated green coffee': 'VAT Notice 701/14 green coffee (0%)',
    'Zero-rated purchase (0% VAT)': 'Zero-rated purchases (0%)',
    'VAT Notice 744B zero-rated international freight': 'VAT Notice 744B international freight (0%)',
    'Exempt rent, no option to tax (VATA 1994 Sch 9 Grp 1)': 'Exempt rent (no option to tax)',
    'Exempt insurance + IPT (IPT never reclaimable)': 'Exempt insurance + IPT',
    'Exempt financial services (VATA 1994 Sch 9 Grp 5)': 'Exempt financial services (bank, Stripe fees)',
    'Market pitch fee, no VAT charged': 'Market pitch fees (no VAT charged)',
    'Missing VAT receipt: input VAT disallowed (K&K checklist item 12)': 'Missing receipts (input VAT disallowed)',
  };
  const cats = (S.q3.categories as any[]).map((c) => ({ ...c, label: must(LABELS[c.uk_rule], `label for uk_rule "${c.uk_rule}"`) }));
  cats.sort((a, b) => Object.keys(LABELS).indexOf(a.uk_rule) - Object.keys(LABELS).indexOf(b.uk_rule));
  const capex = must(cats.find((c) => c.uk_rule.startsWith('CapEx')), 'CapEx line');
  const grinder = must(S.pocket_fd.profit_to_cash.bridge_items.find((b: any) => b.key === 'grinder_capex'), 'grinder_capex');
  if (pence(capex.net_gbp) + pence(capex.vat_gbp) !== -pence(grinder.amount_gbp)) throw new Error('CapEx gross != grinder bridge item');
  match(spec, /EK43S grinder £4,800 CapEx/, 'SPEC.md EK43S £4,800');
  const rate = (r: string) => (r === '0%' ? 0 : r === '20%' ? 20 : null);
  const q3 = ds({
    key: 'q3_vat_breakdown', title: 'Q3 (Sep–Nov 2026) Larkhall VAT by UK rule, before this-week', unit: 'GBP',
    units: { Lines: 'lines', 'VAT rate': '%' },
    source: `${packPath('clients/larkhall/')} via CloseOS compute_close("Q3") in ${ENGINE}; rules per ${SPEC} §2.1. Q3 return 26A3: Box 1 £${S.q3.boxes['1'].amount_gbp}, Box 4 £${S.q3.boxes['4'].amount_gbp}, Box 5 £${S.q3.boxes['5'].amount_gbp}; BE-4289 quarantined and excluded. CapEx = ${packPath(capex.example_files[0])}`,
    seriesSources: Object.fromEntries(['Net (ex VAT)', 'VAT', 'Gross', 'Lines', 'VAT rate'].map((s) => [s, `${ENGINE}: q3.categories (${s === 'Gross' ? 'net + VAT in pence' : 'engine value'})`])),
    seriesVerified: { 'VAT rate': true },
    asOf: periodEnd(S.q3.period_key), x: cats.map((c) => c.label),
    series: {
      'Net (ex VAT)': cats.map((c) => gbp(c.net_gbp)), VAT: cats.map((c) => gbp(c.vat_gbp)),
      Gross: cats.map((c) => num(pence(c.net_gbp) + pence(c.vat_gbp))), Lines: cats.map((c) => c.line_count),
      'VAT rate': cats.map((c) => rate(c.vat_rate)),
    },
  });

  // 3. This-week delta: Q3 before vs after ingesting this-week/larkhall/.
  const tw = S.this_week, vb = tw.vat_diff.before, va = tw.vat_diff.after;
  const cleared = new Map<string, any>(tw.cleared.map((c: any) => [c.id, c]));
  const remaining = new Set<string>(tw.remaining);
  const trio = (b: bigint, a: bigint) => [num(b), num(a), num(a - b)];
  const twSeries: Record<string, (number | null)[]> = {};
  const twSources: Record<string, string> = {};
  const twUnits: Record<string, string> = {};
  for (const [box, label] of [['1', 'Box 1 VAT due on sales'], ['4', 'Box 4 VAT reclaimed'], ['5', 'Box 5 net VAT (negative = repayment)'], ['6', 'Box 6 sales ex VAT'], ['7', 'Box 7 purchases ex VAT']]) {
    twSeries[label] = trio(pence(vb[box]), pence(va[box]));
    twSources[label] = `${ENGINE}: this_week.vat_diff box ${box}`;
  }
  if (pence(va['4']) - pence(vb['4']) !== pence(tw.vat_diff.box4_delta_gbp)) throw new Error('Box 4 delta mismatch');
  if (pence(va['5']) - pence(vb['5']) !== pence(tw.vat_diff.box5_delta_gbp)) throw new Error('Box 5 delta mismatch');
  twSeries['Open exceptions'] = [S.q3.kpis.open_exceptions, tw.kpis_after.open_exceptions, tw.kpis_after.open_exceptions - S.q3.kpis.open_exceptions];
  twUnits['Open exceptions'] = 'items';
  twSources['Open exceptions'] = `${ENGINE}: summary("Q3").kpis.open_exceptions before/after`;
  for (const e of tw.exceptions_before as any[]) {
    if (e.status !== 'open') continue;
    const c = cleared.get(e.id);
    if (!c && !remaining.has(e.id)) throw new Error(`${e.id} neither cleared nor remaining`);
    const name = `${e.id}: ${e.title}`;
    twSeries[name] = trio(pence(e.amount_gbp), c ? 0n : pence(e.amount_gbp));
    twSources[name] = c ? `Cleared by ${packPath(c.evidence_file)}${e.id === 'EXC-Q1' ? ` (transcript of ${packPath(tw.voice_note.audio_file)})` : ''}: ${c.resolution}` : 'Still open after this-week (engine remaining_exceptions)';
  }
  twSeries['WhatsApp chase items drafted for Maya'] = [null, tw.chase.items, null];
  twUnits['WhatsApp chase items drafted for Maya'] = 'items';
  twSeries['VAT at stake in the chase'] = [null, gbp(tw.chase.vat_at_stake_gbp), null];
  twSeries['this-week files ingested'] = [null, tw.ingested_files.length, null];
  twUnits['this-week files ingested'] = 'files';
  for (const k of ['WhatsApp chase items drafted for Maya', 'VAT at stake in the chase', 'this-week files ingested']) twSources[k] = `${ENGINE}: ingest_this_week()`;
  match(spec, /Vauxhall Packaging Co £68\.40/, 'SPEC.md Vauxhall'); match(spec, /London Barista Supply £126\.00/, 'SPEC.md London Barista');
  const thisWeek = ds({
    key: 'this_week_delta', title: 'Ingest This Week (1–4 Dec): Q3 before vs after', unit: 'GBP', units: twUnits,
    source: `${packPath('this-week/larkhall/')} (Maya's voice note ${packPath(tw.voice_note.audio_file)}, transcript ${packPath(tw.voice_note.source_file)}, receipt photos) via CloseOS ingest_this_week() in ${ENGINE}; ${SPEC} §2.2`,
    seriesSources: twSources, asOf: '2026-12-04', x: ['Before ingest', 'After ingest', 'Change'], series: twSeries,
  });

  // 4. Trust Shield threats.
  const alerts = S.trust_shield.alerts as any[];
  const inj = must(alerts.find((a) => a.id === 'THREAT-INJ-001'), 'THREAT-INJ-001');
  const bec = must(alerts.find((a) => a.id === 'THREAT-BEC-001'), 'THREAT-BEC-001');
  const cl = bec.comparison.claimed, vf = bec.comparison.verified;
  if (cl.sort_code !== '12-39-99' || cl.account !== '99887766' || vf.sort_code !== '12-35-10' || vf.account !== '81002345') throw new Error('BEC bank details changed');
  for (const id of ['THREAT-INJ-001', 'THREAT-BEC-001', 'brewline_equipment_BE-4289.pdf', 'bluebell_bank_update.eml', '12-39-99', '12-35-10']) match(spec + readme, new RegExp(id.replace(/[.-]/g, '\\$&')), `${id} in SPEC/README`);
  const prc = alerts.filter((a) => a.category === 'price_variance');
  // BCI-5512 raises two alerts (VAT rate, PDF vs Peppol total) for the same £720, so count each invoice once.
  const perInvoice = new Map<string, bigint>();
  for (const a of prc) perInvoice.set(a.target_ref, [perInvoice.get(a.target_ref) ?? 0n, pence(a.amount_gbp)].reduce((m, v) => (v > m ? v : m)));
  const overcharge = [...perInvoice.values()].reduce((s, v) => s + v, 0n);
  if (overcharge !== pence(match(readme, /flags \*\*£([\d,]+\.\d\d)\*\* in Pressmark\/Bluebell overcharges/, 'README £ overcharges')[1].replace(/,/g, ''))) throw new Error('price-variance total != README');
  const SEV: Record<string, number> = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };
  const amt = (v: unknown) => (v == null || !/^-?\d+(\.\d+)?$/.test(String(v)) ? null : gbp(String(v)));
  const shield = ds({
    key: 'trust_shield_threats', title: 'Trust Shield: threats caught before anything is paid or booked', unit: 'GBP',
    units: { 'Severity (4 = critical)': 'level', 'Held from auto-approval': 'flag' },
    source: `CloseOS trust_shield.all_alerts() in ${ENGINE}; ${inj.id} ${packPath(inj.source_file)} (${inj.category}, ${inj.status}); ${bec.id} ${packPath(bec.source_file)} claims ${cl.sort_code} / ${cl.account} from ${cl.sender_domain} vs Peppol UBL ${packPath(vf.source_file)} ${vf.sort_code} / ${vf.account} (${vf.sender_domain}), ${bec.status}; price lists ${packPath('clients/larkhall/price-lists/')}`,
    seriesSources: {
      'Amount at risk': `${ENGINE}: alert amount_gbp (BEC = BCI-5549 payment; price findings = gross overcharge; BCI-5512's two alerts are the same £720, so the invoice total is £${num(overcharge).toFixed(2)} as in ${README})`,
      'Billed / claimed': `${ENGINE}: price-variance comparison.claimed (${prc.map((a) => packPath(a.source_file)).filter((v, i, a) => a.indexOf(v) === i).join(', ')})`,
      'Agreed / verified': `${ENGINE}: price-variance comparison.verified (supplier price list or Peppol e-invoice)`,
      'Severity (4 = critical)': `${ENGINE}: alert severity`, 'Held from auto-approval': `${ENGINE}: alert status quarantined / blocked / review`,
    },
    asOf: periodEnd(S.q3.period_key), x: alerts.map((a) => a.id),
    series: {
      'Amount at risk': alerts.map((a) => amt(a.amount_gbp)),
      'Billed / claimed': alerts.map((a) => (a.category === 'price_variance' ? amt(a.comparison?.claimed) : null)),
      'Agreed / verified': alerts.map((a) => (a.category === 'price_variance' ? amt(a.comparison?.verified) : null)),
      'Severity (4 = critical)': alerts.map((a) => must(SEV[a.severity], a.severity)),
      'Held from auto-approval': alerts.map((a) => (['quarantined', 'blocked', 'review'].includes(a.status) ? 1 : 0)),
    },
  });

  // 5. PQC audit seal.
  const P = S.pqc;
  if (P.algorithm !== 'FIPS-204-ML-DSA-65' || P.hash_algorithm !== 'SHA3-256') throw new Error('PQC algorithm changed');
  if (P.tamper_test.signature_error !== 'InvalidSignature' || !P.tamper_test.tamper_detected || P.tamper_test.tampered_amount !== '0.01') throw new Error('1p tamper test did not fail with InvalidSignature');
  if (!P.verify_before_sign_off.valid || !P.verify_after_sign_off.valid) throw new Error('PQC bundle does not verify');
  if (!/^Fiona Keane, ACA/.test(P.sign_off.reviewer)) throw new Error('sign-off reviewer');
  const pqcSeries: Record<string, number> = {
    'ML-DSA-65 public key': P.verify_before_sign_off.public_key_bytes,
    'ML-DSA-65 signature per event': P.verify_before_sign_off.signature_bytes,
    'SHA3-256 digest': Number(P.hash_algorithm.split('-')[1]),
    'Events sealed and verified offline (before sign-off)': P.verify_before_sign_off.verified_events,
    'Automated events signed off by Fiona Keane, ACA': P.sign_off.events_signed,
    'Events sealed and verified offline (after sign-off)': P.verify_after_sign_off.verified_events,
    'Tamper test: amount changed': gbp(P.tamper_test.tampered_amount) - gbp(P.tamper_test.original_amount),
    'Tamper test: SHA3-256 chain broken': P.tamper_test.sha3_chain_broken ? 1 : 0,
    'Tamper test: ML-DSA-65 InvalidSignature': P.tamper_test.signature_invalid ? 1 : 0,
    'Tampered bundle still valid': 0,
  };
  const pqc = ds({
    key: 'pqc_audit_metrics', title: 'Audit seal: NIST FIPS 204 ML-DSA-65 + SHA3-256, partner sign-off, 1p tamper test', unit: '',
    units: {
      'ML-DSA-65 public key': 'bytes', 'ML-DSA-65 signature per event': 'bytes', 'SHA3-256 digest': 'bits',
      'Events sealed and verified offline (before sign-off)': 'events', 'Automated events signed off by Fiona Keane, ACA': 'events',
      'Events sealed and verified offline (after sign-off)': 'events', 'Tamper test: amount changed': 'GBP',
      'Tamper test: SHA3-256 chain broken': 'flag', 'Tamper test: ML-DSA-65 InvalidSignature': 'flag', 'Tampered bundle still valid': 'flag',
    },
    source: `${srcPath('backend/security/pqc_mldsa.py')} (${P.format}, ${P.algorithm}, ${P.hash_algorithm}) run in ${ENGINE} on the Q3 close audit log; sign-off "${P.sign_off.reviewer}" (${P.sign_off.rule}, ${P.sign_off.target_id}); tamper test ${P.tamper_test.field} ${P.tamper_test.original_amount} → ${P.tamper_test.tampered_amount}: "${P.tamper_forged_first_failure}"`,
    seriesSources: { 'Tampered bundle still valid': `${ENGINE}: tamper_test() re-signed with a forged hash still fails with ${P.tamper_test.signature_error}` },
    asOf: '2026-12-05', x: ['value'], series: Object.fromEntries(Object.entries(pqcSeries).map(([k, v]) => [k, [v]])),
  });

  // 6a. Pocket FD profit-to-cash bridge (waterfall).
  const B = S.pocket_fd.profit_to_cash;
  const items = B.bridge_items as any[];
  const end = items.reduce((s, b) => s + pence(b.amount_gbp), pence(B.operating_profit_gbp));
  if (end !== pence(B.bank_net_change_gbp)) throw new Error(`bridge does not close: ${end} vs ${B.bank_net_change_gbp}`);
  if (pence(B.opening_bank_gbp) + pence(B.bank_net_change_gbp) !== pence(B.closing_bank_gbp)) throw new Error('bank roll-forward');
  match(spec, /grinder_capex` EK43S £4,800/, 'SPEC.md grinder_capex');
  let run = pence(B.operating_profit_gbp);
  const cum = [num(run), ...items.map((b) => num((run += pence(b.amount_gbp)))), num(end)];
  const bridge = ds({
    key: 'pocket_fd_bridge', title: 'Pocket FD: Q3 operating profit to bank cash movement', unit: 'GBP',
    source: `CloseOS advise_engine.profit_to_cash() in ${ENGINE}; ${B.operating_profit_basis}; Thameside bank opening £${B.opening_bank_gbp} → closing £${B.closing_bank_gbp} (${packPath('clients/larkhall/bank/')}); ${SPEC} §2.4`,
    seriesSources: { Movement: `${ENGINE}: profit_to_cash().bridge_items. ${items.map((b) => `${b.label}: ${b.explanation}${b.sources.length ? ` [${b.sources.map(packPath).join(', ')}]` : ''}`).join(' | ')}`, 'Running total': 'operating profit + items so far, integer pence; ends exactly at the bank net change' },
    asOf: periodEnd(S.q3.period_key), x: ['Q3 operating profit', ...items.map((b) => b.label), 'Q3 bank net change'],
    series: { Movement: [gbp(B.operating_profit_gbp), ...items.map((b) => gbp(b.amount_gbp)), gbp(B.bank_net_change_gbp)], 'Running total': cum },
  });

  // 6b. Steamline 12-week cash projection (different x axis, so its own dataset).
  const st = S.pocket_fd.steamline, s60 = st['60'], s30 = st['30'];
  if (s60.verdict !== 'DO_NOT_TAKE' || s60.cash_cliff_week == null) throw new Error('Steamline 60-day verdict changed');
  const steam = ds({
    key: 'pocket_fd_steamline', title: "Steamline wholesale deal: weekly cash at the offered terms vs a counter-offer", unit: 'GBP',
    source: `${packPath(s60.source_file)} via CloseOS advise_engine.simulate_steamline() in ${ENGINE}; opening cash £${s60.opening_cash_gbp} (${s60.opening_cash_source}). 60-day verdict ${s60.verdict}: low £${s60.min_cash_gbp} in week ${s60.min_cash_week}, cash cliff week ${s60.cash_cliff_week}; margin £${s60.unit_economics.margin_per_kg}/kg vs £${s60.unit_economics.price_guide_per_kg}/kg cafe guide. ${s60.recommendation}`,
    seriesSources: { '60-day terms (offer)': `simulate_steamline(payment_terms_days=60): ${s60.verdict}`, '30-day terms (counter-offer)': `simulate_steamline(payment_terms_days=30): ${s30.verdict}, low £${s30.min_cash_gbp}`, 'Safety buffer': 'simulate_steamline().safety_buffer_gbp' },
    asOf: s60.weekly_series[0].week_commencing, x: s60.weekly_series.map((w: any) => w.week_commencing),
    series: {
      '60-day terms (offer)': s60.weekly_series.map((w: any) => gbp(w.closing_balance)),
      '30-day terms (counter-offer)': s30.weekly_series.map((w: any) => gbp(w.closing_balance)),
      'Safety buffer': s60.weekly_series.map(() => gbp(s60.safety_buffer_gbp)),
    },
  });

  // 7. Practice queue.
  const Q = S.practice_queue, lie = Q.lie_detector;
  if (Q.client_count !== 5 || Q.clients.length !== 5) throw new Error('expected 5 practice clients');
  if (lie.amount !== '3000.00' || lie.client_slug !== 'jordan-lee') throw new Error('Jordan Lee lie detector changed');
  const RISK: Record<string, number> = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };
  const queue = ds({
    key: 'practice_queue', title: "Fiona's Monday queue: all 5 Keane & Keith clients", unit: '',
    units: { 'Days to next deadline': 'days', 'Open decisions': 'items', 'Risk (4 = critical)': 'level', 'Bank net movement': 'GBP', 'Lie-detector discrepancy': 'GBP' },
    source: `CloseOS practice_triage.get_practice_queue(as_of=${Q.as_of}) in ${ENGINE}; deadlines ${packPath('firm/deadlines-tracker.xlsx')}; ${Q.open_decisions_total} open decisions. ${lie.flag_id}: ${lie.summary} Evidence: ${lie.evidence.map((e: any) => `${e.role} ${packPath(e.source_file)} (${e.classification})`).join('; ')}`,
    seriesSources: {
      'Days to next deadline': Q.clients.map((c: any) => `${c.client_name}: ${c.filing_type}, due ${c.next_deadline}, ${c.deadline_status}, owner ${c.deadline_owner} [${packPath(c.deadline_source.source_file)} row ${c.deadline_source.source_row}]`).join(' | '),
      'Risk (4 = critical)': Q.clients.map((c: any) => `${c.client_name} ${c.risk_level}: ${c.headline}`).join(' | '),
      'Open decisions': `${ENGINE}: practice queue open_decisions_count (total ${Q.open_decisions_total})`,
      'Bank net movement': `${ENGINE}: practice queue bank.net per client`,
      'Lie-detector discrepancy': `${lie.flag_id}, bank line ${lie.bank_line.id} ${packPath(lie.bank_line.source_file)} row ${lie.bank_line.source_row}; reviewer ${lie.reviewer}`,
    },
    asOf: Q.as_of, x: Q.clients.map((c: any) => c.client_name),
    series: {
      'Days to next deadline': Q.clients.map((c: any) => c.days_to_deadline),
      'Open decisions': Q.clients.map((c: any) => c.open_decisions_count),
      'Risk (4 = critical)': Q.clients.map((c: any) => must(RISK[c.risk_level], c.risk_level)),
      'Bank net movement': Q.clients.map((c: any) => (c.bank_net_gbp == null ? null : gbp(c.bank_net_gbp))),
      'Lie-detector discrepancy': Q.clients.map((c: any) => (c.client_slug === lie.client_slug ? gbp(lie.amount) : null)),
    },
  });

  // 8. Engineering proof (PROGRESS.md, README.md, SPEC.md, source tree, pytest collection).
  const passed582 = Number(match(progress, /\*\*W6\*\*[^\n]*\*\*(\d+) passed\*\*/, 'PROGRESS.md W6 "N passed"')[1]);
  const later = match(progress, /\*\*(\d+) passed, (\d+) failed\*\* across (\d+) test suites/, 'PROGRESS.md N passed across suites');
  const waves = [...progress.matchAll(/^\| \*\*W(\d)\*\* \| (\d\d):(\d\d)–(\d\d):(\d\d) \|/gm)];
  const mins = (h: string, m: string) => Number(h) * 60 + Number(m);
  const agents = Number(match(progress, /All (\d) Agents/, 'PROGRESS.md "All N Agents"')[1]);
  const route = match(readme, /\*\*Route:\*\* `Close \(Level (\d)\) \+ Chase \(Level (\d)→(\d)\) \+ Advise \(Level (\d)\)`/, 'README.md route');
  const side = [...match(spec, /\*\*Side Challenges\*\*: (.*)/, 'SPEC.md side challenges')[1].matchAll(/`([^`]+)` \(/g)].map((m) => m[1]);
  const links = Number(match(readme, /(\d+) internal PDF `\/Link` annotations/, 'README PDF links')[1]);
  const pages = Number(match(readme, /(\d+)-page clickable PDF guide/, 'README PDF pages')[1]);
  const iosDir = path.join(SRC, 'ios/CloseOSCompanion/Sources');
  const swift = fs.readdirSync(iosDir).filter((f) => f.endsWith('.swift'));
  const integ = fs.readdirSync(path.join(SRC, 'backend/integrations')).filter((f) => /^(elevenlabs|n8n)_client\.py$/.test(f));
  const T = S.tests;
  const V = readJson('app/scripts/alfrd-test-verification.json');
  if (V.passed !== passed582 || V.collected !== passed582 || V.failed !== 0) throw new Error(`re-run ${V.passed}/${V.collected} does not confirm PROGRESS.md ${passed582} passed`);
  if (T.collected !== Number(later[1]) + Number(later[2]) || T.suites.length !== Number(later[3])) throw new Error(`pytest collection ${T.collected}/${T.suites.length} != PROGRESS.md ${later[1]}/${later[3]}`);
  const eng: [string, number | null, string, string, boolean?][] = [
    ['Tests passing at submission (W6)', passed582, 'tests', `${PROGRESS} W6 row ("${passed582} passed"); confirmed by re-running ${V.repo}@${V.commit} "${V.commitSubject}"`],
    ['Tests collected at submission (W6)', V.collected, 'tests', `Re-run at ${V.repo}@${V.commit} (${V.date}): ${V.passed} passed, ${V.failed} failed of ${V.collected} [app/scripts/alfrd-test-verification.json]`],
    ['Tests failing at submission (W6)', V.failed, 'tests', `Re-run at ${V.repo}@${V.commit} (${V.date}) [app/scripts/alfrd-test-verification.json]`],
    ['Tests in current source snapshot', T.collected, 'tests', `${T.command}; ${PROGRESS} verification: "${later[1]} passed, ${later[2]} failed across ${later[3]} test suites" (after audit commit 57f6a84)`],
    ['Test suites', T.suites.length, 'suites', `${T.suites.join(', ')}`],
    ['Merge conflicts', null, 'conflicts', 'No source file in sources/alfrd-hackathon records a merge-conflict count; needs a primary source before it is spoken', false],
    ['Agents in the build waves', agents, 'agents', `${PROGRESS} ("All ${agents} Agents": Antigravity, Claude Code, Codex CLI, Devin Max)`],
    ['Build waves (W0–W6)', waves.length, 'waves', `${PROGRESS} wave ledger rows W${waves[0][1]}–W${waves.at(-1)![1]}`],
    ['Build time W0 start to W6 end', mins(waves.at(-1)![4], waves.at(-1)![5]) - mins(waves[0][2], waves[0][3]), 'minutes', `${PROGRESS} wave ledger ${waves[0][2]}:${waves[0][3]}–${waves.at(-1)![4]}:${waves.at(-1)![5]}`],
    ['Close coverage level', Number(route[1]), 'level', `${README} route line`],
    ['Chase coverage level (from)', Number(route[2]), 'level', `${README} route line`],
    ['Chase coverage level (to)', Number(route[3]), 'level', `${README} route line`],
    ['Advise coverage level', Number(route[4]), 'level', `${README} route line`],
    ['Side challenges entered', side.length, 'challenges', `${SPEC} §1: ${side.join(', ')}`],
    ['Side quests proven live (Trust Shield threats)', alerts.length, 'threats', `${SPEC} §2.3 "Side Quests Proven Live"; ${ENGINE}: trust_shield.all_alerts()`],
    ['ElevenLabs + n8n client adapters', integ.length, 'modules', `${srcPath('backend/integrations/')}: ${integ.join(', ')}`],
    ['iOS companion Swift source files', swift.length, 'files', `${srcPath('ios/CloseOSCompanion/Sources/')}`],
    ['iOS companion screens', swift.filter((f) => f.endsWith('View.swift')).length, 'screens', `${srcPath('ios/CloseOSCompanion/Sources/')}*View.swift: ${swift.filter((f) => f.endsWith('View.swift')).join(', ')}`],
    ['Interactive PDF guide pages', pages, 'pages', `${README} (docs/CloseOS-Interactive-Guide.pdf)`],
    ['Interactive PDF guide internal links', links, 'links', `${README} (docs/CloseOS-Interactive-Guide.pdf)`],
  ];
  const engineering = ds({
    key: 'engineering_proof', title: 'Engineering proof: tests, waves, route coverage and side challenges', unit: '',
    units: Object.fromEntries(eng.map(([k, , u]) => [k, u])),
    source: `${PROGRESS}, ${README}, ${SPEC}, ${srcPath('tests/')} (pytest collection) and the ${srcPath('ios/')} / ${srcPath('backend/integrations/')} source tree`,
    seriesSources: Object.fromEntries(eng.map(([k, , , s]) => [k, s])),
    seriesVerified: Object.fromEntries(eng.filter((e) => e[4] === false).map(([k]) => [k, false])),
    asOf: '2026-12-05', x: ['value'], series: Object.fromEntries(eng.map(([k, v]) => [k, [v]])),
  });

  return [q2, q3, thisWeek, shield, pqc, bridge, steam, queue, engineering];
}

export const serialize = (d: Dataset) => JSON.stringify(d, null, 2) + '\n';

if (isMain(import.meta.url)) {
  if (process.argv.includes('--refresh')) refreshSnapshot();
  fs.mkdirSync(CLEAN, { recursive: true });
  for (const d of buildAll()) {
    fs.writeFileSync(path.join(CLEAN, `${d.key}.json`), serialize(d));
    console.log(`data/clean/${d.key}.json  ${d.x.length} x · ${Object.keys(d.series).length} series · asOf ${d.asOf}`);
  }
}
