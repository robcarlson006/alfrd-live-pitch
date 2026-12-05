import { useCallback, useEffect, useRef, useState } from 'react';
import { CloseOsDemoAck, demoActionsBetween, type ClientMsg, type CloseOsDemoCommand, type ShowState } from '../../shared/schema.ts';
import type { SceneProps } from './index.tsx';
import './live-demo.css';

/**
 * The real CloseOS app, live inside the deck, so the demo never Alt-Tabs out of the show.
 *
 * Stage owns one frame across scripted demos and Free-Drive. The gallery can also render an independent preview.
 *
 * Reliability: before showing the frame the app is probed (a no-cors fetch with a timeout, re-tried every few seconds).
 * If it can't be reached, or the URL points back at this pitch app (which also runs on port 5173 by default, and would
 * otherwise embed itself), a fallback card says so plainly and the show goes on.
 */
export const CLOSEOS_URL: string = import.meta.env.VITE_CLOSEOS_URL || 'http://127.0.0.1:5176';

const PROBE_MS = 2500;
const RETRY_MS = 5000;
const ACK_MS = 8000;
const LOCAL = new Set(['localhost', '127.0.0.1', '[::1]', '::1']);

type Health = 'checking' | 'up' | 'down' | 'self' | 'bad-url';

function target(raw?: string): URL | null {
  try {
    const u = new URL(raw?.trim() || CLOSEOS_URL, location.href);
    if (LOCAL.has(u.hostname) && !LOCAL.has(location.hostname)) {
      u.hostname = location.hostname;
      if (u.port === '5173') u.port = '5176';
    }
    return u;
  } catch {
    return null;
  }
}

/** True when the URL is this pitch app itself (same port on a loopback name, or the same origin). */
function isSelf(u: URL): boolean {
  if (u.origin === location.origin) return true;
  const port = (x: { port: string; protocol: string }) => x.port || (x.protocol === 'https:' ? '443' : '80');
  return LOCAL.has(u.hostname) && LOCAL.has(location.hostname) && port(u) === port(location);
}

