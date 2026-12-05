import {
  ArrowDown, Check, ChevronRight, CircleAlert, CircleCheck,
  Flag, Landmark, ListChecks, ReceiptText, Send, X,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type {
  CloseSummary, ConsoleApi, Decision, Evidence, ExceptionItem, IngestResult, VatBox,
} from './types';
import { Badge, ErrorNotice, Loading, Money } from './ui';

export function Kpis({ data }: { data: CloseSummary['kpis'] }) {
  const reclaimable = data.net_vat_due_gbp.startsWith('-');
  const metrics = [
    { label: 'Total volume', value: <Money value={data.total_volume_gbp} />, hint: 'Reconciliation volume', Icon: Landmark },
    { label: 'Auto-matched', value: <span className="num">{data.auto_matched_pct}%</span>, hint: 'Deterministic matching', Icon: CircleCheck },
    { label: 'Open exceptions', value: <span className="num">{data.open_exceptions}</span>, hint: 'Awaiting resolution', Icon: ListChecks },
    { label: reclaimable ? 'Net VAT reclaimable' : 'Net VAT due', value: <Money value={data.net_vat_due_gbp.replace(/^-/, '')} />, hint: 'UK VAT return, Box 5', Icon: ReceiptText },
  ];
  return (
    <div className="kpi-grid">
      {metrics.map(({ label, value, hint, Icon }) => (
        <section className="panel kpi" key={label}>
          <div className="kpi-label"><h2>{label}</h2><Icon size={16} aria-hidden="true" /></div>
          <strong>{value}</strong>
          <p>{hint}</p>
        </section>
      ))}
    </div>
  );
}

function count(items: number | string[]) {
  return typeof items === 'number' ? items : items.length;
}

export function IngestDiff({ result, previousBox4, currentBox4, previousOpen }: {
  result: IngestResult; previousBox4?: string; currentBox4?: string; previousOpen: number;
}) {
  const diff = result.before_vs_after;
  return (
    <section className="diff" aria-label="This Week ingestion changes" aria-live="polite">
      <div className="diff-title">
        <CircleCheck size={20} aria-hidden="true" />
        <div><h2>This Week ingested</h2><p>Evidence from 1–4 December</p></div>
      </div>
      <div className="diff-values">
        <span><strong className="num">{count(diff.cleared_exceptions)}</strong> cleared</span>
        <span>Open exceptions <strong className="num">{previousOpen} → {count(diff.remaining_exceptions)}</strong></span>
        {previousBox4 != null && currentBox4 != null && (
          <span className="diff-box">Box 4 <Money value={previousBox4} />
            <span aria-hidden="true">→</span><span className="sr-only">to</span><Money value={currentBox4} />
          </span>
        )}
        <span>Net VAT change <Money value={diff.vat_delta_gbp} /></span>
      </div>
      {(diff.voice_note_transcript || diff.draft_whatsapp_chase) && (
        <details>
          <summary>Voice note and WhatsApp follow-up draft</summary>
          {diff.voice_note_transcript && <p><strong>Maya’s voice note</strong><br />{diff.voice_note_transcript}</p>}
          {diff.draft_whatsapp_chase && <p><strong>WhatsApp draft</strong><br />{diff.draft_whatsapp_chase}</p>}
        </details>
      )}
    </section>
  );
}

export function VatReturn({ vat, onSelect }: {
  vat: CloseSummary['vat_return']; onSelect: (box: VatBox) => void;
}) {
  return (
    <section className="panel vat-panel" aria-labelledby="vat-title">
      <header className="panel-header">
        <div><h2 id="vat-title">UK VAT return</h2><p>HMRC 9-box return · Select a box to inspect its evidence.</p></div>
        <Badge><span className="num">{vat.period_key}</span></Badge>
      </header>
      <div className="table-wrap">
        <table className="ledger">
          <thead><tr><th scope="col">Box</th><th scope="col">VAT return field</th><th scope="col" className="align-right">Amount</th><th scope="col" className="align-right">Evidence</th></tr></thead>
          <tbody>
            {vat.boxes.map(box => (
              <tr key={box.box} className={box.box === 5 ? 'vat-total' : ''} onClick={() => onSelect(box)}>
                <td><span className="box-number num">{box.box}</span></td>
                <th scope="row">
                  <button type="button" className="text-button ledger-select" aria-label={`View evidence for VAT Box ${box.box}: ${box.label}`} onClick={(event) => {
                    event.stopPropagation();
                    onSelect(box);
                  }}>{box.label}</button>
                </th>
                <td className="align-right"><Money value={box.amount_gbp} /></td>
                <td className="align-right"><span className="evidence-count num">{box.evidence_count}<ChevronRight size={13} aria-hidden="true" /></span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const statuses = {
  open: { label: 'Open', tone: 'warning' },
  auto_resolved: { label: 'Auto-resolved', tone: 'matched' },
  approved: { label: 'Approved', tone: 'matched' },
  flagged: { label: 'Flagged', tone: 'mismatch' },
} as const;
const actions = [
  { action: 'approve', label: 'Approve', Icon: Check },
  { action: 'flag', label: 'Flag', Icon: Flag },
  { action: 'chase', label: 'Chase', Icon: Send },
] as const;

function ExceptionRow({ item, busy, pending, onDecide, onInspect }: {
  item: ExceptionItem; busy: boolean; pending: boolean;
  onDecide: (id: string, decision: Decision) => void; onInspect: (id: string) => void;
}) {
  const status = statuses[item.status];
  return (
    <li className="exception-row">
      <div className="exception-line">
        <div className="exception-title">
          <span className="num exception-code">{item.code}</span>
          <button type="button" className="text-button exception-link" onClick={() => onInspect(item.id)}>{item.title}</button>
        </div>
        <Money value={item.amount_gbp} />
      </div>
      <div className="exception-line">
        <Badge tone={status.tone}>{status.label}</Badge>
        {(item.status === 'open' || item.status === 'flagged') && <div className="exception-actions">
          {actions.map(({ action, label, Icon }) => (
            <button key={action} className={action === 'approve' ? 'button button-small approve' : 'button button-small'} disabled={busy || (item.status === 'flagged' && action === 'flag')} type="button" onClick={() => onDecide(item.id, action)}>
              <Icon size={13} aria-hidden="true" />{label}
            </button>
          ))}
        </div>}
        {pending && <span className="sr-only" role="status">Saving decision</span>}
      </div>
    </li>
  );
}

export function ExceptionQueue({ items, busy, activeId, onDecide, onInspect }: {
  items: ExceptionItem[]; busy: boolean; activeId?: string;
  onDecide: (id: string, decision: Decision) => void; onInspect: (id: string) => void;
}) {
  const needsReview = (item: ExceptionItem) => item.status === 'open' || item.status === 'flagged';
  const open = items.filter(needsReview);
  const recorded = items.filter(item => !needsReview(item));
  const rows = (exceptions: ExceptionItem[]) => exceptions.map(item => (
    <ExceptionRow key={item.id} item={item} busy={busy} pending={activeId === item.id} onDecide={onDecide} onInspect={onInspect} />
  ));
  return (
    <section className="panel" aria-labelledby="exceptions-title">
      <header className="panel-header">
        <div><h2 id="exceptions-title">Exception queue</h2><p>Review unmatched activity and missing evidence.</p></div>
        <Badge tone={open.length ? 'warning' : 'matched'}><span className="num">{open.length}</span> open</Badge>
      </header>
      {open.length ? <ul className="exception-list">{rows(open)}</ul> : <p className="empty-state">No open exceptions.</p>}
      {!!recorded.length && <details className="recorded">
        <summary>Recorded decisions <span className="num">{recorded.length}</span></summary>
        <ul className="exception-list">{rows(recorded)}</ul>
      </details>}
    </section>
  );
}

function Drawer({ title, description, onClose, children }: {
  title: string; description: string; onClose: () => void; children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => { dialog?.close(); };
  }, []);
  return (
    <dialog className="drawer" ref={ref} aria-labelledby="drawer-title" onCancel={(event) => {
      event.preventDefault();
      onClose();
    }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <article className="drawer-body">
        <header className="drawer-header">
          <div><h2 id="drawer-title">{title}</h2><p>{description}</p></div>
          <button type="button" className="button icon-button" aria-label="Close evidence drawer" onClick={onClose} autoFocus><X size={18} aria-hidden="true" /></button>
        </header>
        <div className="drawer-content">{children}</div>
      </article>
    </dialog>
  );
}

function EvidenceRecord({ item }: { item: Evidence }) {
  const imageUrl = item.receipt_image_url;
  return (
    <article className="panel evidence-record">
      <div className="evidence-title">
        <h3>{item.counterparty}</h3><Badge tone="matched">{item.uk_rule}</Badge>
      </div>
      <p className="evidence-meta"><time className="num">{item.date}</time><span>{item.channel}</span><span className="num">{item.id}</span></p>
      <dl className="source-data">
        <div><dt>Source file</dt><dd className="num">{item.source_file}</dd></div>
        <div><dt>Source row</dt><dd className="num">{item.source_row}</dd></div>
        <div><dt>Net amount</dt><dd><Money value={item.net_gbp} /></dd></div>
        <div><dt>VAT</dt><dd><Money value={item.vat_gbp} /></dd></div>
      </dl>
      {item.snippet && <blockquote>{item.snippet}</blockquote>}
      {imageUrl && /^\/(?!\/)/.test(imageUrl) && <img className="receipt-image" src={imageUrl} alt={`Receipt from ${item.counterparty}`} loading="lazy" />}
    </article>
  );
}

export function VatDrawer({ box, api, included, onClose }: {
  box: VatBox; api: ConsoleApi; included: boolean; onClose: () => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const [records, setRecords] = useState<Evidence[]>();
  const [error, setError] = useState<unknown>();
  useEffect(() => {
    const controller = new AbortController();
    api.evidence(box.box, included, controller.signal).then(
      data => { if (!controller.signal.aborted) setRecords(data); },
      reason => { if (!controller.signal.aborted) setError(reason); },
    );
    return () => controller.abort();
  }, [api, box.box, included, attempt]);
  return (
    <Drawer title="Evidence lineage" description={`Box ${box.box} · ${box.label}`} onClose={onClose}>
      <div className="drawer-total panel">
        <div><span>Reported amount</span><strong><Money value={box.amount_gbp} /></strong></div>
        <Badge>{box.rule}</Badge>
      </div>
      {error ? <ErrorNotice error={error} retry={() => { setError(undefined); setAttempt(value => value + 1); }} />
        : !records ? <Loading label="Loading source records…" />
          : records.length ? records.map((item, index) => <EvidenceRecord key={`${item.id}-${index}`} item={item} />)
            : <p className="empty-state">No source records contribute to this box.</p>}
    </Drawer>
  );
}

export function ExceptionDrawer({ item, onClose }: { item: ExceptionItem; onClose: () => void }) {
  const status = statuses[item.status];
  return (
    <Drawer title="Exception evidence" description={item.title} onClose={onClose}>
      <div className="drawer-total panel"><div><span>{item.code}</span><strong><Money value={item.amount_gbp} /></strong></div><Badge tone={status.tone}>{status.label}</Badge></div>
      <section className="panel evidence-record">
        <h3>Source evidence</h3>
        <blockquote>{typeof item.evidence === 'string' ? item.evidence : JSON.stringify(item.evidence, null, 2)}</blockquote>
        <h3><ArrowDown size={14} aria-hidden="true" /> Suggested action</h3><p>{item.suggested_action}</p>
      </section>
    </Drawer>
  );
}

export function ConnectionNotice({ retry, pending }: { retry: () => void; pending: boolean }) {
  return (
    <div className="notice offline-notice">
      <CircleAlert size={16} aria-hidden="true" />
      <div><strong>Offline demo</strong><span>Practice-pack samples for illustration. Demo actions stay in this session.</span></div>
      <button type="button" className="button button-small" disabled={pending} onClick={retry}>Reconnect API</button>
    </div>
  );
}
