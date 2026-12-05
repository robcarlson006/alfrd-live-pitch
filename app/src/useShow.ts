import { useCallback, useEffect, useRef, useState } from 'react';
import type { AiInfo, ClientMsg, Dataset, Draft, ServerMsg, ShowState, SpineSlide } from '../shared/schema.ts';

/** Live connection to the backend. Reconnects forever with backoff, so a server restart or Wi-Fi blip heals itself. */
export function useShow({ prompter = false }: { prompter?: boolean } = {}) {
  const [state, setState] = useState<ShowState | null>(null);
  const [spine, setSpine] = useState<SpineSlide[]>([]);
  const [spineError, setSpineError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [ai, setAi] = useState<AiInfo | null>(null);
  const [bank, setBank] = useState<Extract<ServerMsg, { type: 'state' }>['bank']>([]);
  const [answers, setAnswers] = useState<Draft[]>([]);
  const [clients, setClients] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [readOnly, setReadOnly] = useState(prompter);
  const readOnlyRef = useRef(prompter);
  const ws = useRef<WebSocket | null>(null);

  useEffect(() => {
    let retry = 0;
    let timer: ReturnType<typeof setTimeout>;
    let closed = false;
    const connect = () => {
      const path = prompter ? '/prompter-ws' : '/ws';
      const sock = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${path}`);
      ws.current = sock;
      sock.onopen = () => {
        retry = 0;
        setConnected(true);
      };
      sock.onmessage = (e) => {
        const msg: ServerMsg = JSON.parse(e.data);
        if (msg.type === 'state') {
          readOnlyRef.current = msg.readOnly ?? false;
          setReadOnly(readOnlyRef.current);
          setState(msg.state);
          setSpine(msg.spine);
          setSpineError(msg.spineError);
          setClients(msg.clients);
          setAi(msg.ai);
          setBank(msg.bank);
          setAnswers(msg.answers ?? []);
        } else if (msg.type === 'saved') setNotice(`Rehearsal saved to ${msg.file}`);
        else if (msg.type === 'error') setError(msg.message);
      };
      sock.onclose = () => {
        readOnlyRef.current = prompter;
        setReadOnly(prompter);
        setConnected(false);
        if (!closed) timer = setTimeout(connect, Math.min(4000, 250 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws.current?.close();
    };
  }, [prompter]);

  const send = useCallback((msg: ClientMsg) => {
    if (readOnlyRef.current) return;
    setError(null);
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify(msg));
    else setError('Server offline');
  }, []);

  return { state, spine, spineError, connected, clients, error, notice, send, ai, bank, answers, readOnly };
}

/** Clicker and keyboard control. Presentation clickers send PageDown/PageUp (or arrows). */
export function useNavKeys(send: (m: ClientMsg) => void, state: ShowState | null, operator = false, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target instanceof Element ? e.target : null;
      if (e.defaultPrevented || e.isComposing || e.metaKey || e.ctrlKey || e.altKey || target?.closest('input, textarea, select, [contenteditable]:not([contenteditable=false])')) return;
      if (e.key === ' ' && target?.closest('button, summary, a')) return;
      if (['ArrowRight', 'PageDown', ' '].includes(e.key)) send({ type: 'next' });
      else if (['ArrowLeft', 'PageUp'].includes(e.key)) send({ type: 'back' });
      else if (e.repeat) return;
      else if (!operator && e.key === 'q') send({ type: 'question', action: state?.mode === 'question' ? 'answer' : 'start' });
      else if (operator && e.key === 'a' && state?.drafts[0]) send({ type: 'draft', action: 'show', id: state.drafts[0].id });
      else if (operator && e.key === 'x' && state?.drafts[0]) send({ type: 'draft', action: 'reject', id: state.drafts[0].id });
      else if (e.key === 'r') send({ type: 'resume' });
      else if (e.key === 'm' && state) send({ type: 'setting', key: 'motion', on: !state.motion });
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
}

export function useDatasets() {
  const [datasets, setDatasets] = useState<Record<string, Dataset>>({});
  useEffect(() => {
    fetch('/api/datasets')
      .then((r) => r.json())
      .then(setDatasets)
      .catch(() => {}); // shortcut: no retry; a stage refresh reloads them
  }, []);
  return datasets;
}
