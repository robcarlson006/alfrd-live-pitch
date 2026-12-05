import {
  ArrowDownToLine, AudioLines, ChartNoAxesCombined, CircleCheck, PanelTop, ShieldCheck, UsersRound,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ApiOfflineError, liveApi } from './api';
import { ConnectionNotice, ExceptionDrawer, ExceptionQueue, IngestDiff, Kpis, VatDrawer, VatReturn } from './Close';
import { createDemoApi } from './demo';
import { CalibrationProof, FilingChecklist, FilingExports } from './PreFiling';
import { PracticeQueue } from './PracticeQueue';
import { AuditTrail, PocketFD, TrustShield } from './secondary';
import type { BoxNumber, CloseSummary, ConsoleApi, Decision, ExceptionItem, IngestResult } from './types';
import { Badge, ErrorNotice, Loading, Money } from './ui';

const tabs = [
  { id: 'close', label: 'Close & VAT Return', Icon: PanelTop },
  { id: 'shield', label: 'Trust Shield', Icon: ShieldCheck },
  { id: 'advise', label: 'Pocket FD', Icon: ChartNoAxesCombined },
  { id: 'audit', label: 'Audit Trail', Icon: AudioLines },
  { id: 'practice', label: 'Practice Queue', Icon: UsersRound },
] as const;
type Tab = (typeof tabs)[number]['id'];
type Source = { api: ConsoleApi; mode: 'live' | 'demo' };
type Snapshot = { summary: CloseSummary; exceptions: ExceptionItem[] };
type Selection = { type: 'vat'; box: BoxNumber } | { type: 'exception'; id: string };

async function loadSnapshot(api: ConsoleApi, included: boolean): Promise<Snapshot> {
  const [summary, exceptions] = await Promise.all([api.summary(included), api.exceptions(included)]);
  return { summary, exceptions };
}

