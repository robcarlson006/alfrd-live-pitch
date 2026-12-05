import type { CSSProperties } from 'react';
import type { SceneProps } from './index.tsx';
import { rng } from './util.ts';
import './closeos-intro.css';

/**
 * closeos-intro: CloseOS as an isometric stack of four layers (the four-layers choreography, re-cut for CloseOS).
 *   title  — an empty base plate, ruled like a ledger, glows on the floor
 *   1      — the four slabs drop in one by one, from the ledger up: Deterministic Ledger → Multimodal Chase →
 *            Trust Shield → PQC Seal, each with its own texture and a one-line label
 *   2      — all four light together and a bracket holds them as one close; the seal on top turns gold
 *   3      — a beam rises from the stack: the hand-off to the proof
 * No figures: a picture of the product, not data.
 */

const CX = 290;
const W = 225; // half-width of a slab's top face
const D = W / 2; // half-depth: 2:1 isometric
const T = 42; // slab thickness
const STEP = 80;
const BASE_Y = 680; // top-face centre of the bottom slab

const LAYERS = [
  { key: 'ledger', name: 'Ledger', sub: 'Decimal · penny-exact' },
  { key: 'chase', name: 'Chase', sub: 'Voice · photos · WhatsApp' },
  { key: 'shield', name: 'Shield', sub: 'Injection · BEC fraud' },
  { key: 'seal', name: 'Seal', sub: 'FIPS 204 · ML-DSA-65' },
] as const;
type Layer = (typeof LAYERS)[number]['key'];

/** Maps a 100 × 100 square onto a slab's top face, so textures can be drawn flat and land in perspective. */
const topFace = (y: number) => `matrix(${W / 100} ${D / 100} ${-W / 100} ${D / 100} ${CX} ${y - D})`;

function Texture({ layer }: { layer: Layer }) {
  const rand = rng(layer.length * 131);
  switch (layer) {
    case 'ledger': // ruled rows with a right-aligned amount column
      return (
        <g className="ci-tex">
          {Array.from({ length: 7 }, (_, i) => (
            <g key={i}>
              <line x1="14" y1={16 + i * 11} x2={30 + rand() * 26} y2={16 + i * 11} />
              <line className="amt" x1={70 + rand() * 6} y1={16 + i * 11} x2="86" y2={16 + i * 11} />
            </g>
          ))}
        </g>
      );
    case 'chase': // a voice-note waveform
      return (
        <g className="ci-tex">
          {Array.from({ length: 15 }, (_, i) => {
            const h = 8 + rand() * 30;
            return <line key={i} x1={16 + i * 4.8} y1={50 - h} x2={16 + i * 4.8} y2={50 + h} />;
          })}
        </g>
      );
    case 'shield': { // a lattice of checks
      const pts = Array.from({ length: 9 }, (_, i) => [20 + (i % 3) * 30, 20 + Math.floor(i / 3) * 30]);
      return (
        <g className="ci-tex">
          {pts.flatMap(([x, y], i) => [
            i % 3 < 2 && <line key={`h${i}`} x1={x} y1={y} x2={x + 30} y2={y} />,
            i < 6 && <line key={`v${i}`} x1={x} y1={y} x2={x} y2={y + 30} />,
          ])}
          {pts.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="4" />)}
        </g>
      );
    }
    case 'seal': // a chain of hashed blocks round a seal
      return (
        <g className="ci-tex">
          <circle cx="50" cy="50" r="26" className="ring" />
          <circle cx="50" cy="50" r="16" className="ring" />
          {Array.from({ length: 8 }, (_, i) => {
            const a = (i / 8) * Math.PI * 2;
            return <rect key={i} x={50 + Math.cos(a) * 38 - 5} y={50 + Math.sin(a) * 38 - 5} width="10" height="10" />;
          })}
        </g>
      );
  }
}

function Slab({ layer, k, dropAt }: { layer: (typeof LAYERS)[number]; k: number; dropAt: number }) {
  const y = BASE_Y - k * STEP;
  const top = `${CX},${y - D} ${CX + W},${y} ${CX},${y + D} ${CX - W},${y}`;
  const left = `${CX - W},${y} ${CX},${y + D} ${CX},${y + D + T} ${CX - W},${y + T}`;
  const right = `${CX},${y + D} ${CX + W},${y} ${CX + W},${y + T} ${CX},${y + D + T}`;
  return (
    <g className={`ci-slab l-${layer.key}`} style={{ '--drop': `${dropAt}s`, '--k': k } as CSSProperties}>
      <polygon points={left} className="ci-left" />
      <polygon points={right} className="ci-right" />
      <polygon points={top} className="ci-top" />
      <g transform={topFace(y)}>
        <Texture layer={layer.key} />
      </g>
      <g className="ci-label">
        <line x1={CX + W + 8} y1={y + T / 2} x2={CX + W + 40} y2={y + T / 2} />
        <text className="ci-name" x={CX + W + 50} y={y + T / 2 + 2}>{layer.name}</text>
        <text className="ci-sub" x={CX + W + 50} y={y + T / 2 + 30}>{layer.sub}</text>
      </g>
    </g>
  );
}

export function CloseosIntro({ stage }: SceneProps) {
  const built = stage >= 1;
  const together = stage >= 2;
  const beam = stage >= 3;
  const topY = BASE_Y - 3 * STEP - D;
  return (
    <svg className={`closeos-intro${built ? ' built' : ''}${together ? ' together' : ''}${beam ? ' beam' : ''}`} viewBox="0 0 800 1000" preserveAspectRatio="xMidYMid meet">
      <defs>
        <radialGradient id="ci-floor">
          <stop offset="0" stopColor="#10B981" stopOpacity="0.22" />
          <stop offset="1" stopColor="#10B981" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="ci-beam" x1="0" y1="1" x2="0" y2="0">
          <stop offset="0" stopColor="#D4A853" stopOpacity="0.55" />
          <stop offset="1" stopColor="#D4A853" stopOpacity="0" />
        </linearGradient>
      </defs>

      <ellipse className="ci-floor" cx={CX} cy={BASE_Y + T + 30} rx={W * 1.5} ry={D * 1.1} fill="url(#ci-floor)" />
      <polygon className="ci-plate" points={`${CX},${BASE_Y + T + 10 - D} ${CX + W + 14},${BASE_Y + T + 10} ${CX},${BASE_Y + T + 10 + D + 7} ${CX - W - 14},${BASE_Y + T + 10}`} />

      {built && LAYERS.map((layer, k) => <Slab key={layer.key} layer={layer} k={k} dropAt={0.2 + k * 0.5} />)}

      {/* One close: a single bracket holds the whole stack. */}
      <path className="ci-bracket" pathLength={1} d={`M ${CX - W - 30} ${BASE_Y + T} L ${CX - W - 48} ${BASE_Y + T} L ${CX - W - 48} ${topY + D} L ${CX - W - 30} ${topY + D}`} />
      {together && (
        <text className="ci-one" x={CX - W - 64} y={(BASE_Y + T + topY + D) / 2} transform={`rotate(-90 ${CX - W - 64} ${(BASE_Y + T + topY + D) / 2})`}>One close, end to end</text>
      )}
      {beam && <rect className="ci-beam" x={CX - 40} y={40} width="80" height={topY - 40} fill="url(#ci-beam)" />}
    </svg>
  );
}
