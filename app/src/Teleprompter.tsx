import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { isDemoMode, PITCH_TARGET_SECONDS, resolveText, type AiInfo, type ClientMsg, type Rehearsal, type ShowState, type SpineSlide } from '../shared/schema.ts';
import { cueMarks, type CueMark } from '../shared/cueMarks.ts';
import { useDatasets, useNavKeys, useShow } from './useShow.ts';

// Up/Down/Space scroll the script. Left/Right and the clicker's PageUp/PageDown are left to move the slides.
const scrollKeys = new Set(['ArrowUp', 'ArrowDown', 'Home', 'End', ' ']);
const SPEAKERS = ['Panshul', 'Gabriel', 'Clinton', 'Rob'] as const;
const SPEAKER_FILTERS = ['All', ...SPEAKERS] as const;
type SpeakerFilter = (typeof SPEAKER_FILTERS)[number];

const speakerKey = (name?: string) => name?.trim().toLowerCase().split(/\s+/)[0];

function speakerPreference(): SpeakerFilter {
  try {
    const selected = globalThis.localStorage?.getItem('closeos-speaker');
    return SPEAKER_FILTERS.find((name) => name === selected) ?? 'All';
  } catch {
    return 'All';
  }
}

export function isQaPaused(state: ShowState | null, ai: AiInfo | null) {
  return state?.mode === 'question' || Boolean(state?.live?.answer)
    || Boolean(state?.live?.id.startsWith('qa-')) || Boolean(state?.drafts.some((d) => d.kind === 'answer'))
    || ai?.busy === 'answer' || ai?.busy === 'research';
}

const formatClock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

function Pacing({ rehearsal, spine, skipped, activeSpeaker, connected, readOnly, send }: {
  rehearsal: Rehearsal | null;
  spine: SpineSlide[];
  skipped: string[];
  activeSpeaker?: string;
  connected: boolean;
  readOnly: boolean;
  send: (m: ClientMsg) => void;
}) {
  const startedAt = rehearsal?.startedAt ?? null;
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (startedAt === null) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [startedAt]);

  const elapsed = startedAt === null ? 0 : Math.max(0, (now - startedAt) / 1000);
  const remaining = Math.max(0, PITCH_TARGET_SECONDS - Math.floor(elapsed));
  const expiring = startedAt !== null && remaining <= 30;
  const slides = new Map(spine.map((slide) => [slide.id, speakerKey(slide.speaker)]));
  const words = SPEAKERS.map((speaker) => spine.reduce((sum, slide) => {
    if (speakerKey(slide.speaker) !== speakerKey(speaker) || skipped.includes(slide.id)) return sum;
    return sum + (slide.say?.match(/\S+/g)?.length ?? 0);
  }, 0));
  const totalWords = words.reduce((sum, count) => sum + count, 0);
  const spent = new Map<string, number>();
  if (rehearsal) {
    const end = Math.min(now, rehearsal.startedAt + PITCH_TARGET_SECONDS * 1000);
    rehearsal.entries.forEach(({ id, at }, index, entries) => {
      const speaker = slides.get(id);
      if (!speaker) return;
      const duration = Math.max(0, Math.min(end, entries[index + 1]?.at ?? end) - at);
      spent.set(speaker, (spent.get(speaker) ?? 0) + duration);
    });
  }
  return (
    <div className="tp-pacing">
      <div className="tp-time" data-expiring={expiring}>
        <time dateTime={`PT${remaining}S`}>{formatClock(remaining)}</time>
        <span>{remaining === 0 ? 'Time up' : expiring ? 'Final 30 seconds' : 'Pitch time left'}</span>
      </div>
      <progress aria-label="Pitch time elapsed" value={Math.min(elapsed, PITCH_TARGET_SECONDS)} max={PITCH_TARGET_SECONDS} />
      {!readOnly && (
        <button type="button" disabled={!connected} onClick={() => send({ type: 'rehearsal', action: startedAt === null ? 'start' : 'stop' })}>
          {startedAt === null ? 'Start pitch clock' : 'Stop & save run'}
        </button>
      )}
      <div className="tp-speaker-pacing" role="group" aria-label="Speaker time used and planned">
        {SPEAKERS.map((speaker, index) => {
          const key = speakerKey(speaker)!;
          const wordsBefore = words.slice(0, index).reduce((sum, count) => sum + count, 0);
          const budget = totalWords ? Math.round((wordsBefore + words[index]) / totalWords * PITCH_TARGET_SECONDS)
            - Math.round(wordsBefore / totalWords * PITCH_TARGET_SECONDS) : 0;
          const used = Math.floor((spent.get(key) ?? 0) / 1000);
          const active = key === activeSpeaker;
          return <div key={speaker} data-speaker={key} data-speaking={active} data-over={used > budget}>
            <span>{speaker}{active && <strong className="sr-only"> speaking</strong>}</span>
            <span aria-label={`${formatClock(used)} used of ${formatClock(budget)} planned`}>{formatClock(used)} / {formatClock(budget)}</span>
          </div>;
        })}
      </div>
    </div>
  );
}