async function probe(u: URL): Promise<boolean> {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), PROBE_MS);
  try {
    await fetch(u.href, { mode: 'no-cors', cache: 'no-store', signal: ctl.signal });
    return true; // an opaque response still means something answered
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

type FrameCommand = { command: CloseOsDemoCommand; requestId?: string };
type SentCommand = { action: CloseOsDemoCommand['action']; timer: number };

export function LiveFrame({ label = 'CloseOS', active = true, onReady, state, send }: {
  label?: string;
  active?: boolean;
  onReady?: (ready: boolean) => void;
  state?: ShowState | null;
  send?: (message: ClientMsg) => void;
}) {
  const url = target((state as { demoUrl?: string } | null | undefined)?.demoUrl);
  const [health, setHealth] = useState<Health>(!url ? 'bad-url' : isSelf(url) ? 'self' : 'checking');
  const [nonce, setNonce] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [full, setFull] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const previousBatches = useRef<Set<string> | null>(null);
  const queued = useRef<FrameCommand[]>([]);
  const inFlight = useRef(new Map<string, SentCommand>());

  const check = useCallback(async () => {
    if (!url) {
      setHealth('bad-url');
      return;
    }
    if (isSelf(url)) {
      setHealth('self');
      return;
    }
    setHealth((h) => (h === 'up' ? h : 'checking'));
    setHealth((await probe(url)) ? 'up' : 'down');
  }, [url?.href]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!active && document.fullscreenElement === box.current) void document.exitFullscreen().catch(() => {});
  }, [active]);
  useEffect(() => {
    void check();
  }, [check, nonce]);
  useEffect(() => {
    onReady?.(loaded && health === 'up');
  }, [health, loaded, onReady]);
  // While unreachable, keep trying quietly: the app may still be starting.
  useEffect(() => {
    if (health !== 'down') return;
    const t = setInterval(check, RETRY_MS);
    return () => clearInterval(t);
  }, [health, check]);

  useEffect(() => {
    const onFs = () => setFull(document.fullscreenElement === box.current);
    document.addEventListener('fullscreenchange', onFs);
    return () => document.removeEventListener('fullscreenchange', onFs);
  }, []);

  const origin = url?.origin;
  useEffect(() => {
    if (!send) return;
    const sent = inFlight.current;
    const onMessage = (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== origin) return;
      const parsed = CloseOsDemoAck.safeParse(event.data);
      if (!parsed.success) return;
      const ack = parsed.data;
      const requestId = ack.requestId ?? [...sent].find(([, item]) => item.action === ack.action)?.[0];
      const pending = requestId && sent.get(requestId);
      if (!requestId || !pending || pending.action !== ack.action) return;
      window.clearTimeout(pending.timer);
      sent.delete(requestId);
      send({ ...ack, requestId });
    };
    window.addEventListener('message', onMessage);
    return () => {
      window.removeEventListener('message', onMessage);
      for (const { timer } of sent.values()) window.clearTimeout(timer);
      sent.clear();
    };
  }, [origin, send]);

  useEffect(() => {
    if (!state || !send) return;
    const batches = state.demoDispatches ?? [];
    const previous = previousBatches.current;
    const additions = previous
      ? batches.filter(({ id }) => !previous.has(id))
      : batches.filter((batch) => batch.liveSince === state.liveSince && (!batch.manual || state.demoPreview));
    previousBatches.current = new Set(batches.map(({ id }) => id));

    const valid = new Set(batches.flatMap(({ commands }) => commands.map(({ requestId }) => requestId)));
    queued.current = state.backup ? [] : queued.current.filter(({ requestId }) => !requestId || valid.has(requestId));
    if (state.backup) return;
    if (!previous && !additions.length && state.live && !state.demoMode) {
      queued.current.push(...demoActionsBetween(state.live, 0, state.reveal).map((command) => ({ command })));
    }
    queued.current.push(...additions.flatMap(({ commands }) => commands));

    const targetWindow = frame.current?.contentWindow;
    if (!loaded || !targetWindow) return;
    for (const { command, requestId } of queued.current) {
      if (requestId) {
        const { action } = command;
        const timer = window.setTimeout(() => {
          inFlight.current.delete(requestId);
          send({ type: 'CLOSEOS_DEMO_ACK', requestId, action, ok: false, error: 'CloseOS did not acknowledge this action' });
        }, ACK_MS);
        inFlight.current.set(requestId, { action, timer });
      }
      targetWindow.postMessage(requestId ? { ...command, requestId } : command, '*');
    }
    queued.current = [];
  }, [loaded, send, state]);

  const reload = () => {
    setLoaded(false);
    setNonce((n) => n + 1);
  };

  const toggleFull = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else box.current?.requestFullscreen().catch(() => {});
  };

  return (
    <div className={`live-frame h-${health}`} ref={box}>
      <div className="lf-bar">
        <span className={`lf-badge${health === 'up' ? ' on' : ''}`}>
          <span className="lf-dot" />
          Live app · {label}
        </span>
        <span className="lf-url">{url?.host ?? CLOSEOS_URL}</span>
        <span className="lf-actions">
          <button type="button" onClick={reload}>Reload</button>
          <a href={url?.href ?? CLOSEOS_URL} target="_blank" rel="noreferrer">Open in new tab</a>
          <button type="button" onClick={toggleFull}>{full ? 'Exit fullscreen' : 'Fullscreen'}</button>
        </span>
      </div>
      <div className="lf-view">
        {health === 'up' && url ? (
          <iframe
            key={nonce}
            ref={frame}
            src={url.href}
            title={`${label} live app`}
            onLoad={() => setLoaded(true)}
            allow="microphone; autoplay; clipboard-read; clipboard-write; fullscreen"
            allowFullScreen
          />
        ) : (
          <div className="lf-fallback">
            {health === 'checking' && <p className="lf-msg">Connecting to {url?.host}…</p>}
            {health === 'down' && (
              <>
                <p className="lf-title">CloseOS isn’t answering at {url?.host}</p>
                <p className="lf-msg">Start the CloseOS frontend, or carry on: the walkthrough slides cover every step. Retrying every few seconds.</p>
                <button type="button" onClick={reload}>Retry now</button>
              </>
            )}
            {health === 'self' && (
              <>
                <p className="lf-title">The live-app URL points at this pitch app</p>
                <p className="lf-msg">Run CloseOS on another port and set VITE_CLOSEOS_URL in app/.env (for example http://127.0.0.1:5174), then rebuild.</p>
              </>
            )}
            {health === 'bad-url' && <p className="lf-title">VITE_CLOSEOS_URL is not a valid URL</p>}
          </div>
        )}
      </div>
    </div>
  );
}

/** `live-demo` slide: the framed app fills the slide (its title and points stay on the operator's screen). */
export function LiveDemo(_props: SceneProps) {
  return <LiveFrame />;
}
