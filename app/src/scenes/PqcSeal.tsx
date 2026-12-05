import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { gbp, Q2_KEY, val } from './closeos-data.ts';
import './pqc-seal.css';

/**
 * pqc-seal: the audit log as a SHA3-256 hash chain under a post-quantum signature (the FirstGpu / OpenEcosystem
 * "one thing everything hangs on" choreography, re-cut as a chain and a seal).
 *   1 — audit events link into a chain one by one, each block carrying the hash of the one before it
 *   2 — the partner signs off (Fiona Keane, ACA) and the NIST FIPS 204 ML-DSA-65 seal stamps the chain: VALID
 *   3 — the 1p tamper test: the first block's net VAT moves by one penny; every link after it breaks in turn, the seal
 *       cracks crimson and the verdict flips to INVALID SIGNATURE
 * The tampered figure is the verified Q2 net VAT plus exactly 1p, computed here in pence. No hash digits are drawn:
 * the hash is shown as a fingerprint bar, so nothing on screen pretends to be a real digest.
 */
const BLOCKS = [
  { id: '01', what: 'Q2 calibration', detail: 'Net VAT due', money: true },
  { id: '02', what: 'THREAT-INJ-001', detail: 'BE-4289.pdf quarantined' },
  { id: '03', what: 'THREAT-BEC-001', detail: 'BCI-5549 bank change blocked' },
  { id: '04', what: 'Partner sign-off', detail: 'Fiona Keane, ACA · engagement partner', signoff: true },
];

/** A fingerprint bar standing in for a digest: deterministic stripes, different per block. */
function Fingerprint({ seed }: { seed: number }) {
  return (
    <span className="pq-fp" aria-hidden="true">
      {Array.from({ length: 16 }, (_, i) => (
        <i key={i} style={{ opacity: 0.25 + (((seed * 31 + i * 17) % 11) / 11) * 0.75 } as CSSProperties} />
      ))}
    </span>
  );
}

export function PqcSeal({ stage, datasets }: SceneProps) {
  const sealed = stage >= 2;
  const tampered = stage >= 3;
  const netVat = val(datasets, Q2_KEY, 'netVatDue', 'computed', 1532.17);
  const forged = (Math.round(netVat * 100) + 1) / 100; // exactly one penny more
  const shown = stage >= 1 ? BLOCKS.length - (sealed ? 0 : 1) : 0; // the sign-off block arrives with the seal

  return (
    <div className={`co pq${sealed ? ' sealed' : ''}${tampered ? ' tampered' : ''}`}>
      <header className="co-head co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <span>Audit log · SHA3-256 hash chain</span>
        <span className={`co-tag ${tampered ? 'bad' : sealed ? 'ok' : 'mute'}`}>{tampered ? 'Tamper detected' : sealed ? 'Verified' : 'Chaining'}</span>
      </header>

      <div className="pq-body">
        <ol className="pq-chain">
          {BLOCKS.slice(0, shown).map((b, i) => (
            <li
              key={b.id}
              className={`pq-block co-in${b.signoff ? ' signoff' : ''}${tampered ? ' broken' : ''}`}
              style={{ '--d': `${b.signoff ? 0.3 : 0.2 + i * 0.45}s`, '--b': `${0.9 + i * 0.35}s` } as CSSProperties}
            >
              {i > 0 && <span className="pq-link co-grow-y" style={{ '--d': `${0.05 + i * 0.45}s` } as CSSProperties} />}
              <span className="pq-id co-mono">{b.id}</span>
              <span className="pq-what">{b.what}</span>
              <span className="pq-detail">
                {b.detail}
                {b.money && (
                  <b className="co-mono pq-money">
                    {tampered ? (
                      <>
                        <s>{gbp(netVat)}</s> <span className="pq-forged">{gbp(forged)}</span>
                      </>
                    ) : (
                      gbp(netVat)
                    )}
                  </b>
                )}
              </span>
              <span className="pq-hash"><span className="co-label">{i === 0 ? 'SHA3-256' : 'prev + SHA3-256'}</span><Fingerprint seed={i + 3} /></span>
            </li>
          ))}
        </ol>

        <div className="pq-side">
          {sealed && (
            <figure className="pq-seal co-pop" style={{ '--d': '1s' } as CSSProperties}>
              <svg viewBox="0 0 200 200">
                <defs>
                  <path id="pq-ring" d="M 100 100 m -74 0 a 74 74 0 1 1 148 0 a 74 74 0 1 1 -148 0" />
                </defs>
                <circle cx="100" cy="100" r="92" className="pq-ring-o" />
                <circle cx="100" cy="100" r="58" className="pq-ring-i" />
                <text className="pq-ring-text"><textPath href="#pq-ring">NIST FIPS 204 · ML-DSA-65 · SHA3-256 · SIGNED ·</textPath></text>
                <text x="100" y="94" className="pq-core">ML-DSA</text>
                <text x="100" y="122" className="pq-core sm">65</text>
                <path className="pq-crack" pathLength={1} d="M 100 8 L 92 52 L 108 78 L 88 112 L 104 140 L 94 192" />
              </svg>
            </figure>
          )}
          {sealed && (
            <div className="pq-verdict co-in" style={{ '--d': tampered ? '2.6s' : '1.6s' } as CSSProperties} key={tampered ? 'bad' : 'ok'}>
              {tampered ? (
                <>
                  <span className="co-stamp bad" style={{ '--d': '2.7s' } as CSSProperties}>Invalid signature</span>
                  <span className="pq-note co-mono">1p changed in block 01 · every later link fails</span>
                </>
              ) : (
                <>
                  <span className="co-stamp ok" style={{ '--d': '1.7s' } as CSSProperties}>Valid signature</span>
                  <span className="pq-note co-mono">Signed off by the partner · re-sealed</span>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