export default function App() {
  const [tab, setTab] = useState<Tab>('close');
  const [showProof, setShowProof] = useState(false);
  const [source, setSource] = useState<Source>();
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [included, setIncluded] = useState(false);
  const [selection, setSelection] = useState<Selection>();
  const [changed, setChanged] = useState<{ result: IngestResult; box4?: string; open: number }>();
  const [busy, setBusy] = useState<string>();
  const [connecting, setConnecting] = useState(true);
  const [failure, setFailure] = useState<{ error: unknown; refresh?: boolean }>();
  const [feedback, setFeedback] = useState('');
  const [revision, setRevision] = useState(0);
  const pending = useRef(false);
  const demo = useRef<ConsoleApi | null>(null);

  const connect = useCallback(async (quiet = false) => {
    if (pending.current) return;
    pending.current = true;
    if (!quiet) {
      setConnecting(true);
      setFailure(undefined);
    }
    try {
      let next: Source;
      let health;
      try {
        health = await liveApi.health();
        next = { api: liveApi, mode: 'live' };
      } catch (error) {
        if (!(error instanceof ApiOfflineError)) throw error;
        if (quiet) return;
        demo.current ??= createDemoApi();
        next = { api: demo.current, mode: 'demo' };
        health = await next.api.health();
      }
      const latest = await loadSnapshot(next.api, health.this_week_ingested);
      // Demo state is session-local. Clear it when changing to the live API.
      if (next.mode === 'live' && demo.current) {
        demo.current = null;
        setSelection(undefined);
        setChanged(undefined);
        setFeedback('Connected to the live CloseOS API.');
      }
      setSource(next);
      setIncluded(health.this_week_ingested);
      setSnapshot(latest);
      setRevision(value => value + 1);
    } catch (error) {
      if (!quiet) setFailure({ error });
    } finally {
      setConnecting(false);
      pending.current = false;
    }
  }, []);

  useEffect(() => { void connect(); }, [connect]);
  useEffect(() => {
    if (source?.mode !== 'demo') return;
    const timer = window.setInterval(() => { void connect(true); }, 15000);
    return () => window.clearInterval(timer);
  }, [source?.mode, connect]);

  async function ingest() {
    if (!source || !snapshot || included || pending.current) return;
    pending.current = true;
    setBusy('ingest');
    setFailure(undefined);
    setFeedback('');
    let applied = false;
    try {
      const result = await source.api.ingest();
      applied = true;
      setIncluded(true);
      setChanged({
        result,
        box4: snapshot.summary.vat_return.boxes.find(box => box.box === 4)?.amount_gbp,
        open: snapshot.summary.kpis.open_exceptions,
      });
      setTab('close');
      setSelection(undefined);
      setRevision(value => value + 1);
      setSnapshot(await loadSnapshot(source.api, true));
    } catch (error) {
      setFailure({ error, refresh: applied });
    } finally {
      setBusy(undefined);
      pending.current = false;
    }
  }

  async function decide(id: string, decision: Decision) {
    if (!source || pending.current) return;
    pending.current = true;
    setBusy(id);
    setFailure(undefined);
    setFeedback('');
    try {
      const result = await source.api.decide(id, decision);
      setSnapshot(previous => previous && ({
        summary: result.updated_summary,
        exceptions: previous.exceptions.map(item => item.id === id ? result.exception : item),
      }));
      setRevision(value => value + 1);
      setFeedback(decision === 'chase' ? 'Follow-up recorded in the audit trail.' : 'Exception decision recorded.');
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(undefined);
      pending.current = false;
    }
  }

  function moveTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const next = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setTab(tabs[next].id);
    document.getElementById(`tab-${tabs[next].id}`)?.focus();
  }

  const disabled = connecting || Boolean(busy);
  const calibration = snapshot?.summary.q2_calibration;
  const selectedBox = selection?.type === 'vat'
    ? snapshot?.summary.vat_return.boxes.find(box => box.box === selection.box)
    : undefined;
  const selectedException = selection?.type === 'exception'
    ? snapshot?.exceptions.find(item => item.id === selection.id)
    : undefined;
  return (
    <>
      <header className="topbar">
        <div className="shell bar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
            <strong>CloseOS</strong>
            <span className="brand-divider" />
            <span className="firm">Keane &amp; Keith</span>
          </div>
          <div className="bar-actions">
            <span className="bar-period num">Q3 2026</span>
            {calibration && (
              <button type="button" aria-haspopup="dialog" onClick={() => setShowProof(true)}
                className={`badge calibration-button finops-badge-${calibration.exact_match ? 'matched' : 'mismatch'}`}>
                {calibration.exact_match && <CircleCheck size={13} aria-hidden="true" />}
                {calibration.exact_match ? 'Q2 Calibrated:' : 'Q2 Calibration mismatch:'} <Money value={calibration.computed_net_vat} />
              </button>
            )}
            <button type="button" className="button primary ingest-button" disabled={disabled || included || !snapshot} onClick={() => { void ingest(); }}>
              {included ? <CircleCheck size={15} aria-hidden="true" /> : <ArrowDownToLine size={15} aria-hidden="true" />}
              {busy === 'ingest' ? 'Ingesting This Week…' : included ? 'This Week ingested' : 'Ingest This Week (1–4 Dec)'}
            </button>
          </div>
        </div>
      </header>
      <div className="navigation">
        <div className="shell nav-inner">
          <div role="tablist" aria-label="Console views">
            {tabs.map(({ id, label, Icon }, index) => (
              <button type="button" role="tab" className="tab" key={id} id={`tab-${id}`}
                aria-selected={tab === id} aria-controls={`page-${id}`} tabIndex={tab === id ? 0 : -1}
                onKeyDown={event => moveTab(event, index)} onClick={() => setTab(id)}>
                <Icon size={15} aria-hidden="true" />{label}
              </button>
            ))}
          </div>
          <div className="nav-status">
            {source?.mode === 'live' && <><span className="status-dot" /> API connected</>}
            {source?.mode === 'demo' && <Badge tone="warning">Offline demo</Badge>}
          </div>
        </div>
      </div>
      <main className="shell workspace">
        {source?.mode === 'demo' && <ConnectionNotice pending={disabled} retry={() => { void connect(); }} />}
        {failure && <ErrorNotice error={failure.error} retry={failure.refresh || !snapshot ? () => { void connect(); } : undefined} />}
        {feedback && <div className="notice success-notice" role="status"><CircleCheck size={17} aria-hidden="true" />{feedback}</div>}
        {connecting && !snapshot && <Loading label="Connecting to CloseOS…" />}
        {tabs.filter(item => item.id !== tab).map(({ id }) => (
          <div key={id} id={`page-${id}`} role="tabpanel" aria-labelledby={`tab-${id}`} hidden />
        ))}
        <div id={`page-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
          {tab === 'close' && <>
            <header className="page-heading">
              <div><h1>Close &amp; VAT return</h1><p>Larkhall Coffee Roasters Ltd</p></div>
              <div className="filing-heading-tools">
                <div className="period-label"><span>VAT period</span><strong className="num">Sep–Nov 2026</strong></div>
                {snapshot && source && <FilingExports key={source.mode} api={source.api} vat={snapshot.summary.vat_return}
                  offline={source.mode === 'demo'} disabled={disabled || Boolean(failure?.refresh)} />}
              </div>
            </header>
            {snapshot && <>
              {changed && <IngestDiff result={changed.result} previousBox4={changed.box4} previousOpen={changed.open} currentBox4={
                busy === 'ingest' || failure?.refresh ? undefined : snapshot.summary.vat_return.boxes.find(box => box.box === 4)?.amount_gbp
              } />}
              <Kpis data={snapshot.summary.kpis} />
              {source && <FilingChecklist api={source.api} included={included} summary={snapshot.summary}
                exceptions={snapshot.exceptions} revision={revision} refreshing={busy === 'ingest' || Boolean(failure?.refresh)} />}
              <div className="close-grid">
                <VatReturn vat={snapshot.summary.vat_return} onSelect={box => setSelection({ type: 'vat', box: box.box })} />
                <ExceptionQueue items={snapshot.exceptions} busy={disabled || Boolean(failure?.refresh)} activeId={busy}
                  onDecide={(id, action) => { void decide(id, action); }} onInspect={id => setSelection({ type: 'exception', id })} />
              </div>
            </>}
          </>}
          {source && tab === 'shield' && <TrustShield key={source.mode} api={source.api} />}
          {source && tab === 'advise' && <PocketFD key={source.mode} api={source.api} />}
          {source && tab === 'audit' && <AuditTrail key={source.mode} api={source.api} revision={revision} />}
          {tab === 'practice' && <PracticeQueue key={source?.mode} onOpenClose={() => {
            setTab('close');
            document.getElementById('tab-close')?.focus();
          }} />}
        </div>
      </main>
      {showProof && calibration && <CalibrationProof calibration={calibration} offline={source?.mode === 'demo'} onClose={() => setShowProof(false)} />}
      {source && selectedBox && <VatDrawer box={selectedBox} api={source.api} included={included}
        key={`${source.mode}-${selectedBox.box}-${included}`} onClose={() => setSelection(undefined)} />}
      {selectedException && <ExceptionDrawer item={selectedException} onClose={() => setSelection(undefined)} />}
    </>
  );
}
