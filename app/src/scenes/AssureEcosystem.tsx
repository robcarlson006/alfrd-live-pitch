import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { gbp, Q2_KEY, val } from './closeos-data.ts';
import { rng } from './util.ts';
import './assure-ecosystem.css';

/**
 * assure-ecosystem: the sealed ledger at the centre, and three ways out of it that reach the partner wherever they are
 * (the Returns scene's hub-and-spokes, re-cut). Each spoke plugs into a bus that runs down from the ledger.
 *   1 — ASSURE Voice (ElevenLabs): a read-only voice briefing, drawn as a live waveform
 *   2 — the native SwiftUI iOS Companion: a phone frame with the close status on it
 *   3 — n8n escalation webhooks: an exception travels exception → webhook → partner
 * The only figure is the verified Q2 net VAT on the phone screen.
 */
function Wave() {
  const rand = rng(1104);
  return (
    <span className="ae-wave">
      {Array.from({ length: 22 }, (_, i) => <i key={i} style={{ '--h': `${20 + rand() * 80}%`, '--i': i } as CSSProperties} />)}
    </span>
  );
}

export function AssureEcosystem({ stage, datasets }: SceneProps) {
  const netVat = val(datasets, Q2_KEY, 'netVatDue', 'computed', 1532.17);
  return (
    <div className={`co ae s${Math.min(stage, 3)}`}>
      <div className="ae-hub co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <span className="ae-hub-dot" />
        <span className="ae-hub-name">CloseOS ledger</span>
        <span className="co-tag warn">ML-DSA-65 sealed</span>
      </div>
      <div className="ae-spokes">
        {stage >= 1 && <span className="ae-bus co-grow-y" style={{ '--d': '0s', '--n': Math.min(stage, 3) } as CSSProperties} />}

        {stage >= 1 && (
          <section className={`ae-spoke co-in${stage === 1 ? ' now' : ''}`} style={{ '--d': '0.4s' } as CSSProperties}>
            <span className="ae-stub" />
            <div className="co-card ae-card">
              <div className="ae-title"><b>ASSURE Voice</b><span className="co-label">ElevenLabs</span><span className="co-tag ok">Read-only</span></div>
              <Wave />
              <p className="ae-cap">The morning briefing, spoken from the sealed ledger.</p>
            </div>
          </section>
        )}

        {stage >= 2 && (
          <section className={`ae-spoke co-in${stage === 2 ? ' now' : ''}`} style={{ '--d': '0.4s' } as CSSProperties}>
            <span className="ae-stub" />
            <div className="co-card ae-card ae-ios">
              <div className="ae-title"><b>iOS Companion</b><span className="co-label">Native SwiftUI</span></div>
              <div className="ae-phone">
                <span className="ae-notch" />
                <span className="ae-row ok co-in" style={{ '--d': '0.9s' } as CSSProperties}><i>Q2 net VAT</i><b className="co-mono">{gbp(netVat)} ✓</b></span>
                <span className="ae-row bad co-in" style={{ '--d': '1.1s' } as CSSProperties}><i>THREAT-INJ-001</i><b className="co-mono">Quarantined</b></span>
                <span className="ae-row bad co-in" style={{ '--d': '1.3s' } as CSSProperties}><i>THREAT-BEC-001</i><b className="co-mono">Blocked</b></span>
              </div>
            </div>
          </section>
        )}

        {stage >= 3 && (
          <section className="ae-spoke co-in now" style={{ '--d': '0.4s' } as CSSProperties}>
            <span className="ae-stub" />
            <div className="co-card ae-card">
              <div className="ae-title"><b>Escalation</b><span className="co-label">n8n webhooks</span></div>
              <div className="ae-flow">
                {['Exception', 'Webhook', 'Partner'].map((s, i) => (
                  <span key={s} className="ae-node co-pop" style={{ '--d': `${0.8 + i * 0.3}s` } as CSSProperties}>{s}</span>
                ))}
                <span className="ae-packet" />
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
