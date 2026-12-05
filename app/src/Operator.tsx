import { useCallback, useEffect, useRef, useState } from 'react';
import { judgeAnswers, JUDGE_TOPICS } from '../shared/judges.ts';
import { CLOSEOS_DEMO_TRIGGERS, elementCount, isDemoMode, isUnverified, resolveText, type ShowState, type SpineSlide } from '../shared/schema.ts';
import { LivePanel } from './LivePanel.tsx';
import { ChartLibrary } from './ChartLibrary.tsx';
import { isQaPaused, Teleprompter, TeleprompterRoute } from './Teleprompter.tsx';
import { useThumbs } from './thumbs.ts';
import { useSpeech, type Engine } from './useSpeech.ts';
import { useDatasets, useNavKeys, useShow } from './useShow.ts';
import './teleprompter.css';

function useNow(ms = 500) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

function MicMeter({ level }: { level: () => number }) {
  useNow(100); // re-render ten times a second
  return <meter className="op-meter" min={0} max={0.25} value={Math.min(0.25, level())} title="Microphone level" aria-label="Microphone level" />;
}

const editing = (target: EventTarget | null) => target instanceof Element
  && Boolean(target.closest('input, textarea, select, [contenteditable]:not([contenteditable=false])'));

function JudgeControls({ state, connected, listening, send }: {
  state: ShowState | null;
  connected: boolean;
  listening: boolean;
  send: ReturnType<typeof useShow>['send'];
}) {
  const [holding, setHolding] = useState(false);
  const source = useRef<number | string | null>(null);
  const ready = connected && Boolean(state) && !state?.backup;
  const asking = state?.mode === 'question';
  const canStart = ready && listening && !asking;
  const start = useCallback((who: number | string) => {
    if (!canStart || source.current !== null) return false;
    source.current = who;
    setHolding(true);
    send({ type: 'question', action: 'start' });
    return true;
  }, [canStart, send]);
  const release = useCallback((who: number | string | null, action: 'answer' | 'cancel') => {
    if (source.current === null || (who !== null && who !== source.current)) return;
    source.current = null;
    setHolding(false);
    if (connected) send({ type: 'question', action });
  }, [connected, send]);

  useEffect(() => {
    if (!ready || !listening) release(null, 'cancel');
  }, [ready, listening, release]);

  useEffect(() => {
    const down = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        release(null, 'cancel');
        return;
      }
      if (event.key.toLowerCase() !== 'q' || event.repeat || event.isComposing || event.metaKey || event.ctrlKey || event.altKey || editing(event.target)) return;
      if (start('q')) event.preventDefault();
    };
    const up = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'q') release('q', 'answer');
    };
    const blur = () => release(null, 'cancel');
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    window.addEventListener('blur', blur);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
      window.removeEventListener('blur', blur);
    };
  }, [start, release]);

  return (
    <div className="op-judge">
      <div className="op-judge-talk">
        <button
          type="button"
          className="primary"
          aria-pressed={holding}
          aria-describedby="op-ptt-help"
          disabled={!canStart && !holding}
          onPointerDown={(event) => {
            if (event.button === 0 && start(event.pointerId)) event.currentTarget.setPointerCapture(event.pointerId);
          }}
          onPointerUp={(event) => release(event.pointerId, 'answer')}
          onPointerCancel={(event) => release(event.pointerId, 'cancel')}
          onLostPointerCapture={(event) => release(event.pointerId, 'cancel')}
          onKeyDown={(event) => {
            if (event.key !== ' ' && event.key !== 'Enter') return;
            event.preventDefault();
            if (!event.repeat) start(event.key);
          }}
          onKeyUp={(event) => {
            if (event.key === ' ' || event.key === 'Enter') release(event.key, 'answer');
          }}
          onBlur={() => release(null, 'cancel')}
        >{holding ? 'Release to queue answer' : 'Hold to ask (Q)'}</button>
        <span id="op-ptt-help" className="op-meta">{listening ? 'Release when the judge finishes.' : 'Start the mic to capture questions.'}</span>
      </div>
      <div className="op-judge-label" id="op-judge-label">Judge Q&amp;A quick-fire</div>
      <div className="op-judge-buttons" role="group" aria-labelledby="op-judge-label">
        {JUDGE_TOPICS.map((topic) => (
          <button key={topic} type="button" title={judgeAnswers[topic].question} disabled={!ready || asking} onClick={() => send({ type: 'judge', topic })}>
            {judgeAnswers[topic].label}
          </button>
        ))}
      </div>
    </div>
  );
}

