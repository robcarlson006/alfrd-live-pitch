import { useEffect, useState } from 'react';
import type { Slide } from '../../shared/schema.ts';
import { CoreArray } from '../CoreArray.tsx';
import { SlideView, StatusPill } from '../Stage.tsx';
import { useDatasets } from '../useShow.ts';

/**
 * Rehearsal gallery: /stage?gallery steps through every bespoke scene without the backend or the spine, so the visual
 * lane can be checked on the projector before the script lands.
 *   ← →  previous / next point (the scene's `stage`)      ↑ ↓  previous / next scene      M  motion on / off
 * /stage?gallery=trust-shield&stage=2 opens straight onto a beat. The words on the left are rehearsal stand-ins only,
 * with no figures in them; the live spine (docs/script/spine.yaml) supplies the real title and points.
 */
export const galleryRequested = () => new URLSearchParams(location.search).has('gallery');

const PREVIEW: Omit<Slide, 'layout' | 'sources'>[] = [
  { id: 'hook-pain', title: 'Quarter-end is a mess', bullets: ['Bank exports, payouts, till splits and e-invoices', 'Nothing lines up with anything else', 'Somewhere in the pile, a fraud', 'And the founder asks why cash is down'] },
  { id: 'closeos-intro', title: 'Meet CloseOS', bullets: ['Four layers, built from the ledger up', 'Working as one close, end to end'] },
  { id: 'q2-calibration', title: 'First, prove it on a quarter HMRC already has', bullets: ['VAT on sales and VAT reclaimed', 'Net VAT, sales and purchases', 'Every box reconciles to the penny'] },
  { id: 'q3-reconciliation', title: 'Then close Q3, rule by rule', bullets: ['Roasted beans are zero-rated', 'Hot drinks are standard-rated', 'Exports outside the UK are zero-rated', 'And the invoice template changed mid-quarter'] },
  { id: 'this-week-chase', title: 'This week, the client sent a voice note', bullets: ['The voice note explains the ATM withdrawal', 'Two receipt photos clear two card lines', 'What is left goes in one message'] },
  { id: 'trust-shield', title: 'Then it caught two attacks', bullets: ['A supplier invoice tried to instruct the AI', 'A spoofed email tried to change bank details', 'And every bill is checked against its price list'] },
  { id: 'pqc-seal', title: 'Every figure is sealed', bullets: ['Each event is chained to the one before it', 'Signed with post-quantum cryptography', 'Change one penny and the seal breaks'] },
  { id: 'pocket-fd', title: 'Sales are up. Why is cash down?', bullets: ['Start with the quarter’s operating profit', 'Follow the cash out of the business', 'Land on the bank balance, exactly', 'Then test the wholesale deal before signing it'] },
  { id: 'practice-triage', title: 'Monday morning, across the practice', bullets: ['Five clients, one queue', 'Ranked by risk and deadline', 'A client’s AI assistant contradicts the client'] },
  { id: 'assure-ecosystem', title: 'Wherever the partner is', bullets: ['A voice that reads the books, never moves money', 'A native iPhone companion', 'Exceptions escalate on their own'] },
  { id: 'live-demo', title: 'CloseOS, live', bullets: [] },
  { id: 'close-mic-drop', title: 'Built by agents, verified by people', bullets: ['Four agents, four lanes, one main branch', 'Every test passing, zero floats for money', 'Everything you just watched was built and run by AI.'] },
];

export function SceneGallery() {
  const q = new URLSearchParams(location.search);
  const start = Math.max(0, PREVIEW.findIndex((p) => p.id === q.get('gallery')));
  const [idx, setIdx] = useState(start);
  const [stage, setStage] = useState(Number(q.get('stage') ?? 0) || 0);
  const [motion, setMotion] = useState(q.get('motion') !== 'off');
  const datasets = useDatasets();
  const p = PREVIEW[idx];
  const slide: Slide = { ...p, layout: 'statement', sources: [] };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') setStage((s) => Math.min(p.bullets.length, s + 1));
      if (e.key === 'ArrowLeft') setStage((s) => Math.max(0, s - 1));
      if (e.key === 'ArrowDown') (setIdx((i) => (i + 1) % PREVIEW.length), setStage(0));
      if (e.key === 'ArrowUp') (setIdx((i) => (i + PREVIEW.length - 1) % PREVIEW.length), setStage(0));
      if (e.key === 'm') setMotion((m) => !m);
      if (e.key === 'f') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [p.bullets.length]);

  useEffect(() => {
    const u = new URL(location.href);
    u.searchParams.set('gallery', p.id);
    u.searchParams.set('stage', String(stage));
    history.replaceState(null, '', u);
  }, [p.id, stage]);

  return (
    <div className={`stage${motion ? ' motion' : ' no-motion'}`}>
      <CoreArray buildKey={idx} compact />
      {/* Keyed by scene and stage-reset, so a scene replays from its title when you arrive on it. */}
      <div className="slide-shell" key={p.id}>
        <SlideView slide={slide} reveal={1 + stage} datasets={datasets} motion={motion} />
      </div>
      <StatusPill online datasets={datasets} />
    </div>
  );
}
