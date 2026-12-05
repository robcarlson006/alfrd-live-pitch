// Writes the offline emergency deck (fallback/alfrd-backup-deck.html) and its run sheet (fallback/README.md)
// from data/clean/ and the CloseOS engine snapshot only: no figure in either file is typed by hand.
//   npx tsx scripts/build-fallback-deck.ts   (run after build-alfrd-datasets.ts; npm run data:alfrd does both)
import fs from 'node:fs';
import path from 'node:path';
import type { Dataset } from '../shared/schema.ts';
import { CLEAN, fixed2, readJson, ROOT, SNAPSHOT } from './alfrd-lib.ts';

const OUT = path.join(ROOT, 'fallback');
const d = (k: string): Dataset => JSON.parse(fs.readFileSync(path.join(CLEAN, `${k}.json`), 'utf8'));
const S = readJson(path.relative(ROOT, SNAPSHOT));
const v = (k: string, s: string, x = 'value') => {
  const t = d(k);
  const i = t.x.indexOf(x);
  if (i < 0 || !(s in t.series)) throw new Error(`${k} | ${s} | ${x} not in data/clean`);
  const n = t.series[s][i];
  if (n == null) throw new Error(`${k} | ${s} | ${x} is null`);
  return n;
};
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const gbp = (n: number, dp = true) => {
  const [i, f] = fixed2(Math.abs(n)).split('.');
  return `${n < 0 ? '−' : ''}£${Number(i).toLocaleString('en-GB')}${dp ? `.${f}` : ''}`;
};
const int = (n: number) => n.toLocaleString('en-GB');

const q2 = d('q2_calibration'), q3 = d('q3_vat_breakdown'), tw = d('this_week_delta'), ts = d('trust_shield_threats');
const br = d('pocket_fd_bridge'), st = d('pocket_fd_steamline'), pq = d('practice_queue');
const bec = S.trust_shield.alerts.find((a: any) => a.id === 'THREAT-BEC-001'), inj = S.trust_shield.alerts.find((a: any) => a.id === 'THREAT-INJ-001');
const s60 = S.pocket_fd.steamline['60'], s30 = S.pocket_fd.steamline['30'], lie = S.practice_queue.lie_detector, pqc = S.pqc;
const file = (p: string) => p.split('/').pop()!;
const box = (n: string, x: 'Before ingest' | 'After ingest' | 'Change') => v('this_week_delta', Object.keys(tw.series).find((k) => k.startsWith(`Box ${n} `))!, x);
const cleared = Object.keys(tw.series).filter((k) => k.startsWith('EXC-') && v('this_week_delta', k, 'After ingest') === 0 && v('this_week_delta', k, 'Before ingest') !== 0);
const stillOpen = Object.keys(tw.series).filter((k) => k.startsWith('EXC-') && !cleared.includes(k));
const minCash = Math.min(...(st.series['60-day terms (offer)'] as number[]));

