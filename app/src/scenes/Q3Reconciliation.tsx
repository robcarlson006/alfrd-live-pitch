import type { CSSProperties, ReactNode } from 'react';
import type { SceneProps } from './index.tsx';
import './q3-reconciliation.css';

/**
 * q3-reconciliation: the Q3 close as a router. Each kind of line from the client's files travels along its own wire
 * to the UK VAT rule that decides it, one rule per point said (the newest route is lit, earlier ones step back).
 *   1 — TillPoint "roasted beans"  → VFOOD7720 · 0% (zero-rated food)
 *   2 — TillPoint "hot drinks"     → VFOOD4220 · 20%, VAT = 1/6 of the gross till takings
 *   3 — USD export invoices        → VAT Notice 703 · 0% (exports), converted at HMRC's monthly rate
 *   4 — sales invoices             → template switch at LCR-1238: the parser changes with the layout
 * Rules and rates only; the amounts stay in the ledger, where every box traces back to a source file and row.
 */
type Route = { from: string; src: string; code: string; rate: string; tone: 'zero' | 'std' | 'tpl'; rule: string; extra?: ReactNode };

const ROUTES: Route[] = [
  { from: 'Roasted beans', src: 'TillPoint item details', code: 'VFOOD7720', rate: '0%', tone: 'zero', rule: 'Zero-rated food: coffee beans to take home' },
  {
    from: 'Hot drinks', src: 'TillPoint item details', code: 'VFOOD4220', rate: '20%', tone: 'std', rule: 'Standard-rated: VAT is inside the till price',
    extra: (
      <span className="q3-frac" aria-label="VAT equals one sixth of the gross">
        VAT = gross ×
        <span className="q3-frac-n"><b>1</b><i /><b>6</b></span>
      </span>
    ),
  },
  {
    from: 'USD export invoices', src: 'Sales invoices · USD', code: 'VAT Notice 703', rate: '0%', tone: 'zero', rule: 'Zero-rated export outside the UK',
    extra: <span className="q3-fx co-mono">USD <i>→</i> GBP <small>at HMRC monthly rate</small></span>,
  },
  {
    from: 'Sales invoices', src: 'PDF · pre / post LCR-1238', code: 'LCR-1238', rate: 'switch', tone: 'tpl', rule: 'Template changed mid-quarter: parser follows the layout',
    extra: (
      <span className="q3-tpl">
        <span className="q3-doc pre"><i /><i /><i /><b>pre-1238</b></span>
        <span className="q3-arrow">→</span>
        <span className="q3-doc post"><i /><i /><i /><b>post-1238</b></span>
      </span>
    ),
  },
];

export function Q3Reconciliation({ stage }: SceneProps) {
  const shown = ROUTES.slice(0, Math.min(stage, ROUTES.length));
  return (
    <div className="co q3">
      <header className="co-head co-in" style={{ '--d': '0.2s' } as CSSProperties}>
        <span>Q3 close · Sep–Nov 2026 · UK VAT rules</span>
        <span className="co-tag ok">Deterministic</span>
      </header>
      <div className="q3-routes">
        {shown.map((r, i) => (
          <div key={r.code} className={`q3-route t-${r.tone}${i === shown.length - 1 ? ' now' : ' past'}`}>
            <div className="q3-src co-in" style={{ '--d': '0.15s' } as CSSProperties}>
              <span className="q3-from">{r.from}</span>
              <span className="co-label">{r.src}</span>
            </div>
            <div className="q3-wire">
              <span className="q3-line co-grow-x" style={{ '--d': '0.45s' } as CSSProperties} />
              <span className="q3-packet" />
            </div>
            <div className="q3-rule co-in" style={{ '--d': '1.05s' } as CSSProperties}>
              <span className="q3-code co-mono">{r.code}</span>
              <span className={`co-tag ${r.tone === 'std' ? 'warn' : r.tone === 'tpl' ? 'mute' : 'ok'}`}>{r.rate}</span>
              <span className="q3-desc">{r.rule}</span>
              {r.extra && <span className="q3-extra co-in" style={{ '--d': '1.5s' } as CSSProperties}>{r.extra}</span>}
            </div>
          </div>
        ))}
        {/* The rules still to come, as quiet empty slots, so the router reads as one system from the first beat. */}
        {ROUTES.slice(shown.length).map((r) => (
          <div key={r.code} className="q3-route slot">
            <div className="q3-src" />
            <div className="q3-wire"><span className="q3-line dashed" /></div>
            <div className="q3-rule"><span className="q3-code co-mono">{r.code}</span></div>
          </div>
        ))}
      </div>
    </div>
  );
}
