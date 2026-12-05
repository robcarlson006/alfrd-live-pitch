import { useEffect, useState } from 'react';
import { ApiOfflineError, fetchPriceAudit } from './api';
import type { PriceAuditLine } from './types';
import { Badge, ErrorNotice, Loading, Money } from './ui';

type PriceAuditState =
  | { status: 'loading' | 'offline' }
  | { status: 'error'; error: unknown }
  | { status: 'ready'; lines: PriceAuditLine[] };

export function SupplierPriceAudit() {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<PriceAuditState>({ status: 'loading' });

  useEffect(() => {
    const controller = new AbortController();
    void fetchPriceAudit(controller.signal).then(
      lines => { if (!controller.signal.aborted) setState({ status: 'ready', lines }); },
      error => {
        if (controller.signal.aborted) return;
        setState(error instanceof ApiOfflineError ? { status: 'offline' } : { status: 'error', error });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  function retry() {
    setState({ status: 'loading' });
    setAttempt(previous => previous + 1);
  }

  return (
    <section className="finops-card secondary-panel" aria-labelledby="supplier-audit-title">
      <header className="panel-header">
        <div>
          <h2 id="supplier-audit-title">Supplier Price-List Audit (H2 2026)</h2>
          <p>Bluebell Coffee Imports and Pressmark Packaging · Agreed unit prices vs. Q3 invoice lines</p>
        </div>
        {state.status === 'offline' && <Badge tone="warning">Offline</Badge>}
      </header>
      {state.status === 'loading' && <Loading label="Loading supplier price audit…" />}
      {state.status === 'offline' && <div className="price-audit-offline">
        <p className="secondary-note" role="status">Supplier price comparisons are available when the live API reconnects.</p>
        <button type="button" className="button button-small" onClick={retry}>Retry price audit</button>
      </div>}
      {state.status === 'error' && <div className="secondary-body"><ErrorNotice error={state.error} retry={retry} /></div>}
      {state.status === 'ready' && (state.lines.length === 0
        ? <p className="empty-state">No Q3 price comparisons returned.</p>
        : <div className="secondary-scroll">
          <table className="secondary-table price-audit-table">
            <thead><tr>
              <th scope="col">Supplier</th>
              <th scope="col">Invoice line</th>
              <th scope="col" className="numeric">Agreed unit price</th>
              <th scope="col" className="numeric">Billed unit price</th>
              <th scope="col" className="numeric">Variance</th>
              <th scope="col">Status</th>
            </tr></thead>
            <tbody>{state.lines.map((line, index) => <tr key={`${line.supplier}-${line.invoiceId}-${index}`}>
              <td>{line.supplier}</td>
              <td><span className="num price-audit-invoice">{line.invoiceId}</span><span>{line.description}</span></td>
              <td className="numeric"><Money value={line.agreedUnitPrice} /></td>
              <td className="numeric"><Money value={line.billedUnitPrice} /></td>
              <td className={`numeric ${line.overcharge ? 'price-audit-variance' : ''}`}><Money value={line.variance} /></td>
              <td><Badge tone={line.overcharge ? 'mismatch' : 'matched'}>{line.overcharge ? 'Overcharge' : 'Pass'}</Badge></td>
            </tr>)}</tbody>
          </table>
        </div>)}
    </section>
  );
}
