import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { BRIDGE, BRIDGE_KEY, gbp, pence, STEAMLINE, STEAMLINE_KEY, val } from './closeos-data.ts';
import './pocket-fd.css';

/**
 * pocket-fd: "Sales are up, why is cash down?" answered as a profit-to-cash waterfall (the BridgeStack build, turned on
 * its side so every label reads), then the Steamline wholesale deal run forward twelve weeks.
 *   1 — Q3 operating profit lands as one emerald bar
 *   2 — the cash drains cascade off it, biggest first: suppliers paid down, cafés paying later, the grinder, VAT…
 *   3 — it lands on the bank's net change, exactly; "profit + items = bank change" is checked here, in pence
 *   4 — Steamline, 60-day terms: the weekly cash line runs off a cliff below zero; the 30-day counter-offer draws
 *       over it and stays above the line
 * Every amount is read from data/clean (closeos_profit_to_cash, closeos_steamline) or the engine's verified output.
 */
type Bar = { label: string; amount: number; kind: 'profit' | 'drain' | 'gain' | 'bank' };

/** Bridge rows: the six biggest items on their own, loan capital + interest as one, the rest as "other". */
function bridgeRows(datasets: SceneProps['datasets']): { rows: Bar[]; profit: number; bank: number; exact: boolean } {
  const profit = val(datasets, BRIDGE_KEY, 'amount', 'operating_profit', BRIDGE.operatingProfit);
  const bank = val(datasets, BRIDGE_KEY, 'amount', 'bank_net_change', BRIDGE.bankNetChange);
  const items = BRIDGE.items.map((it) => ({ ...it, amount: val(datasets, BRIDGE_KEY, 'amount', it.key, it.amount) }));
  const get = (k: string) => items.find((i) => i.key === k)!.amount;
  const solo = ['payables_change', 'receivables_growth', 'grinder_capex', 'q2_vat_paid', 'annual_insurance', 'fx_impact'];
  const loan = pence(get('loan_capital')) + pence(get('loan_interest'));
  const rest = items.filter((i) => !solo.includes(i.key) && !i.key.startsWith('loan_'));
  const other = rest.reduce((s, i) => s + pence(i.amount), 0);
  const rows: Bar[] = [
    { label: 'Q3 operating profit', amount: profit, kind: 'profit' },
    ...solo.map((k) => ({ label: items.find((i) => i.key === k)!.label, amount: get(k), kind: 'drain' as const })),
    { label: 'Loan capital + interest', amount: loan / 100, kind: 'drain' },
    { label: `Other (${rest.length} items)`, amount: other / 100, kind: other >= 0 ? 'gain' : 'drain' },
  ];
  rows.sort((a, b) => (a.kind === 'profit' ? -1 : b.kind === 'profit' ? 1 : a.amount - b.amount));
  const exact = pence(profit) + items.reduce((s, i) => s + pence(i.amount), 0) === pence(bank);
  return { rows: [...rows, { label: 'Bank net change, Q3', amount: bank, kind: 'bank' }], profit, bank, exact };
}

const short = (v: number) => gbp(v, 0);

