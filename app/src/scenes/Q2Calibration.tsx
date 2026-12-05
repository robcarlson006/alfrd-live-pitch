import type { CSSProperties } from 'react';
import { Figures } from '../Figures.tsx';
import type { SceneProps } from './index.tsx';
import { gbp, pence, Q2_BOXES, Q2_KEY, val } from './closeos-data.ts';
import './q2-calibration.css';

/**
 * q2-calibration: CloseOS proves itself on a quarter HMRC already has (Larkhall, period 26A2) — the DcfSummary
 * "assembles as said" dashboard, re-cut as a VAT-return ledger card.
 *   title  — the empty return card: header, column rules, the variance column waiting
 *   1      — Box 1 and Box 4 land: what was filed with HMRC beside what CloseOS computed from the raw files
 *   2      — Box 5, 6 and 7 land the same way
 *   3      — the variance column ticks to 0.00 line by line, then "EXACT MATCH · 0.00p" stamps the card
 * Filed and computed values are read from data/clean (closeos_q2_calibration, x = "filed" / "computed"), falling back
 * to the verified 26A2 return. The variance is computed here in whole pence, never typed.
 */
const FIRST = [1, 4];

function Tick({ d }: { d: number }) {
  return (
    <svg className="co-check" viewBox="0 0 24 24" style={{ '--d': `${d}s` } as CSSProperties}>
      <path d="M5 12.5l4.5 4.5L19 7.5" pathLength={30} />
    </svg>
  );
}

export function Q2Calibration({ stage, motion, datasets }: SceneProps) {
  const rows = Q2_BOXES.filter((b) => (FIRST.includes(b.box) ? stage >= 1 : stage >= 2)).map((b) => {
    const filed = val(datasets, Q2_KEY, b.series, 'filed', b.value);
    const computed = val(datasets, Q2_KEY, b.series, 'computed', b.value);
    return { ...b, filed, computed, variance: (pence(computed) - pence(filed)) / 100 };
  });
  const locked = stage >= 3;
  const exact = rows.length === Q2_BOXES.length && rows.every((r) => r.variance === 0);
  const totalVariance = rows.reduce((s, r) => s + pence(r.variance), 0) / 100;

  return (
    <div className={`co q2${locked ? ' locked' : ''}`}>
      <section className="co-card q2-card co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <header className="co-head">
          <span>HMRC VAT return · period 26A2</span>
          <span className="co-tag mute">Larkhall Coffee Roasters</span>
        </header>
        <div className="q2-grid">
          <span className="q2-h">Box</span>
          <span className="q2-h">Line</span>
          <span className="q2-h r">Filed with HMRC</span>
          <span className="q2-h r">CloseOS</span>
          <span className="q2-h r">Variance</span>
          {rows.map((r, i) => {
            const at = FIRST.includes(r.box) ? 0.4 + i * 0.35 : 0.4 + (i - 2) * 0.35;
            const tickAt = 0.3 + i * 0.32;
            return (
              <div key={r.box} className="q2-row" style={{ '--d': `${at}s` } as CSSProperties}>
                <span className="q2-box co-mono">{r.box}</span>
                <span className="q2-line">{r.label}</span>
                <span className="q2-num r co-mono"><Figures text={gbp(r.filed, r.dp)} at={at} motion={motion} /></span>
                <span className="q2-num r co-mono q2-computed"><Figures text={gbp(r.computed, r.dp)} at={at + 0.25} motion={motion} /></span>
                <span className="q2-var r co-mono">
                  {locked ? (
                    <span className={`q2-var-val co-fade${r.variance === 0 ? ' zero' : ' off'}`} style={{ '--d': `${tickAt}s` } as CSSProperties}>
                      {r.variance === 0 ? <Tick d={tickAt + 0.15} /> : null}
                      {gbp(r.variance)}
                    </span>
                  ) : (
                    <span className="q2-pending" />
                  )}
                </span>
              </div>
            );
          })}
        </div>
        {locked && (
          <footer className="q2-foot co-in" style={{ '--d': '1.9s' } as CSSProperties}>
            <span className="co-label">Σ variance across {rows.length} boxes</span>
            <span className="q2-total co-mono">{gbp(totalVariance)}</span>
          </footer>
        )}
        {locked && exact && (
          <div className="q2-stamp">
            <span className="co-stamp ok" style={{ '--d': '2.3s' } as CSSProperties}>Exact match · 0.00p</span>
          </div>
        )}
      </section>
    </div>
  );
}
