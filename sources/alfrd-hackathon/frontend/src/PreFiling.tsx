import { Download, ListChecks, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ApiOfflineError, fetchWorkingPapers } from './api';
import { auditCsv, calibrationRows, downloadBlob, downloadFile, hmrcJson } from './filing';
import type { CloseSummary, ConsoleApi, Evidence, ExceptionItem, SecurityAlert } from './types';
import { Badge, ErrorNotice, Money } from './ui';

export function CalibrationProof({ calibration, offline, onClose }: {
  calibration: CloseSummary['q2_calibration']; offline: boolean; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const modal = dialog.current;
    modal?.showModal();
    return () => modal?.close();
  }, []);
  const rows = calibrationRows(calibration, offline);
  const exact = rows.every(row => row.exact) && calibration.exact_match;
  return (
    <dialog ref={dialog} className="proof-modal" aria-labelledby="proof-title" onClose={onClose}
      onClick={event => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
      <div className="proof-content">
        <header className="panel-header">
          <div>
            <h2 id="proof-title">Q2 calibration proof</h2>
            <p>Tom Harlow’s filed HMRC return · <span className="num">26A2</span></p>
          </div>
          <button type="button" className="button icon-button" aria-label="Close calibration proof" autoFocus onClick={() => dialog.current?.close()}><X size={16} /></button>
        </header>
        <div className="proof-status"><Badge tone={exact ? 'matched' : 'mismatch'}>{exact ? 'All nine boxes match' : 'Calibration mismatch'}</Badge></div>
        <div className="table-wrap">
          <table className="ledger proof-table">
            <thead><tr><th scope="col">VAT box</th><th scope="col" className="align-right">Filed HMRC</th><th scope="col" className="align-right">CloseOS</th><th scope="col" className="align-right">Variance</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.box} className={row.box === 5 ? 'vat-total' : ''}>
                <th scope="row"><span className="box-number num">{row.box}</span> {row.label}</th>
                <td className="align-right"><Money value={row.filed} /></td>
                <td className="align-right"><Money value={row.computed} /></td>
                <td className={`align-right ${row.exact ? 'proof-zero' : 'proof-variance'}`}><Money value={row.variance} /></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <footer className="proof-sources">
          <p>Filed source <code className="num">vat-return-26A2-larkhall.json</code></p>
          {rows.some(row => !row.fromApi) && <p>
            {offline ? 'Offline proof replays' : 'Boxes without a live result replay'} the filed-period inputs in Tom’s <cite>Larkhall Working Papers Q2 Aug 2026</cite>, tab <span className="num">W4</span>.
            {!offline && ' CloseOS API values take precedence where available.'}
          </p>}
        </footer>
      </div>
    </dialog>
  );
}

