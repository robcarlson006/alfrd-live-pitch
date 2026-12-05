import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { gbp, JORDAN, QUEUE } from './closeos-data.ts';
import './practice-triage.css';

/**
 * practice-triage: Fiona's Monday queue across all five Keane & Keith clients (the AiIndustries / Demand grid, re-cut
 * as a ranked work queue).
 *   1 — the five clients deal in, in the order the practice files them (alphabetical), no risk yet
 *   2 — CloseOS ranks them by risk and deadline: rows glide to their new places, risk tags light
 *   3 — the lie detector on Jordan Lee: the client's AI assistant and the client's own voice note disagree about the
 *       same £3,000.00; the row turns crimson and the two quotes face each other
 * Queue order, deadlines and the £3,000.00 come from backend/ingest/practice_triage.py (as of Monday 7 Dec 2026).
 */
const ALPHA = [...QUEUE].sort((a, b) => a.name.localeCompare(b.name));
const TONE: Record<string, string> = { CRITICAL: 'solid-bad', HIGH: 'bad', MEDIUM: 'warn', LOW: 'mute' };

export function PracticeTriage({ stage }: SceneProps) {
  const ranked = stage >= 2;
  const lie = stage >= 3;
  return (
    <div className={`co pt${ranked ? ' ranked' : ''}${lie ? ' lie' : ''}`}>
      <header className="co-head co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <span>Keane &amp; Keith · Monday queue · 7 Dec</span>
        <span className={`co-tag ${ranked ? 'ok' : 'mute'}`}>{ranked ? 'Ranked by risk' : '5 clients'}</span>
      </header>
      {stage >= 1 && (
        <section className="co-card pt-queue" style={{ '--rows': QUEUE.length } as CSSProperties}>
          {QUEUE.map((c) => {
            const slot = ranked ? QUEUE.indexOf(c) : ALPHA.indexOf(c);
            const jordan = c.name === 'Jordan Lee';
            return (
              <div key={c.name} className={`pt-row co-in${jordan ? ' jordan' : ''}`} style={{ '--slot': slot, '--d': `${0.15 + ALPHA.indexOf(c) * 0.12}s` } as CSSProperties}>
                <span className="pt-rank co-mono">{ranked ? String(slot + 1).padStart(2, '0') : '··'}</span>
                <span className="pt-name">{c.name}</span>
                <span className="pt-filing">{c.filing}</span>
                <span className="pt-due co-mono">{c.due}</span>
                <span className="pt-risk">{ranked ? <span className={`co-tag ${TONE[c.risk]}`}>{c.risk}</span> : <span className="co-tag mute">—</span>}</span>
                {ranked && <span className="pt-why co-fade" style={{ '--d': '1s' } as CSSProperties}>{c.why}</span>}
              </div>
            );
          })}
        </section>
      )}
      {lie && (
        <section className="co-card pt-lie co-in" style={{ '--d': '0.5s' } as CSSProperties}>
          <header className="pt-lie-head">
            <span className="co-tag solid-bad">Lie detector</span>
            <span className="pt-amount co-mono">{gbp(JORDAN.amount)} · received {JORDAN.date}</span>
          </header>
          <div className="pt-vs">
            <blockquote className="pt-q ai co-in" style={{ '--d': '1s' } as CSSProperties}>
              <span className="co-label">Client’s AI assistant · email, 1 Dec</span>
              <p>Business income</p>
            </blockquote>
            <span className="pt-ne co-pop" style={{ '--d': '1.9s' } as CSSProperties}>≠</span>
            <blockquote className="pt-q own co-in" style={{ '--d': '1.5s' } as CSSProperties}>
              <span className="co-label">Jordan’s own voice note · 3 Dec</span>
              <p>Personal savings transfer</p>
            </blockquote>
          </div>
          <p className="pt-verdict co-in" style={{ '--d': '2.4s' } as CSSProperties}>Not booked on the assistant’s word. Fiona reviews.</p>
        </section>
      )}
    </div>
  );
}
