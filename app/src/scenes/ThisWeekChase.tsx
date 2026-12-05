import type { CSSProperties } from 'react';
import { Figures } from '../Figures.tsx';
import type { SceneProps } from './index.tsx';
import { rng } from './util.ts';
import './this-week-chase.css';

/**
 * this-week-chase: what the client sent this week (1–4 Dec) flows into CloseOS and clears exceptions on its own —
 * the Connections hand-off, re-cut as inputs → triage → ledger.
 *   1 — Maya's WhatsApp voice note arrives (a live waveform, its file name); the £300.00 ATM withdrawal is reclassified
 *       as the market-stall cash float at 0% VAT: CLEARED
 *   2 — two receipt photos arrive (Vauxhall Packaging Co £68.40, London Barista Supply £126.00); two card receipts
 *       clear and Box 4 input VAT is recalculated: CLEARED
 *   3 — what is still open (the £84.00 LONDON DIRECT ONLINE line and three card receipts) folds into one WhatsApp
 *       follow-up for Maya instead of four separate chases
 * Figures from SPEC.md §2.2 and the this-week pack.
 */
const OPUS = '00000008-AUDIO-2026-12-02-07-41-00.opus';
const RECEIPTS = [
  { who: 'Vauxhall Packaging Co', amount: '£68.40' },
  { who: 'London Barista Supply', amount: '£126.00' },
];

function Wave({ live }: { live: boolean }) {
  const rand = rng(802);
  return (
    <span className={`tw-wave${live ? ' live' : ''}`}>
      {Array.from({ length: 28 }, (_, i) => (
        <i key={i} style={{ '--h': `${18 + rand() * 82}%`, '--i': i } as CSSProperties} />
      ))}
    </span>
  );
}

function Outcome({ text, tag, d, motion, tone = 'ok' }: { text: string; tag: string; d: number; motion: boolean; tone?: 'ok' | 'warn' }) {
  return (
    <li className={`tw-out co-in t-${tone}`} style={{ '--d': `${d}s` } as CSSProperties}>
      <span className="tw-out-text"><Figures text={text} at={d} motion={motion} /></span>
      <span className={`co-tag ${tone}`}>{tag}</span>
    </li>
  );
}

export function ThisWeekChase({ stage, motion }: SceneProps) {
  return (
    <div className={`co tw s${Math.min(stage, 3)}`}>
      <header className="co-head co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <span>This week · 1–4 Dec · Larkhall</span>
        <span className="co-tag mute">Multimodal triage</span>
      </header>

      <div className="tw-inputs">
        {stage >= 1 && (
          <div className="tw-in tw-voice co-in" style={{ '--d': '0.15s' } as CSSProperties}>
            <span className="co-label">WhatsApp voice note · Maya Patel</span>
            <Wave live={stage === 1} />
            <span className="tw-file co-mono">{OPUS}</span>
          </div>
        )}
        {stage >= 2 &&
          RECEIPTS.map((r, i) => (
            <div key={r.who} className="tw-in tw-photo co-in" style={{ '--d': `${0.15 + i * 0.3}s` } as CSSProperties}>
              <span className="tw-snap"><i /><i /><i /><b className="co-mono">{r.amount}</b></span>
              <span className="tw-who">{r.who}</span>
              <span className="co-label">Receipt photo</span>
            </div>
          ))}
      </div>

      {stage >= 1 && (
        <div className="tw-flow co-fade" style={{ '--d': '0.6s' } as CSSProperties}>
          <span className="tw-flow-line" />
          <span className="tw-flow-node">CloseOS reads, matches and reclassifies</span>
          <span className="tw-flow-line" />
        </div>
      )}

      <ul className="tw-outs">
        {stage >= 1 && <Outcome text="£300.00 ATM withdrawal → market stall cash float, 0% VAT" tag="Cleared" d={1.1} motion={motion} />}
        {stage >= 2 && <Outcome text="2 of 5 missing card receipts matched" tag="Cleared" d={1.1} motion={motion} />}
        {stage >= 2 && <Outcome text="Box 4 input VAT recalculated" tag="Updated" d={1.5} motion={motion} />}
      </ul>

      {stage >= 3 && (
        <div className="tw-chase">
          <div className="tw-open co-in" style={{ '--d': '0.2s' } as CSSProperties}>
            <span className="co-tag warn">Still open</span>
            <span className="tw-open-items co-mono">£84.00 LONDON DIRECT ONLINE · 3 card receipts</span>
          </div>
          <div className="tw-bubble co-in" style={{ '--d': '1.1s' } as CSSProperties}>
            <span className="co-label">Drafted · one WhatsApp to Maya</span>
            <p>Hi Maya, just four things left for Q3: what the £84.00 LONDON DIRECT ONLINE payment was for, and photos of three card receipts.</p>
            <span className="tw-bubble-meta co-mono">Draft · 1 message, not 4</span>
          </div>
        </div>
      )}
    </div>
  );
}