function ControlDesk() {
  const { state, spine, spineError, connected, clients, error, notice, send, ai, bank, answers } = useShow();
  const datasets = useDatasets();
  const [said, setSaid] = useState('');
  const thumb = useThumbs();
  const mic = useSpeech((text, final) => {
    send({ type: 'transcript', text, final, receivedAt: Date.now() });
  });
  useNavKeys(send, state, true);
  useEffect(() => {
    const backupKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'b' && !e.repeat && !e.defaultPrevented && !e.metaKey && !e.ctrlKey && !e.altKey
        && !e.isComposing && !editing(e.target)) {
        e.preventDefault();
        send({ type: 'backup', on: true });
      }
    };
    window.addEventListener('keydown', backupKey);
    return () => window.removeEventListener('keydown', backupKey);
  }, [send]);

  const cur = state && state.index >= 0 ? spine[state.index] : undefined;
  const total = state?.live ? elementCount(state.live) : 0;
  const onScript = cur && state?.live?.id === cur.id;
  const waitingFor = onScript && state && state.reveal < total ? cur.elementCues[state.reveal - 1]?.join('” or “') : null;
  const skipped = state?.skipped ?? [];
  const upNext = state ? spine.slice(state.index + 1).find((s) => !skipped.includes(s.id)) : undefined;
  const text = useCallback((t: string) => resolveText(t, datasets), [datasets]);
  const unverified = (s: SpineSlide) => isUnverified(s, datasets);
  const qaPaused = isQaPaused(state, ai);
  const demoMode = isDemoMode(state);
  const ready = connected && Boolean(state);
  const latestDemo = state?.demoDispatches?.at(-1);
  const demoFailure = latestDemo?.commands.find(({ ack }) => ack?.ok === false)?.ack;
  const demoDone = latestDemo?.commands.every(({ ack }) => ack?.ok);
  const demoStatus = !connected ? 'Server offline'
    : !latestDemo ? 'Ready'
    : demoFailure ? demoFailure.error || `Failed to run ${demoFailure.action.replaceAll('_', ' ')}`
    : demoDone ? 'Acknowledged'
    : 'Waiting for CloseOS';

  return (
    <div className="operator">
      <header className="op-top">
        <h2>CloseOS Operator</h2>
        <span className={`pill ${connected ? 'ok' : 'bad'}`}>Server {connected ? 'connected' : 'offline'}</span>
        <span className="pill">{clients} screens</span>
        <span className={`pill ${mic.listening ? 'ok' : mic.problem || mic.on ? 'bad' : ''}`}>
          Mic {mic.listening ? `on: ${mic.engine === 'deepgram' ? 'Deepgram' : 'Chrome'} (${mic.lang})` : mic.on ? 'connecting…' : 'off'}
        </span>
        <button type="button" disabled={!ready} title="Controls automatic speech cues. The mic stays ready for Judge Q&A."
          onClick={() => send({ type: 'autoCue', on: !state?.autoCue })}>
          {state?.autoCue ? 'Pause listening' : 'Resume listening'}
        </button>
        <button type="button" disabled={!ready || state?.backup} aria-pressed={demoMode}
          onClick={() => send({ type: 'demoMode', on: !demoMode })}>
          Free-Drive Demo Mode
        </button>
        <a className="pill link" href="/stage" target="_blank" rel="noreferrer">Open stage</a>
        <a className="pill link" href="/teleprompter" target="_blank" rel="noreferrer">Open teleprompter</a>
      </header>

      {state?.liveStatus && (
        <section className="op-closeos-status" aria-label="CloseOS Live Status">
          <strong>CloseOS Live Status</strong>
          <span className={`pill ${connected && state.liveStatus.connection === 'online' ? 'ok' : ''}`}>
            {connected && state.liveStatus.connection === 'online' ? 'Backend online' : 'Offline · Cached proof'}
          </span>
          <span>{state.liveStatus.client}</span>
          <span>{state.liveStatus.tests}</span>
          <span>{state.liveStatus.seal}</span>
          {connected && state.liveStatus.thisWeekIngested !== undefined && <span>{state.liveStatus.thisWeekIngested ? 'This Week ingested' : 'This Week awaiting ingestion'}</span>}
        </section>
      )}

      {error && <div className="op-error">{error}</div>}
      {spineError && <div className="op-error">Script not reloaded: {spineError}</div>}
      {notice && <div className="op-notice">{notice}</div>}

      <div className="op-workspace">
      <div className="op-controls">
      <section className="op-now">
        <div className="op-now-main">
          <div className="label">
            {onScript ? `Slide ${state!.index + 1} of ${spine.length}, ${cur.speaker}` : state?.live ? 'Extra slide' : 'Standby'}
            {onScript && unverified(cur) && <span className="tag-unverified">unverified</span>}
            {onScript && cur.optional && <span className="tag-optional">✂ optional</span>}
          </div>
          <div className="live-title">{state?.live ? text(state.live.title) : 'CloseOS stage on standby'}</div>
          {state?.live && (
            <div className="op-meta">
              Built {state.reveal} of {total} elements
              {waitingFor && !demoMode && <> · waiting for “{waitingFor}”</>}
            </div>
          )}
        </div>
        <div className="op-nav">
          <button disabled={!ready} onClick={() => send({ type: 'back' })}>Back</button>
          <button className="primary big" disabled={!ready} onClick={() => send({ type: 'next' })}>
            Next
          </button>
          <button disabled={!ready} onClick={() => send({ type: 'clear' })}>Standby</button>
          <button disabled={!ready} className={state?.backup ? 'primary' : 'danger'} onClick={() => send({ type: 'backup', on: !state?.backup })}>{state?.backup ? 'Resume live deck' : 'Panic fallback (B)'}</button>
          <div className="op-meta">→ or Space for next. ← for back.</div>
        </div>
      </section>

      <section className="op-judge op-autopilot" aria-label="CloseOS Autopilot">
        <div className="op-judge-talk">
          <strong className="op-judge-label">CloseOS Autopilot</strong>
          <span className={`pill ${demoFailure || !connected ? 'bad' : demoDone ? 'ok' : ''}`} role="status"
            aria-label={`CloseOS demo acknowledgement: ${demoStatus}`}>{demoStatus}</span>
        </div>
        <div className="op-judge-buttons">
          {CLOSEOS_DEMO_TRIGGERS.map(({ label, commands }) => (
            <button type="button" key={label} disabled={!ready || state?.backup}
              onClick={() => send({ type: 'demoActions', commands })}>{label}</button>
          ))}
        </div>
      </section>

      <LivePanel state={state} ai={ai} connected={connected} bank={bank} answers={answers} datasets={datasets} send={send} spine={spine} thumb={thumb}
        judgeControls={<JudgeControls state={state} connected={connected} listening={mic.listening} send={send} />} />
      <ChartLibrary spine={spine} datasets={datasets} connected={connected} send={send} />

      <section className="op-speech">
        <div className="op-mic">
          {mic.on ? (
            <button className="danger" onClick={mic.stop}>
              Stop mic
            </button>
          ) : (
            <button className="primary" onClick={mic.start}>
              Start mic
            </button>
          )}
          <label className="op-meta">
            Accent{' '}
            <select value={mic.lang} onChange={(e) => mic.changeLang(e.target.value as 'en-GB' | 'en-US')}>
              <option value="en-GB">English (UK)</option>
              <option value="en-US">English (US)</option>
            </select>
          </label>
          <label className="op-meta">
            Engine{' '}
            <select value={mic.engine} onChange={(e) => mic.changeEngine(e.target.value as Engine)}>
              <option value="deepgram">Deepgram</option>
              <option value="chrome" disabled={!mic.supported}>
                Chrome (backup)
              </option>
            </select>
          </label>
          {mic.on && mic.engine === 'deepgram' && <MicMeter level={mic.level} />}
          <span className="op-meta">{mic.device || 'Both engines need internet. Speak, and the deck follows.'}</span>
        </div>
        {mic.problem && <div className="op-error">{mic.problem}</div>}
        <div className="label">Heard since last cue</div>
        <div className="op-heard">
          {state?.heard || (mic.interim ? '' : '…')} {mic.interim && <span className="op-interim">{mic.interim}</span>}
        </div>
        {state?.lastCue && (
          <div className="op-meta">
            Last cue · “{state.lastCue.phrase}” → {state.lastCue.target}
            {state.lastCue.receivedAt !== undefined && <> · {state.lastCue.at - state.lastCue.receivedAt} ms from transcript receipt</>}
          </div>
        )}
        {!qaPaused && !demoMode && state?.autoCue && !state.backup && upNext && <div className="op-meta">Next slide listens for {upNext.cues.map((c) => `“${c}”`).join(', ')}</div>}
        <form
          className="op-sim"
          onSubmit={(e) => {
            e.preventDefault();
            if (said.trim()) send({ type: 'transcript', text: said, final: true, receivedAt: Date.now() });
            setSaid('');
          }}
        >
          <input value={said} onChange={(e) => setSaid(e.target.value)} placeholder="Or type what a presenter says to test the cues, then Enter" />
        </form>
      </section>

      <section>
        <div className="label">
          Script ({spine.length} slides). Click a row to go there; click a picture to show that slide fully built (for Q&amp;A). Untick ✂ slides to skip them.
        </div>
        <ol className="op-spine">
          {spine.map((s, i) => {
            const off = skipped.includes(s.id);
            return (
              <li key={s.id} className={`${i === state?.index ? 'active' : ''} ${off ? 'skipped' : ''}`} onClick={() => send({ type: 'goto', index: i })}>
                <button type="button" className="op-thumb" title={`Show slide ${i + 1} fully built`} onClick={(e) => { e.stopPropagation(); send({ type: 'goto', index: i, full: true }); }}>
                  {thumb(s.id) ? <img src={thumb(s.id)!} alt="" loading="lazy" /> : <span>{i + 1}</span>}
                </button>
                <span className="op-spine-speaker">
                  {i + 1}. {s.speaker}
                </span>
                <span className="op-spine-title">
                  {text(s.title)}
                  {unverified(s) && <span className="tag-unverified">unverified</span>}
                  {s.optional && (
                    <label className="tag-optional" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" checked={!off} onChange={(e) => send({ type: 'skip', id: s.id, on: !e.target.checked })} /> ✂ {off ? 'skipped' : 'in'}
                    </label>
                  )}
                </span>
                <span className="op-meta">
                  {s.layout} · {s.cues.join(' / ')}
                </span>
              </li>
            );
          })}
        </ol>
      </section>

      </div>
      <Teleprompter spine={spine} index={state?.index ?? -1} reveal={state?.reveal ?? 0} onScript={Boolean(onScript)}
        skipped={skipped} paused={qaPaused} cueActive={Boolean(state?.autoCue && !state.backup)} demoMode={demoMode}
        rehearsal={state?.rehearsal ?? null} connected={ready} resolve={text} send={send} />
      </div>
    </div>
  );
}

export function Operator() {
  return /^\/teleprompter\/?$/.test(window.location.pathname) ? <TeleprompterRoute /> : <ControlDesk />;
}