type Style = '' | 'strong' | 'em';

/** "**bold** and *italic*" → the plain text, and the style of each character. */
function parse(text: string): { plain: string; styles: Style[] } {
  let plain = '';
  const styles: Style[] = [];
  text.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g).forEach((part, i) => {
    const style: Style = i % 2 === 0 ? '' : part.startsWith('**') ? 'strong' : 'em';
    const body = style === 'strong' ? part.slice(2, -2) : style === 'em' ? part.slice(1, -1) : part;
    plain += body;
    for (let k = 0; k < body.length; k++) styles.push(style);
  });
  return { plain, styles };
}

/** The script with its emphasis, and the trigger words marked: the slide's own trigger, each point's, and the next one heard for. */
function spokenLine(text: string, marks: CueMark[], next: number | null): ReactNode[] {
  const { plain, styles } = parse(text);
  const markAt = plain.split('').map(() => null as CueMark | null);
  for (const m of marks) for (let k = m.start; k < m.end; k++) markAt[k] = m;
  // Runs of one style inside [from, to): plain, bold or italic.
  const styled = (from: number, to: number) => {
    const parts: ReactNode[] = [];
    for (let k = from; k < to;) {
      let e = k + 1;
      while (e < to && styles[e] === styles[k]) e++;
      const t = plain.slice(k, e);
      parts.push(styles[k] === 'strong' ? <strong key={k}>{t}</strong> : styles[k] === 'em' ? <em key={k}>{t}</em> : <span key={k}>{t}</span>);
      k = e;
    }
    return parts;
  };
  // One box per trigger phrase, even when part of it is bold.
  const out: ReactNode[] = [];
  for (let k = 0; k < plain.length;) {
    const mark = markAt[k];
    let e = k + 1;
    while (e < plain.length && markAt[e] === mark) e++;
    if (mark) {
      const cls = `${mark.step < 0 ? 'cue-slide' : 'cue-point'}${mark.step === next ? ' cue-next' : ''}`;
      out.push(<mark key={k} className={cls} data-cue-step={mark.step} title={mark.step < 0 ? 'Brings this slide up' : 'Builds the next point'}>{styled(k, e)}</mark>);
    } else out.push(...styled(k, e));
    k = e;
  }
  return out;
}

function scrollToBeat(area: HTMLDivElement, target: HTMLElement | null, animate: boolean) {
  const top = target ? area.scrollTop + target.getBoundingClientRect().top - area.getBoundingClientRect().top - area.clientHeight * 0.16 : 0;
  const smooth = animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  area.scrollTo({ top: Math.max(0, top), behavior: smooth ? 'smooth' : 'instant' });
}

/**
 * The speaking script beside the controls. It follows the deck, shows the trigger words to lean on, and doubles as a
 * manual control: click any slide's script to jump there, or use ←/→ (or the clicker) when a cue isn't heard.
 * Cue listening carries on whatever is pressed. Full screen puts it on the presenter's laptop, big.
 */