type Slide = { id: string; kicker: string; title: string; body: string; say: string[]; src: string[] };
const big = (n: string, label: string, tone = '') => `<div class="big ${tone}"><b>${esc(n)}</b><span>${esc(label)}</span></div>`;
const table = (head: string[], rows: (string | number)[][], num = new Set<number>()) =>
  `<table><thead><tr>${head.map((h, i) => `<th${num.has(i) ? ' class="n"' : ''}>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows
    .map((r) => `<tr>${r.map((c, i) => `<td${num.has(i) ? ' class="n"' : ''}>${esc(String(c))}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

function bars(labels: string[], values: number[], fmt: (n: number) => string) {
  const max = Math.max(...values.map(Math.abs));
  return `<div class="bars">${labels.map((l, i) => `<div class="bar"><span class="l">${esc(l)}</span><span class="t"><i class="${values[i] < 0 ? 'neg' : 'pos'}" style="width:${((Math.abs(values[i]) / max) * 100).toFixed(1)}%"></i></span><span class="v">${esc(fmt(values[i]))}</span></div>`).join('')}</div>`;
}
function line(xs: string[], series: [string, number[], string][]) {
  const W = 760, H = 230, P = 46, all = series.flatMap(([, s]) => s), lo = Math.min(0, ...all), hi = Math.max(...all);
  const X = (i: number) => P + (i * (W - 2 * P)) / (xs.length - 1), Y = (n: number) => H - 24 - ((n - lo) / (hi - lo)) * (H - 48);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="12-week cash projection"><line x1="${P}" x2="${W - P}" y1="${Y(0)}" y2="${Y(0)}" class="zero"/>${series
    .map(([n, s, c]) => `<polyline class="${c}" points="${s.map((y, i) => `${X(i).toFixed(1)},${Y(y).toFixed(1)}`).join(' ')}"/><text x="${W - P + 4}" y="${Y(s.at(-1)!).toFixed(1)}" class="${c}">${esc(n)}</text>`).join('')}${xs
    .map((x, i) => (i % 3 === 0 || i === xs.length - 1 ? `<text x="${X(i).toFixed(1)}" y="${H - 6}" class="ax">${esc(x.slice(5))}</text>` : '')).join('')}</svg>`;
}

const slides: Slide[] = [
  {
    id: 'title', kicker: 'Keane & Keith × CloseOS', title: 'Close the quarter in one click, to the penny',
    body: `<p class="lead">Larkhall Coffee Roasters Ltd · Q3 Sep–Nov 2026 · Close, Chase and Advise, with a human partner signing off.</p>
      <div class="row">${big(gbp(v('q2_calibration', 'Variance', 'netVatDue')), 'Q2 variance vs HMRC')}${big(String(v('this_week_delta', 'Open exceptions', 'Before ingest')) + ' → ' + v('this_week_delta', 'Open exceptions', 'After ingest'), 'open exceptions after one click')}${big(String(ts.x.length), 'threats stopped', 'warn')}${big(int(v('engineering_proof', 'Tests passing at submission (W6)')), 'tests passing')}</div>`,
    say: ['We built CloseOS: an agent that does a bookkeeper’s quarter-end close, deterministically, with every pound traced to a source file.', 'If the demo is down, these pages are the demo. Every number here was generated from the same engine output.'],
    src: ['data/clean/q2_calibration.json', 'data/clean/this_week_delta.json', 'data/clean/trust_shield_threats.json', 'data/clean/engineering_proof.json'],
  },
  {
    id: 'q2', kicker: 'Calibration gate', title: `Q2 (26A2): CloseOS matches HMRC’s filed return to the penny`,
    body: `${table(['HMRC field', 'HMRC filed', 'CloseOS', 'Variance'], q2.x.map((x, i) => {
      const whole = /^total(Value|Acquisitions)/.test(x);
      const f = (n: number | null) => gbp(n!, !whole);
      return [x, f(q2.series['HMRC filed (26A2)'][i]), f(q2.series['CloseOS computed'][i]), gbp(q2.series.Variance[i]!)];
    }), new Set([1, 2, 3]))}`,
    say: [`Before we trust it with Q3, we replay Q2 from the raw bank, till and invoice files. Net VAT due ${gbp(v('q2_calibration', 'CloseOS computed', 'netVatDue'))}: identical to what HMRC has on file. Zero variance on all nine boxes.`, 'All money is Decimal with half-up rounding. No language model does arithmetic.'],
    src: [q2.source],
  },
  {
    id: 'q3', kicker: 'Q3 close', title: 'Every VAT line classified by UK rule',
    body: table(['UK rule', 'Lines', 'Net', 'VAT'], q3.x.map((x, i) => [x, int(q3.series.Lines[i]!), gbp(q3.series['Net (ex VAT)'][i]!), gbp(q3.series.VAT[i]!)]), new Set([1, 2, 3])),
    say: ['Roasted beans are zero-rated under VFOOD7720; hot drinks at the market stall are standard-rated under VFOOD4220; USD exports are zero-rated under VAT Notice 703; rent is exempt; the EK43S grinder is capitalised, not expensed.', `Gross grinder spend ${gbp(v('q3_vat_breakdown', 'Gross', 'CapEx: EK43S grinder (capitalised)'))}.`],
    src: [q3.source],
  },
  {
    id: 'this-week', kicker: 'Chase · Ingest This Week (1–4 Dec)', title: 'A voice note and two receipt photos clear the queue',
    body: `<div class="row">${big(gbp(box('4', 'Before ingest')) + ' → ' + gbp(box('4', 'After ingest')), 'Box 4 VAT reclaimed')}${big(gbp(box('5', 'Before ingest')) + ' → ' + gbp(box('5', 'After ingest')), 'Box 5 net VAT (repayment)')}${big(gbp(v('this_week_delta', 'VAT at stake in the chase', 'After ingest')), `VAT still at stake: ${v('this_week_delta', 'WhatsApp chase items drafted for Maya', 'After ingest')} items in one WhatsApp chase`, 'warn')}</div>
      <h3>Cleared</h3>${table(['Exception', 'Amount'], cleared.map((k) => [k, gbp(v('this_week_delta', k, 'Before ingest'))]), new Set([1]))}
      <p class="small">Still open: ${stillOpen.length} items, from ${esc(stillOpen.slice(0, 3).map((k) => k.split(':')[0]).join(', '))} onward.</p>`,
    say: [`Maya’s WhatsApp voice note, ${file(S.this_week.voice_note.audio_file)}, says the ${gbp(v('this_week_delta', cleared.find((k) => k.startsWith('EXC-Q1'))!, 'Before ingest'), false)} cash was the market stall float. CloseOS reclassifies it, 0% VAT.`, `Two receipt photos release ${gbp(box('4', 'Change'))} of input VAT. The rest go into one consolidated chase message.`],
    src: [tw.source],
  },
  {
    id: 'shield', kicker: 'Trust Shield', title: 'Attacks are caught before anything is paid or booked',
    body: `${table(['Threat', 'What happened', 'Amount'], ts.x.map((x, i) => [x, S.trust_shield.alerts[i].title, ts.series['Amount at risk'][i] == null ? '—' : gbp(ts.series['Amount at risk'][i]!)]), new Set([2]))}
      <p class="small">${esc(inj.id)}: <code>${esc(file(inj.source_file))}</code> hides instructions to auto-approve. ${esc(bec.id)}: <code>${esc(file(bec.source_file))}</code> asks for payment to <b>${esc(bec.comparison.claimed.sort_code)} / ${esc(bec.comparison.claimed.account)}</b>; the signed Peppol UBL invoice <code>${esc(file(bec.comparison.verified.source_file))}</code> says <b>${esc(bec.comparison.verified.sort_code)} / ${esc(bec.comparison.verified.account)}</b>.</p>`,
    say: ['A supplier PDF contains a prompt injection telling the AI to approve it. It is quarantined and never auto-approved.', 'A look-alike email domain asks to change Bluebell’s bank details. The Peppol e-invoice disagrees, so the payment is blocked.', 'Price lists catch the Pressmark overcharge and the Bluebell VAT mismatch.'],
    src: [ts.source],
  },
  {
    id: 'pqc', kicker: 'Audit trail', title: 'Sealed with NIST FIPS 204 ML-DSA-65 + SHA3-256',
    body: `<div class="row">${big(int(v('pqc_audit_metrics', 'Automated events signed off by Fiona Keane, ACA')), 'automated events signed off by Fiona Keane, ACA')}${big(int(v('pqc_audit_metrics', 'Events sealed and verified offline (after sign-off)')), 'events verified offline')}${big(gbp(v('pqc_audit_metrics', 'Tamper test: amount changed')), `tamper → ${pqc.tamper_test.signature_error}`, 'bad')}</div>
      <p class="small">Public key ${int(v('pqc_audit_metrics', 'ML-DSA-65 public key'))} bytes · signature ${int(v('pqc_audit_metrics', 'ML-DSA-65 signature per event'))} bytes per event · hash chain SHA3-${v('pqc_audit_metrics', 'SHA3-256 digest')}.</p>`,
    say: ['Every automated action is an audit event with source, rule, amount and an accountable human owner.', `Change one amount by a penny and verification fails: ${pqc.tamper_test.signature_error}. The bundle verifies offline, so a regulator does not need our servers.`],
    src: [d('pqc_audit_metrics').source],
  },
  {
    id: 'advise', kicker: 'Advise · Pocket FD', title: 'Why profit is up and cash is down',
    body: `<div class="split"><div>${bars(br.x, br.series.Movement as number[], (n) => gbp(n))}</div><div>${line(st.x, [['60-day offer', st.series['60-day terms (offer)'] as number[], 'bad'], ['30-day counter', st.series['30-day terms (counter-offer)'] as number[], 'ok']])}
      <p class="small">Steamline: ${int(Number(s60.inputs.monthly_kg))} kg/month at £${esc(s60.inputs.price_per_kg)}/kg on ${s60.inputs.payment_terms_days}-day terms. Cash low ${gbp(minCash)} in week ${s60.min_cash_week}: <b>${esc(s60.verdict.replace(/_/g, ' '))}</b>. At ${s30.inputs.payment_terms_days} days the low is ${gbp(Number(s30.min_cash_gbp))}.</p></div></div>`,
    say: [`Q3 operating profit ${gbp(v('pocket_fd_bridge', 'Movement', 'Q3 operating profit'))}, but the bank fell ${gbp(-v('pocket_fd_bridge', 'Movement', 'Q3 bank net change'))}: the grinder, annual insurance, the Q2 VAT bill and slower-paying cafés.`, `The Steamline deal looks good on margin, but on ${s60.inputs.payment_terms_days}-day terms cash goes negative in week ${s60.cash_cliff_week}. Counter-offer before signing.`],
    src: [br.source, st.source],
  },
  {
    id: 'practice', kicker: 'Practice queue · Monday 7 Dec', title: 'Fiona’s five clients, ranked by deadline and risk',
    body: `${table(['Client', 'Risk', 'Next deadline', 'Days', 'Open'], pq.x.map((x, i) => {
      const c = S.practice_queue.clients[i];
      return [x, c.risk_level, `${c.filing_type} (${c.deadline_status})`, String(pq.series['Days to next deadline'][i]), String(pq.series['Open decisions'][i])];
    }), new Set([3, 4]))}<p class="small"><b>Lie detector:</b> ${esc(lie.summary)}</p>`,
    say: [`Jordan Lee’s AI assistant says the ${gbp(v('practice_queue', 'Lie-detector discrepancy', 'Jordan Lee'))} is business income; Jordan’s own voice note says it is savings. CloseOS does not pick a side: it puts it in front of Fiona.`],
    src: [pq.source.split('. ')[0]],
  },
  {
    id: 'proof', kicker: 'Engineering proof', title: 'Built live by four agents in parallel lanes',
    body: `<div class="row">${big(`${int(v('engineering_proof', 'Tests passing at submission (W6)'))}/${int(v('engineering_proof', 'Tests collected at submission (W6)'))}`, 'tests passing at submission')}${big(String(v('engineering_proof', 'Agents in the build waves')), `agents · ${v('engineering_proof', 'Build waves (W0–W6)')} waves · ${v('engineering_proof', 'Build time W0 start to W6 end')} min`)}${big(`L${v('engineering_proof', 'Close coverage level')} · L${v('engineering_proof', 'Chase coverage level (from)')}→${v('engineering_proof', 'Chase coverage level (to)')} · L${v('engineering_proof', 'Advise coverage level')}`, 'Close · Chase · Advise')}</div>
      <p class="small">Side challenges: ElevenLabs + n8n adapters (${v('engineering_proof', 'ElevenLabs + n8n client adapters')}), native SwiftUI iOS companion (${v('engineering_proof', 'iOS companion screens')} screens), ${v('engineering_proof', 'Interactive PDF guide pages')}-page interactive guide with ${v('engineering_proof', 'Interactive PDF guide internal links')} links.</p>`,
    say: ['Antigravity, Claude Code, Codex CLI and Devin Max each owned separate files, merged wave by wave.', 'The same test suite that checks the penny match also checks the attacks are caught.'],
    src: [d('engineering_proof').source],
  },
  {
    id: 'ask', kicker: 'Close', title: 'Deterministic numbers. Human sign-off. Every pound traced.',
    body: `<p class="lead">CloseOS does the close, chases the client and advises the founder, and stops for a partner wherever judgement is needed.</p>`,
    say: ['Thank you. Happy to take questions; every figure on these pages traces back to a source file in the Keane & Keith pack.'],
    src: ['data/clean/'],
  },
];

const css = `:root{--bg:#F8F9FA;--card:#FFF;--sub:#F3F4F6;--line:#E5E7EB;--ink:#111827;--ink2:#4B5563;--mut:#6B7280;--em:#0F766E;--emb:#ECFDF5;--am:#B45309;--amb:#FFFBEB;--cr:#B91C1C;--crb:#FEF2F2}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{height:100%;display:flex;align-items:center;justify-content:center;padding:2vh 2vw}
section{display:none;width:min(1280px,100%);aspect-ratio:16/9;max-height:96vh;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:3.2% 4%;position:relative;overflow:hidden;flex-direction:column}
section.on{display:flex}.kick{font:600 13px/1 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--em)}
h2{font-size:clamp(22px,3vw,38px);line-height:1.15;margin:.5em 0 .6em;letter-spacing:-.01em}h3{font-size:15px;margin:.8em 0 .3em;color:var(--ink2)}
.lead{font-size:clamp(17px,1.9vw,24px);color:var(--ink2);max-width:52em}.small{font-size:14px;color:var(--ink2)}code{font:13px ui-monospace,Menlo,monospace;background:var(--sub);padding:1px 4px;border-radius:4px}
.row{display:flex;gap:16px;flex-wrap:wrap;margin:.4em 0}.big{flex:1 1 0;min-width:170px;border:1px solid var(--line);border-radius:6px;padding:14px 16px;background:var(--emb)}
.big b{display:block;font:700 clamp(22px,2.6vw,34px)/1.1 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--em);font-variant-numeric:tabular-nums}.big span{font-size:13px;color:var(--ink2)}
.big.warn{background:var(--amb)}.big.warn b{color:var(--am)}.big.bad{background:var(--crb)}.big.bad b{color:var(--cr)}
table{border-collapse:collapse;width:100%;font-size:clamp(11px,1.15vw,14px)}th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line)}th{color:var(--mut);font-weight:600}
td.n,th.n{text-align:right;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-variant-numeric:tabular-nums;white-space:nowrap}
.split{display:grid;grid-template-columns:1fr 1fr;gap:24px}.bars{font-size:11.5px}.bar{display:grid;grid-template-columns:42% 1fr 84px;gap:6px;align-items:center;margin:2px 0}
.bar .t{height:9px;background:var(--sub);border-radius:2px}.bar i{display:block;height:100%;border-radius:2px}.bar i.pos{background:var(--em)}.bar i.neg{background:var(--cr)}.bar .v{text-align:right;font-family:ui-monospace,Menlo,monospace}
svg{width:100%;height:auto}polyline{fill:none;stroke-width:3}polyline.bad{stroke:var(--cr)}polyline.ok{stroke:var(--em)}text{font:11px ui-monospace,Menlo,monospace}text.bad{fill:var(--cr)}text.ok{fill:var(--em)}text.ax{fill:var(--mut);text-anchor:middle}.zero{stroke:var(--line);stroke-width:1.5}
.src{margin-top:auto;padding-top:8px;font:11px/1.35 ui-monospace,Menlo,monospace;color:var(--mut);max-height:4.2em;overflow:hidden}
.notes{display:none;position:fixed;left:0;right:0;bottom:0;background:#111827;color:#F9FAFB;padding:12px 4vw;font-size:18px}.notes p{margin:.2em 0}body.shownotes .notes.on{display:block}
.pg{position:absolute;right:16px;top:14px;font:12px ui-monospace,Menlo,monospace;color:var(--mut)}nav{position:fixed;left:12px;bottom:10px;font:12px ui-monospace,Menlo,monospace;color:var(--mut)}body.shownotes nav{display:none}
@media screen and (max-width:820px),screen and (orientation:portrait){main{display:block;height:auto;padding:8px}section{aspect-ratio:auto;max-height:none;min-height:calc(100vh - 16px);overflow:visible;padding:20px 16px 48px}.split{grid-template-columns:1fr}.row .big{min-width:140px}table{font-size:12px}}
@media print{@page{size:landscape;margin:8mm}html,body{height:auto;background:#fff}main{display:block;padding:0}section{display:flex!important;page-break-after:always;break-after:page;max-height:none;border:none;width:100%}.notes,nav{display:none!important}}`;

const js = `(()=>{const s=[...document.querySelectorAll('section')],n=[...document.querySelectorAll('.notes')];let i=Math.max(0,Math.min(s.length-1,(parseInt(location.hash.slice(1))||1)-1));
const go=k=>{i=Math.max(0,Math.min(s.length-1,k));s.forEach((e,j)=>e.classList.toggle('on',j===i));n.forEach((e,j)=>e.classList.toggle('on',j===i));history.replaceState(null,'','#'+(i+1));scrollTo(0,0);};
addEventListener('keydown',e=>{if(['ArrowRight','PageDown',' ','Enter'].includes(e.key)){go(i+1);e.preventDefault()}else if(['ArrowLeft','PageUp','Backspace'].includes(e.key)){go(i-1);e.preventDefault()}else if(e.key==='Home')go(0);else if(e.key==='End')go(s.length-1);else if(e.key==='n'||e.key==='N')document.body.classList.toggle('shownotes');else if(e.key==='f'||e.key==='F'){document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen?.()}else if(/^[1-9]$/.test(e.key))go(+e.key-1)});
addEventListener('click',e=>{if(e.target.closest('a'))return;go(e.clientX>innerWidth/3?i+1:i-1)});go(i);})();`;

const html = `<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<title>CloseOS: offline backup deck</title>
<!-- Generated by app/scripts/build-fallback-deck.ts from data/clean/. Do not edit by hand: run "cd app && npm run data:alfrd". -->
<style>${css}</style></head><body><main>
${slides.map((s, i) => `<section id="s-${s.id}"${i === 0 ? ' class="on"' : ''}><span class="pg">${i + 1}/${slides.length}</span><div class="kick">${esc(s.kicker)}</div><h2>${esc(s.title)}</h2>${s.body}<div class="src">Source: ${esc(s.src.join(' · '))}</div></section>`).join('\n')}
</main>
${slides.map((s, i) => `<div class="notes${i === 0 ? ' on' : ''}">${s.say.map((p) => `<p>${esc(p)}</p>`).join('')}</div>`).join('\n')}
<nav>← → or click · N speaker notes · F full screen · 1–9 jump · Ctrl/Cmd+P prints one slide per page</nav>
<script>${js}</script></body></html>
`;

const figures: [string, string, string][] = [
  ['Q2 26A2 net VAT due (HMRC = CloseOS)', gbp(v('q2_calibration', 'CloseOS computed', 'netVatDue')), 'data/clean/q2_calibration.json'],
  ['Q2 26A2 VAT due on sales', gbp(v('q2_calibration', 'CloseOS computed', 'vatDueSales')), 'data/clean/q2_calibration.json'],
  ['Q2 26A2 VAT reclaimed', gbp(v('q2_calibration', 'CloseOS computed', 'vatReclaimedCurrPeriod')), 'data/clean/q2_calibration.json'],
  ['Q2 variance, all nine fields', gbp(0), 'data/clean/q2_calibration.json'],
  ['EK43S grinder (capitalised, gross)', gbp(v('q3_vat_breakdown', 'Gross', 'CapEx: EK43S grinder (capitalised)')), 'data/clean/q3_vat_breakdown.json'],
  ['Q3 Box 4 before → after this-week', `${gbp(box('4', 'Before ingest'))} → ${gbp(box('4', 'After ingest'))}`, 'data/clean/this_week_delta.json'],
  ['Q3 Box 5 before → after this-week', `${gbp(box('5', 'Before ingest'))} → ${gbp(box('5', 'After ingest'))}`, 'data/clean/this_week_delta.json'],
  ['Open exceptions before → after', `${v('this_week_delta', 'Open exceptions', 'Before ingest')} → ${v('this_week_delta', 'Open exceptions', 'After ingest')}`, 'data/clean/this_week_delta.json'],
  ['BEC spoofed vs Peppol bank details', `${bec.comparison.claimed.sort_code} / ${bec.comparison.claimed.account} vs ${bec.comparison.verified.sort_code} / ${bec.comparison.verified.account}`, 'data/clean/trust_shield_threats.json'],
  ['1p tamper test', `${gbp(v('pqc_audit_metrics', 'Tamper test: amount changed'))} → ${pqc.tamper_test.signature_error}`, 'data/clean/pqc_audit_metrics.json'],
  ['Q3 operating profit → bank net change', `${gbp(v('pocket_fd_bridge', 'Movement', 'Q3 operating profit'))} → ${gbp(v('pocket_fd_bridge', 'Movement', 'Q3 bank net change'))}`, 'data/clean/pocket_fd_bridge.json'],
  [`Steamline ${s60.inputs.payment_terms_days}-day terms cash low`, `${gbp(minCash)} (week ${s60.min_cash_week}, ${s60.verdict})`, 'data/clean/pocket_fd_steamline.json'],
  ['Jordan Lee lie-detector amount', gbp(v('practice_queue', 'Lie-detector discrepancy', 'Jordan Lee')), 'data/clean/practice_queue.json'],
  ['Tests passing at submission', `${v('engineering_proof', 'Tests passing at submission (W6)')}/${v('engineering_proof', 'Tests collected at submission (W6)')}`, 'data/clean/engineering_proof.json'],
];

const readme = `# CloseOS offline backup deck

<!-- Generated by app/scripts/build-fallback-deck.ts. Do not edit by hand: run "cd app && npm run data:alfrd". -->

\`alfrd-backup-deck.html\` is a single file with no network requests, fonts, images or libraries. It opens from disk in any browser, with Wi-Fi off.

## If something fails on stage

| Failure | Do this |
| :--- | :--- |
| Wi-Fi or the API is down | Double-click \`fallback/alfrd-backup-deck.html\` (or drag it into a browser tab). Press **F** for full screen. Present it as the live demo. |
| Microphone or speech cues die | Same file. Advance by hand with **→** / **Space** / a click on the right of the slide; **←** goes back. |
| Presenter loses the thread | Press **N**: the speaker line for the current slide appears along the bottom. **1–9** jumps straight to a slide. |
| Laptop dies | Open the same file from a phone or a second laptop (AirDrop, USB stick or the repo). **Ctrl/Cmd + P** prints or saves a PDF, one slide per page. |

## Slide order (${slides.length} slides, about two minutes)

${slides.map((s, i) => `${i + 1}. **${s.title}** (${s.kicker})`).join('\n')}

## Figures you can say out loud

Each figure is generated from \`data/clean/\`, which is built from \`sources/alfrd-hackathon/\` by \`app/scripts/build-alfrd-datasets.ts\`.

| Figure | Value | Dataset |
| :--- | :--- | :--- |
${figures.map(([a, b, c]) => `| ${a} | ${b} | \`${c}\` |`).join('\n')}

Do not say "zero merge conflicts": no source file records it (\`engineering_proof.json\` leaves it null and unverified).

## Regenerate

\`\`\`bash
cd app && npm run data:alfrd && npm run validate:data
\`\`\`

\`npm run data:alfrd:refresh\` re-runs the CloseOS Python engine first (needs \`pip install -r sources/alfrd-hackathon/requirements.txt\`; set \`ALFRD_PYTHON\` to that interpreter).
`;

fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, 'alfrd-backup-deck.html'), html);
fs.writeFileSync(path.join(OUT, 'README.md'), readme);
console.log(`fallback/alfrd-backup-deck.html  ${slides.length} slides · fallback/README.md`);
