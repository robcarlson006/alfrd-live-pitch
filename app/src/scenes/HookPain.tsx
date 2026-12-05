import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { rng } from './util.ts';
import './hook-pain.css';

/**
 * hook-pain: quarter-end at a small practice, as a desk of documents that never line up.
 *   title  — the client's sources float in, scattered: bank CSV, Stripe payouts, till splits, Peppol XML, a voice note…
 *   1      — they start to jostle; red "≠" marks pop between files that disagree
 *   2      — one file in the pile glows crimson: the spoofed bank-detail email nobody has spotted
 *   3      — everything collapses into a heap, and the founder's question lands on top of it
 *   4      — (if the script has a fourth point) the heap dims further and the question holds
 * Picture only: no figures. The file names are the real ones in the Keane & Keith pack.
 */
const FILES = [
  { kind: 'CSV', name: 'Lloyds · Format A', note: 'bank statement' },
  { kind: 'CSV', name: 'Stripe payouts', note: 'card sales, net of fees' },
  { kind: 'CSV', name: 'TillPoint item details', note: 'market stall splits' },
  { kind: 'XML', name: 'BCI-5549.xml', note: 'Peppol BIS 3.0 e-invoice' },
  { kind: 'OPUS', name: '00000008-AUDIO….opus', note: 'WhatsApp voice note' },
  { kind: 'PDF', name: 'LCR-1238', note: 'invoice template changed' },
  { kind: 'PDF', name: 'USD export invoices', note: 'HMRC monthly FX' },
  { kind: 'JPG', name: 'Receipt photos', note: 'missing card receipts' },
  { kind: 'PDF', name: 'brewline_equipment_BE-4289.pdf', note: 'supplier bill' },
  { kind: 'EML', name: 'bluebell_bank_update.eml', note: '“new bank details”', fraud: true },
] as const;

type Spot = { x: number; y: number; r: number };

const rand = rng(1238);
// Scattered: a loose spread over the scene. Heap: a pile at the bottom, overlapping and tipped.
const SCATTER: Spot[] = FILES.map((_, i) => ({ x: 2 + (i % 3) * 22 + rand() * 9, y: 3 + Math.floor(i / 3) * 22 + rand() * 8, r: -9 + rand() * 18 }));
const HEAP: Spot[] = FILES.map((_, i) => ({ x: 6 + (i % 5) * 11 + rand() * 6, y: 62 + Math.floor(i / 5) * 8 + rand() * 5, r: -24 + rand() * 48 }));
// Pairs of files that disagree with each other (bank vs payouts, till vs bank, invoice vs e-invoice…).
const CLASHES = [[0, 1], [2, 0], [5, 3], [6, 0], [7, 1]] as const;

export function HookPain({ stage }: SceneProps) {
  const heap = stage >= 3;
  const spots = heap ? HEAP : SCATTER;
  return (
    <div className={`co hook-pain s${Math.min(stage, 4)}`}>
      <div className="hp-desk">
        {FILES.map((f, i) => {
          const p = spots[i];
          return (
            <div
              key={f.name}
              className={`hp-file k-${f.kind.toLowerCase()}${'fraud' in f ? ' fraud' : ''}`}
              style={{ '--x': `${p.x}%`, '--y': `${p.y}%`, '--r': `${p.r}deg`, '--d': `${0.15 + i * 0.09}s`, '--j': `${(i % 4) * 0.13}s` } as CSSProperties}
            >
              <span className="hp-kind">{f.kind}</span>
              <span className="hp-name">{f.name}</span>
              <span className="hp-note">{f.note}</span>
              <span className="hp-rows"><i /><i /><i /></span>
            </div>
          );
        })}
        {stage >= 1 && !heap &&
          CLASHES.map(([a, b], k) => {
            const A = SCATTER[a], B = SCATTER[b];
            return (
              <span key={k} className="hp-clash co-pop" style={{ '--x': `${(A.x + B.x) / 2 + 10}%`, '--y': `${(A.y + B.y) / 2 + 6}%`, '--d': `${0.3 + k * 0.22}s` } as CSSProperties}>≠</span>
            );
          })}
        {stage >= 2 && !heap && <span className="hp-hidden co-fade" style={{ '--x': `${SCATTER[9].x}%`, '--y': `${SCATTER[9].y + 14}%`, '--d': '0.6s' } as CSSProperties}>hidden in the pile: a fraud</span>}
      </div>
      {heap && (
        <blockquote className="hp-question co-in" style={{ '--d': '1s' } as CSSProperties}>
          <p>“Sales are up. Why is cash down?”</p>
          <cite>Maya Patel, founder, Larkhall Coffee Roasters</cite>
        </blockquote>
      )}
    </div>
  );
}