export function PocketFd({ stage, datasets }: SceneProps) {
  const { rows, profit, exact } = bridgeRows(datasets);
  // Waterfall geometry (viewBox 800 × 1000). Money axis runs left→right between the lowest and highest running total.
  const running: number[] = [];
  let acc = 0;
  for (const r of rows) {
    if (r.kind === 'profit') acc = r.amount;
    else if (r.kind !== 'bank') acc += r.amount;
    running.push(acc);
  }
  const lo = Math.min(0, ...running, rows[rows.length - 1].amount);
  const hi = Math.max(profit, ...running);
  const X0 = 300, X1 = 770;
  const x = (v: number) => X0 + ((v - lo) / (hi - lo)) * (X1 - X0);
  const ROW = 38, TOP = 70;
  const showRows = stage >= 3 ? rows.length : stage >= 2 ? rows.length - 1 : stage >= 1 ? 1 : 0;
  const sim = stage >= 4;

  // Steamline: weekly closing balance, 60 vs 30 days.
  const d60 = STEAMLINE.d60.map((v, i) => val(datasets, STEAMLINE_KEY, '60 days', `Week ${i + 1}`, v));
  const d30 = STEAMLINE.d30.map((v, i) => val(datasets, STEAMLINE_KEY, '30 days', `Week ${i + 1}`, v));
  const sLo = Math.min(0, ...d60, ...d30), sHi = Math.max(...d60, ...d30, STEAMLINE.opening);
  const SX0 = 110, SX1 = 760, SY0 = 640, SY1 = 930;
  const sx = (w: number) => SX0 + (w / 12) * (SX1 - SX0);
  const sy = (v: number) => SY1 - ((v - sLo) / (sHi - sLo)) * (SY1 - SY0);
  const line = (vals: number[]) => [`M ${sx(0)} ${sy(STEAMLINE.opening)}`, ...vals.map((v, i) => `L ${sx(i + 1)} ${sy(v)}`)].join(' ');
  const min60 = Math.min(...d60), min30 = Math.min(...d30);
  const cliffWeek = d60.findIndex((v) => v < 0) + 1;

  let prev = 0;
  return (
    <svg className={`pocket-fd s${Math.min(stage, 4)}${sim ? ' sim' : ''}`} viewBox="0 0 800 1000" preserveAspectRatio="xMidYMid meet">
      <g className="pf-water">
        <text className="pf-head" x="0" y="30">Q3 · profit to cash · Larkhall</text>
        {showRows > 0 && <line className="pf-zero" x1={x(0)} x2={x(0)} y1={TOP - 14} y2={TOP + rows.length * ROW} />}
        {rows.slice(0, showRows).map((r, i) => {
          const y = TOP + i * ROW;
          const from = r.kind === 'profit' || r.kind === 'bank' ? 0 : prev;
          const to = r.kind === 'bank' ? r.amount : running[i];
          prev = running[i];
          const left = Math.min(x(from), x(to));
          const w = Math.max(2, Math.abs(x(to) - x(from)));
          const d = r.kind === 'drain' || r.kind === 'gain' ? 0.25 + (i - 1) * 0.22 : 0.3;
          return (
            <g key={r.label} className={`pf-row k-${r.kind}`} style={{ '--d': `${d}s` } as CSSProperties}>
              <text className="pf-label" x="0" y={y + 24}>{r.label}</text>
              <rect className="pf-bar" x={left} y={y + 6} width={w} height={ROW - 12} rx="3" style={{ transformOrigin: `${r.amount < 0 ? left + w : left}px 0` }} />
              <text className="pf-val" x={r.amount < 0 ? left - 8 : left + w + 8} y={y + 24} textAnchor={r.amount < 0 ? 'end' : 'start'}>
                {r.kind === 'profit' ? `+${short(r.amount)}` : r.amount > 0 ? `+${short(r.amount)}` : short(r.amount)}
              </text>
            </g>
          );
        })}
        {stage >= 3 && (
          <g className="pf-check" style={{ '--d': '0.9s' } as CSSProperties}>
            <text x="0" y={TOP + rows.length * ROW + 42}>
              {exact ? '✓ Profit + every item = bank change, to the penny' : 'Bridge does not reconcile: check the data'}
            </text>
            <text className="pf-bank" x="0" y={TOP + rows.length * ROW + 76}>
              Bank {gbp(val(datasets, BRIDGE_KEY, 'amount', 'opening_bank', BRIDGE.openingBank))} → {gbp(val(datasets, BRIDGE_KEY, 'amount', 'closing_bank', BRIDGE.closingBank))}
            </text>
          </g>
        )}
      </g>

      {sim && (
        <g className="pf-sim">
          <text className="pf-head" x="0" y={SY0 - 50}>Steamline · {STEAMLINE.kgPerMonth.toLocaleString('en-GB')} kg/mo · {STEAMLINE.cafes} cafés · decide by {STEAMLINE.deadline}</text>
          <line className="pf-axis" x1={SX0} x2={SX1} y1={sy(0)} y2={sy(0)} />
          <text className="pf-tick" x={SX0 - 10} y={sy(0) + 6} textAnchor="end">£0</text>
          <text className="pf-tick" x={SX0 - 10} y={sy(STEAMLINE.opening) + 6} textAnchor="end">{short(STEAMLINE.opening)}</text>
          {[1, 4, 8, 12].map((w) => <text key={w} className="pf-tick" x={sx(w)} y={SY1 + 34} textAnchor="middle">wk {w}</text>)}
          <rect className="pf-danger" x={SX0} y={sy(0)} width={SX1 - SX0} height={Math.max(0, SY1 - sy(0))} />
          <path className="pf-line d60 co-draw" pathLength={1} d={line(d60)} style={{ '--d': '0.4s' } as CSSProperties} />
          <path className="pf-line d30 co-draw" pathLength={1} d={line(d30)} style={{ '--d': '2.6s' } as CSSProperties} />
          <g className="pf-cliff co-fade" style={{ '--d': '1.5s' } as CSSProperties}>
            <circle cx={sx(cliffWeek)} cy={sy(min60)} r="9" />
            <text x={sx(cliffWeek) - 16} y={sy(min60) + 6} textAnchor="end">60 days: {gbp(min60)} · do not take</text>
          </g>
          <g className="pf-safe co-fade" style={{ '--d': '3.7s' } as CSSProperties}>
            <circle cx={sx(12)} cy={sy(d30[11])} r="8" />
            <text x={sx(12) - 16} y={sy(min30) - 14} textAnchor="end">30 days: low point {gbp(min30)} · counter-offer</text>
          </g>
        </g>
      )}
    </svg>
  );
}
