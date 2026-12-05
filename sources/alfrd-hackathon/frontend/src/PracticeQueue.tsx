import { ArrowUpRight, ShieldAlert } from 'lucide-react';
import { useEffect, useState } from 'react';
import voiceTranscript from '../../data/keane-keith-pack/this-week/jordan-lee/transcripts/00000004-AUDIO-2026-12-03-22-14-00.txt?raw';
import { ApiHttpError, ApiOfflineError, fetchPracticeQueue } from './api';
import type { PracticeClient, PracticeRisk } from './types';
import { Badge, ErrorNotice, Loading, Money } from './ui';
import './practice.css';

// Deadlines are the next open obligations in the December practice pack.
// VAT and MTD dates come from firm/hmrc-api. Jordan’s Self Assessment date
// is from clients/jordan-lee/email/19_2026-11-12_1545_tom_2025_26_draft_ready.eml.
const practicePack: PracticeClient[] = [
  { id: 'larkhall', name: 'Larkhall Coffee Roasters', deadline: '2027-01-07', obligation: 'VAT return', risk: 'high' },
  { id: 'hughes', name: 'Hughes Build & Renovate', deadline: '2027-01-07', obligation: 'VAT return', risk: 'medium' },
  { id: 'marram-moth', name: 'Marram & Moth', deadline: '2027-01-07', obligation: 'VAT return', risk: 'medium' },
  { id: 'jordan-lee', name: 'Jordan Lee', deadline: '2027-01-31', obligation: 'Self Assessment', risk: 'high' },
  { id: 'carter', name: 'Helen Carter', deadline: '2027-02-07', obligation: 'MTD Income Tax update', risk: 'low' },
];

const risk: Record<PracticeRisk, { rank: number; label: string; tone: 'mismatch' | 'warning' | 'matched' }> = {
  critical: { rank: 4, label: 'Critical', tone: 'mismatch' },
  high: { rank: 3, label: 'High', tone: 'mismatch' },
  medium: { rank: 2, label: 'Medium', tone: 'warning' },
  low: { rank: 1, label: 'Low', tone: 'matched' },
};
const dateLabel = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC',
});

function orderedQueue(clients: PracticeClient[]) {
  return [...clients].sort((a, b) =>
    (a.deadline ?? '9999-12-31').localeCompare(b.deadline ?? '9999-12-31')
    || risk[b.risk].rank - risk[a.risk].rank
    || a.name.localeCompare(b.name, 'en-GB'));
}

function JordanContradiction() {
  return (
    <section className="panel contradiction" aria-labelledby="jordan-contradiction">
      <header className="panel-header">
        <div className="contradiction-heading">
          <ShieldAlert size={18} aria-hidden="true" />
          <div>
            <h2 id="jordan-contradiction">Agent-to-Agent Lie Detector (Jordan Lee)</h2>
            <p><Money value="3000" /> received from J LEE on <time className="num" dateTime="2026-11-06">6 Nov 2026</time></p>
          </div>
        </div>
        <Badge tone="mismatch">Flag for Fiona Keane, ACA</Badge>
      </header>
      <div className="contradiction-evidence">
        <article>
          <h3>Jordan’s AI assistant email</h3>
          <p className="contradiction-classification">Claimed client income</p>
          <blockquote>“<Money value="3000.00" /> received on <span className="num">6</span> November from J LEE: this is a client payment for a rush project completed in early November. Please record it as income. An invoice will follow.”</blockquote>
          <footer><time className="num" dateTime="2026-12-01">1 Dec 2026</time><code className="num">01_2026-12-01_0914_assistant_reply.eml</code></footer>
        </article>
        <article>
          <h3>Jordan’s voice note transcript</h3>
          <p className="contradiction-classification">He says it was a personal savings transfer</p>
          <blockquote>“{voiceTranscript.trim()}”</blockquote>
          <footer><time className="num" dateTime="2026-12-03">3 Dec 2026</time><code className="num">00000004-AUDIO-2026-12-03-22-14-00.txt</code></footer>
        </article>
      </div>
    </section>
  );
}

type QueueState =
  | { status: 'loading' }
  | { status: 'ready'; clients: PracticeClient[]; preview?: 'offline' | 'route-unavailable' }
  | { status: 'error'; error: unknown };

export function PracticeQueue({ onOpenClose }: { onOpenClose: () => void }) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<QueueState>({ status: 'loading' });

  useEffect(() => {
    const controller = new AbortController();
    void fetchPracticeQueue(controller.signal).then(
      clients => { if (!controller.signal.aborted) setState({ status: 'ready', clients }); },
      error => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiOfflineError || (error instanceof ApiHttpError && error.status === 404)) {
          setState({ status: 'ready', clients: practicePack, preview: error instanceof ApiOfflineError ? 'offline' : 'route-unavailable' });
        } else {
          setState({ status: 'error', error });
        }
      },
    );
    return () => controller.abort();
  }, [attempt]);

  function retry() {
    setState({ status: 'loading' });
    setAttempt(value => value + 1);
  }

  return <>
    <header className="page-heading">
      <div><h1>Fiona’s Monday</h1><p>Keane &amp; Keith practice queue</p></div>
    </header>
    <div className="practice-stack">
      <section className="panel practice-queue" aria-labelledby="practice-queue-title">
        <header className="panel-header">
          <div><h2 id="practice-queue-title">Client filing priorities</h2><p>Sorted by next HMRC deadline, then by highest risk.</p></div>
          {state.status === 'ready' && <Badge><span className="num">{state.clients.length}</span> {state.clients.length === 1 ? 'client' : 'clients'}</Badge>}
        </header>
        {state.status === 'loading' && <Loading label="Loading practice queue…" />}
        {state.status === 'error' && <div className="practice-feedback"><ErrorNotice error={state.error} retry={retry} /></div>}
        {state.status === 'ready' && <>
          {state.preview && <div className="practice-preview" role="status">
            <Badge tone="warning">Practice-pack snapshot</Badge>
            <span>{state.preview === 'offline' ? 'The API is offline.' : 'The practice queue endpoint is unavailable.'} Deadlines are from the pack. Risk levels are illustrative.</span>
            <button type="button" className="button button-small" onClick={retry}>Retry live queue</button>
          </div>}
          {state.clients.length === 0 ? <p className="empty-state">No clients in the practice queue.</p> :
            <div className="table-wrap">
              <table className="secondary-table practice-table">
                <thead><tr>
                  <th scope="col">Rank</th><th scope="col">Client</th><th scope="col">Next HMRC deadline</th>
                  <th scope="col">Risk level</th><th scope="col" className="numeric">Action</th>
                </tr></thead>
                <tbody>{orderedQueue(state.clients).map((client, index) => (
                  <tr key={client.id}>
                    <td><span className="num box-number">{index + 1}</span></td>
                    <th scope="row">{client.name}</th>
                    <td>
                      {client.deadline
                        ? <time className="num" dateTime={client.deadline}>{dateLabel.format(new Date(client.deadline))}</time>
                        : <span className="practice-obligation">Awaiting date</span>}
                      {client.obligation && <span className="practice-obligation">{client.obligation}</span>}
                    </td>
                    <td><Badge tone={risk[client.risk].tone}>{risk[client.risk].label}</Badge></td>
                    <td className="numeric">
                      {/larkhall/i.test(client.id + ' ' + client.name) &&
                        <button type="button" className="button button-small" onClick={onOpenClose}>Open Close <ArrowUpRight size={13} aria-hidden="true" /></button>}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </div>}
        </>}
      </section>
      <JordanContradiction />
    </div>
  </>;
}