export function FilingExports({ api, vat, offline, disabled }: {
  api: ConsoleApi; vat: CloseSummary['vat_return']; offline: boolean; disabled: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [workbook, setWorkbook] = useState<
    { status: 'loading' | 'offline' | 'downloaded' } | { status: 'error'; error: unknown }
  >();
  const [error, setError] = useState<unknown>();
  const prefix = offline ? 'offline-demo-' : '';
  function exportVat() {
    setError(undefined);
    try {
      downloadFile(`${prefix}vat-return-${vat.period_key}-larkhall.json`, 'application/json', hmrcJson(vat));
    } catch (cause) {
      setError(cause);
    }
  }
  async function exportAudit() {
    setBusy(true);
    setError(undefined);
    try {
      const events = await api.audit();
      downloadFile(`${prefix}audit-${vat.period_key}-larkhall.csv`, 'text/csv;charset=utf-8', auditCsv(events));
    } catch (cause) {
      setError(cause);
    } finally {
      setBusy(false);
    }
  }
  async function exportWorkbook() {
    setWorkbook({ status: 'loading' });
    try {
      const file = await fetchWorkingPapers();
      downloadBlob('Q3-working-papers.xlsx', file);
      setWorkbook({ status: 'downloaded' });
    } catch (cause) {
      setWorkbook(cause instanceof ApiOfflineError
        ? { status: 'offline' }
        : { status: 'error', error: cause });
    }
  }
  return (
    <div className="filing-exports">
      <div className="filing-buttons">
        <button type="button" className="button" disabled={disabled} onClick={exportVat}><Download size={14} aria-hidden="true" />Export HMRC VAT JSON</button>
        <button type="button" className="button" disabled={busy || disabled} onClick={() => { void exportAudit(); }}><Download size={14} aria-hidden="true" />{busy ? 'Preparing audit CSV…' : 'Export Audit CSV'}</button>
        <button type="button" className="button" disabled={disabled || workbook?.status === 'loading'} onClick={() => { void exportWorkbook(); }}>
          <Download size={14} aria-hidden="true" />{workbook?.status === 'loading' ? 'Preparing working papers…' : 'Download Q3 Working Papers (.xlsx)'}
        </button>
      </div>
      {workbook?.status === 'offline' && <div className="notice offline-notice" role="status">
        <Badge tone="warning">Offline</Badge> Working papers are available when the live API reconnects.
      </div>}
      {workbook?.status === 'downloaded' && <div className="notice success-notice" role="status">Q3 working papers download started.</div>}
      {workbook?.status === 'error' && <ErrorNotice error={workbook.error} />}
      {error !== undefined && <ErrorNotice error={error} />}
    </div>
  );
}

type ReviewEvidence = { sales?: Evidence[]; alerts?: SecurityAlert[] };

export function FilingChecklist({ api, included, summary, exceptions, revision, refreshing }: {
  api: ConsoleApi; included: boolean; summary: CloseSummary; exceptions: ExceptionItem[]; revision: number; refreshing: boolean;
}) {
  const [observed, setObserved] = useState<{ api: ConsoleApi; included: boolean; revision: number; evidence: ReviewEvidence }>();
  useEffect(() => {
    const controller = new AbortController();
    void Promise.allSettled([api.evidence(6, included, controller.signal), api.alerts()]).then(([sales, alerts]) => {
      if (controller.signal.aborted) return;
      setObserved({
        api, included, revision, evidence: {
          sales: sales.status === 'fulfilled' ? sales.value : undefined,
          alerts: alerts.status === 'fulfilled' ? alerts.value : undefined,
        },
      });
    });
    return () => controller.abort();
  }, [api, included, revision]);
  const { sales, alerts } = observed?.api === api && observed.included === included && observed.revision === revision
    ? observed.evidence : {};
  const unresolved = (item: ExceptionItem) => item.status === 'open' || item.status === 'flagged';
  const bank = exceptions.filter(item => /^(Q1|Q2)$/i.test(item.code) || /^BANK[-_]/i.test(item.id));
  const bankOpen = bank.filter(unresolved).length;
  const rules = new Set(sales?.map(record => record.uk_rule));
  const exports = sales?.filter(record => /notice\s*703/i.test(record.uk_rule) || /export/i.test(record.channel));
  const checks = summary.pre_filing_checks;
  const queriesResolved = summary.kpis.open_exceptions === 0 && !exceptions.some(unresolved);
  const hasClaimedBankCoverage = bank.length > 0 || queriesResolved;
  const items = [
    { name: 'Bank reconciled', pass: checks?.bank_reconciled ?? (included && hasClaimedBankCoverage && bankOpen === 0),
      detail: !included ? 'Awaiting This Week evidence' : bankOpen ? `${bankOpen} bank queries open` : 'Bank exception checks' },
    { name: 'Beans vs 20% hot drinks', pass: checks?.vat_split_verified ?? (rules.has('VFOOD7720') && rules.has('VFOOD4220')),
      detail: 'Zero-rated and standard-rated evidence' },
    { name: 'Export waybills verified', pass: checks?.export_waybills_verified ?? (Boolean(exports?.length) && exports?.every(record => Boolean(record.verified_waybill))),
      detail: 'Shipping evidence linked to exports' },
    { name: 'Security quarantine cleared', pass: checks?.security_cleared ?? (alerts !== undefined && alerts.every(alert => alert.status === 'quarantined' || alert.status === 'blocked')),
      detail: 'Blocked or isolated threats' },
    { name: 'Open queries resolved', pass: included && queriesResolved,
      detail: !included ? 'Awaiting This Week evidence' : queriesResolved ? 'No outstanding queries' : `${summary.kpis.open_exceptions} queries outstanding` },
  ];
  return (
    <section className="panel filing-checklist" aria-labelledby="filing-title" aria-busy={refreshing}>
      <header><ListChecks size={16} aria-hidden="true" /><h2 id="filing-title">Fiona’s pre-filing VAT checklist</h2></header>
      <ul aria-live="polite">{items.map(item => {
        const pass = !refreshing && item.pass;
        return <li key={item.name}>
          <span className="checklist-name">{item.name}</span>
          <Badge tone={pass ? 'matched' : 'warning'}>{pass ? 'Pass' : 'Pending'}</Badge>
          <span className="checklist-detail">{refreshing ? 'Refreshing evidence' : item.detail}</span>
        </li>;
      })}</ul>
    </section>
  );
}
