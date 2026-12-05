import { useCallback, useEffect, useRef, useState } from 'react';
import type { SceneProps } from './index.tsx';
import './live-demo.css';

/**
 * The real CloseOS app, live inside the deck, so the demo never Alt-Tabs out of the show.
 *
 * `live-demo` (a spine slide) fills the slide with the framed app. The same frame is used by the `demoMode` overlay in
 * Stage.tsx, which the operator can pop over any slide. The frame's bar: a LIVE APP badge, Reload, Open in New Tab (the
 * safety hatch if the frame misbehaves) and Fullscreen / Exit.
 *
 * Reliability: before showing the frame the app is probed (a no-cors fetch with a timeout, re-tried every few seconds).
 * If it can't be reached, or the URL points back at this pitch app (which also runs on port 5173 by default, and would
 * otherwise embed itself), a fallback card says so plainly and the show goes on.
 */
export const CLOSEOS_URL: string = import.meta.env.VITE_CLOSEOS_URL || 'http://127.0.0.1:5173';

const PROBE_MS = 2500;
const RETRY_MS = 5000;
const LOCAL = new Set(['localhost', '127.0.0.1', '[::1]', '::1']);

type Health = 'checking' | 'up' | 'down' | 'self' | 'bad-url';

function target(): URL | null {
  try {
    return new URL(CLOSEOS_URL, location.href);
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

export function LiveFrame({ label = 'CloseOS', onClose }: { label?: string; onClose?: () => void }) {
  const url = target();
  const [health, setHealth] = useState<Health>(!url ? 'bad-url' : isSelf(url) ? 'self' : 'checking');
  const [nonce, setNonce] = useState(0);
  const [full, setFull] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const check = useCallback(async () => {
    if (!url || isSelf(url)) return;
    setHealth((h) => (h === 'up' ? h : 'checking'));
    setHealth((await probe(url)) ? 'up' : 'down');
  }, [url?.href]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    check();
  }, [check, nonce]);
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
          <button type="button" onClick={() => setNonce((n) => n + 1)}>Reload</button>
          <a href={url?.href ?? CLOSEOS_URL} target="_blank" rel="noreferrer">Open in new tab</a>
          <button type="button" onClick={toggleFull}>{full ? 'Exit fullscreen' : 'Fullscreen'}</button>
          {onClose && <button type="button" className="lf-close" onClick={onClose} aria-label="Close live app">Close</button>}
        </span>
      </div>
      <div className="lf-view">
        {health === 'up' && url ? (
          <iframe
            key={nonce}
            src={url.href}
            title={`${label} live app`}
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
                <button type="button" onClick={() => setNonce((n) => n + 1)}>Retry now</button>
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
