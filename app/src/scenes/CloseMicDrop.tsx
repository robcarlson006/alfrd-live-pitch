import type { CSSProperties } from 'react';
import { Figures } from '../Figures.tsx';
import type { SceneProps } from './index.tsx';
import { BUILD, BUILD_KEY, val } from './closeos-data.ts';
import './close-mic-drop.css';

/**
 * close-mic-drop: the build itself as the proof (the Recommendation / Close finale, re-cut as a git graph).
 *   1 — four agent lanes run side by side, commits landing on each in parallel, then all four merge into main
 *   2 — the proof tiles: tests passing, zero floats for money, disjoint lanes (a merge-conflict count only if
 *       data/clean supplies one: it is not in the verified figures)
 *   3 — the closing line: Stage.tsx zooms the slide's last point to the centre and the deck ends on it
 * Lanes and owners from SPEC.md §3; the test count from AGENTS.md (or data/clean closeos_build).
 */
const LANES = [
  { who: 'Antigravity', role: 'Coordinator · contract & merge' },
  { who: 'Claude Code', role: 'Decimal close engine · Trust Shield' },
  { who: 'Codex CLI', role: 'FinOps React console' },
  { who: 'Devin Max', role: 'Parsers · integrations · PQC' },
];
const Y0 = 120, GAP = 120, X0 = 40, XM = 600, XE = 760;

export function CloseMicDrop({ stage, motion, datasets }: SceneProps) {
  const passed = val(datasets, BUILD_KEY, 'Tests passed', 'value', BUILD.testsPassed);
  const total = val(datasets, BUILD_KEY, 'Tests total', 'value', BUILD.testsTotal);
  const conflicts = datasets?.[BUILD_KEY]?.series['Merge conflicts']?.[0];
  const mainY = Y0 + 1.5 * GAP;
  return (
    <div className={`co md s${Math.min(stage, 3)}`}>
      <svg className="md-graph" viewBox="0 0 800 620" preserveAspectRatio="xMidYMid meet">
        <text className="md-head" x={X0} y="40">Four agents · four lanes · one main</text>
        {LANES.map((l, i) => {
          const y = Y0 + i * GAP;
          return (
            <g key={l.who} className="md-lane" style={{ '--d': `${0.2 + i * 0.15}s` } as CSSProperties}>
              <text className="md-who" x={X0} y={y - 18}>{l.who}</text>
              <text className="md-role" x={X0 + 150} y={y - 18}>{l.role}</text>
              <path className="md-line co-draw" pathLength={1} d={`M ${X0} ${y} L ${XM - 120} ${y} C ${XM - 40} ${y} ${XM - 60} ${mainY} ${XM} ${mainY}`} style={{ '--d': `${0.3 + i * 0.15}s` } as CSSProperties} />
              {[0, 1, 2, 3].map((k) => (
                <circle key={k} className="md-commit co-pop" cx={X0 + 60 + k * 105 + (i % 2) * 40} cy={y} r="8" style={{ '--d': `${0.8 + k * 0.35 + i * 0.08}s` } as CSSProperties} />
              ))}
            </g>
          );
        })}
        {stage >= 1 && (
          <g className="md-main">
            <path className="md-main-line co-draw" pathLength={1} d={`M ${XM} ${mainY} L ${XE} ${mainY}`} style={{ '--d': '2.4s' } as CSSProperties} />
            <circle className="md-merge co-pop" cx={XM} cy={mainY} r="14" style={{ '--d': '2.3s' } as CSSProperties} />
            <text className="md-main-label co-fade" x={XE} y={mainY - 26} textAnchor="end" style={{ '--d': '2.8s' } as CSSProperties}>main</text>
          </g>
        )}
      </svg>

      {stage >= 2 && (
        <div className="md-tiles">
          <div className="md-tile co-in ok" style={{ '--d': '0.2s' } as CSSProperties}>
            <span className="md-n co-mono"><Figures text={`${passed}/${total}`} at={0.2} motion={motion} /></span>
            <span className="co-label">tests passing</span>
          </div>
          <div className="md-tile co-in" style={{ '--d': '0.5s' } as CSSProperties}>
            <span className="md-n co-mono">0</span>
            <span className="co-label">floats for money · Decimal only</span>
          </div>
          <div className="md-tile co-in" style={{ '--d': '0.8s' } as CSSProperties}>
            {typeof conflicts === 'number' ? (
              <>
                <span className="md-n co-mono">{conflicts}</span>
                <span className="co-label">merge conflicts</span>
              </>
            ) : (
              <>
                <span className="md-n md-word">Disjoint</span>
                <span className="co-label">file ownership per lane</span>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