export function Teleprompter({ spine, index, reveal, onScript, skipped, paused, cueActive, rehearsal, connected, demoMode = false, readOnly = false, standalone = false, resolve, send }: {
  spine: SpineSlide[];
  index: number;
  reveal: number; // elements built on the live slide
  onScript: boolean; // the live slide is spine[index] (not a Q&A slide covering it)
  skipped: string[];
  paused: boolean;
  cueActive: boolean;
  rehearsal: Rehearsal | null;
  connected: boolean;
  demoMode?: boolean;
  readOnly?: boolean;
  standalone?: boolean;
  resolve: (text: string) => string;
  send: (m: ClientMsg) => void;
}) {
  const root = useRef<HTMLElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const active = useRef<HTMLElement>(null);
  const followed = useRef<string | null>(null);
  const [full, setFull] = useState(false);
  const [speaker, setSpeaker] = useState(speakerPreference);
  const current = spine[index];
  const demoSlide = demoMode ? current ?? spine.find((slide) => slide.id === 'live-demo') : undefined;
  const visible = spine.map((slide, i) => ({ slide, i })).filter(({ slide, i }) =>
    demoMode ? slide === demoSlide : i === index || (slide.say && !skipped.includes(slide.id)));
  const positions = visible.map(({ slide }) => slide.id).join('\0');
  const nextOn = spine.findIndex((s, i) => i > index && !skipped.includes(s.id));
  const nextSpeaker = spine[nextOn]?.speaker;
  const handoff = current?.speaker && nextSpeaker && speakerKey(current.speaker) !== speakerKey(nextSpeaker) ? nextSpeaker : null;
  const marks = useMemo(() => new Map(spine.map((s) => [s.id, s.say ? cueMarks(parse(resolve(s.say)).plain, s.cues, s.elementCues) : []])), [spine, resolve]);

  // The trigger the deck is listening for now: this slide's next point, or once it is built, the next slide's own.
  const total = current ? 1 + current.elementCues.length : 0;
  const listening = !cueActive || paused || demoMode || (current && !onScript) ? null
    : current && reveal < total ? { id: current.id, step: reveal - 1 }
    : nextOn >= 0 ? { id: spine[nextOn].id, step: -1 } : null;

  useLayoutEffect(() => {
    const area = viewport.current;
    if (!area) return;
    if (paused && !demoMode) {
      area.scrollTo({ top: area.scrollTop, behavior: 'instant' });
      followed.current = null;
      return;
    }
    const id = (demoMode ? demoSlide?.id : current?.id) ?? '';
    const sameSlide = followed.current === id;
    const step = reveal - 1;
    const beat = sameSlide && !demoMode && step >= 0
      ? active.current?.querySelector<HTMLElement>(`[data-cue-step="${step}"]`)
        ?? active.current?.querySelector<HTMLElement>(`[data-cue-step="${step - 1}"]`)
      : null;
    scrollToBeat(area, beat ?? active.current, followed.current !== null);
    followed.current = id;
  }, [current?.id, demoSlide?.id, paused, positions, full, reveal, demoMode]);

  // Full screen fills the window at once, and also asks the browser for true full screen where it is allowed.
  // Esc (or the browser's own exit) leaves it.
  useEffect(() => {
    const onChange = () => { if (!document.fullscreenElement) setFull(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setFull(false); };
    document.addEventListener('fullscreenchange', onChange);
    window.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('fullscreenchange', onChange); window.removeEventListener('keydown', onKey); };
  }, []);

  const toggleFull = () => {
    if (full) {
      setFull(false);
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
      return;
    }
    setFull(true);
    viewport.current?.focus();
    root.current?.requestFullscreen?.().catch(() => {}); // not allowed here: the window-filling view still works
  };
  const noSpace = (event: React.KeyboardEvent) => {
    if (event.key === ' ') event.stopPropagation(); // Space on a button presses it; it must not also move the deck
  };

  return (
    <aside className={`teleprompter${full ? ' is-full' : ''}${standalone ? ' tp-standalone' : ''}`} aria-label="Teleprompter" ref={root}>
      <header>
        <div className="tp-location">
          <span className="tp-where">{current ? `Slide ${index + 1} of ${spine.length}` : 'Teleprompter'}</span>
          {current?.speaker && <span className="tp-speaker" data-speaker={speakerKey(current.speaker)}>{current.speaker}</span>}
        </div>
        <div className="teleprompter-actions">
          <span className="op-meta" role="status">{!connected ? 'Server offline' : paused ? 'Paused for Q&A' : demoMode || !cueActive ? 'Voice cues paused' : ''}</span>
          {(full || standalone) && !readOnly && (
            <>
              <button type="button" disabled={!connected} onKeyDown={noSpace} onClick={() => send({ type: 'back' })}>Back</button>
              <button type="button" disabled={!connected} className="primary" onKeyDown={noSpace} onClick={() => send({ type: 'next' })}>Next</button>
            </>
          )}
          <button
            type="button"
            disabled={(paused && !demoMode) || (!current && !demoSlide)}
            onKeyDown={noSpace}
            onClick={() => {
              if (viewport.current) scrollToBeat(viewport.current, active.current, true);
            }}
          >
            Current slide
          </button>
          <button type="button" onKeyDown={noSpace} onClick={toggleFull}>{full ? 'Exit full screen' : 'Full screen'}</button>
        </div>
      </header>
      <Pacing rehearsal={rehearsal} spine={spine} skipped={skipped} activeSpeaker={onScript && !paused ? speakerKey(current?.speaker) : undefined}
        connected={connected} readOnly={readOnly} send={send} />
      <div className="tp-people">
        <div className="tp-filter" role="group" aria-label="Highlight My Lines">
          <span>Highlight My Lines</span>
          {SPEAKER_FILTERS.map((name) => (
            <button key={name} type="button" aria-pressed={name === speaker} onClick={() => {
              setSpeaker(name);
              try { localStorage.setItem('closeos-speaker', name); } catch { /* browser storage unavailable */ }
            }}>{name}</button>
          ))}
        </div>
        {handoff && !demoMode && <div role="status" className="tp-handoff">
          <span>UP NEXT:</span><span className="tp-speaker" data-speaker={speakerKey(handoff)}>{handoff}</span>
        </div>}
      </div>
      {demoMode && <div className="tp-demo-banner" role="status">FREE-DRIVE DEMO MODE</div>}
      <div
        className="teleprompter-scroll"
        ref={viewport}
        tabIndex={0}
        aria-label="Speaking script"
        onKeyDown={(event) => {
          if (scrollKeys.has(event.key)) event.stopPropagation();
        }}
      >
        {demoMode && !demoSlide && (
          <section>
            <h3>Live demo talking points</h3>
            <p>Trace a VAT box to the source. Ingest This Week, then review Trust Shield. Open Pocket FD and change the Steamline payment terms.</p>
          </section>
        )}
        {!demoMode && !spine.length && <p className="tp-empty">Speaking script unavailable.</p>}
        {visible.map(({ slide, i }) => {
          const isCurrent = slide === (demoMode ? demoSlide : current);
          const next = listening?.id === slide.id ? listening.step : null;
          const canJump = connected && !readOnly && !isCurrent;
          const dim = speaker !== 'All' && speakerKey(slide.speaker) !== speakerKey(speaker);
          return (
            <section
              key={slide.id}
              ref={isCurrent ? active : null}
              aria-current={isCurrent ? 'step' : undefined}
              className={canJump ? 'tp-jump' : undefined}
              data-speaker={speakerKey(slide.speaker)}
              data-dimmed={dim || undefined}
              data-highlighted={(speaker !== 'All' && !dim) || undefined}
              title={canJump ? `Jump to slide ${i + 1}` : undefined}
              onClick={canJump ? () => {
                if (!window.getSelection()?.toString()) send({ type: 'goto', index: i });
              } : undefined}
            >
              <h3>
                {slide.speaker && <span className="tp-speaker" data-speaker={speakerKey(slide.speaker)}>{slide.speaker}</span>}
                <span>{i + 1}. {resolve(slide.title)}</span>
              </h3>
              {slide.say ? <p>{spokenLine(resolve(slide.say), marks.get(slide.id) ?? [], next)}</p>
                : demoMode && slide.bullets.length ? <p>{slide.bullets.map(resolve).join('\n')}</p>
                : <span className="op-meta">No speaking notes</span>}
            </section>
          );
        })}
      </div>
    </aside>
  );
}

export function TeleprompterRoute() {
  const { state, spine, spineError, connected, ai, send, readOnly } = useShow({ prompter: true });
  const datasets = useDatasets();
  const resolve = useCallback((text: string) => resolveText(text, datasets), [datasets]);
  const index = state?.index ?? -1;
  useNavKeys(send, state, false, !readOnly);

  return (
    <main className="operator tp-page">
      {spineError && <div className="op-error" role="status">{spineError}</div>}
      <Teleprompter
        standalone readOnly={readOnly} spine={spine} index={index} reveal={state?.reveal ?? 0}
        onScript={Boolean(state?.live && state.live.id === spine[index]?.id)}
        skipped={state?.skipped ?? []} paused={isQaPaused(state, ai)}
        cueActive={Boolean(state?.autoCue && !state.backup)} demoMode={isDemoMode(state)}
        rehearsal={state?.rehearsal ?? null} connected={connected}
        resolve={resolve} send={send}
      />
    </main>
  );
}
