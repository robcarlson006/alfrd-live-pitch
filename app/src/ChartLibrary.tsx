import { useMemo, useState } from 'react';
import { unitOf, type ChartSpec, type ClientMsg, type Dataset, type Slide, type SpineSlide } from '../shared/schema.ts';
import { chartCitation } from './Chart.tsx';

/**
 * Every chart we can show, one click from the stage: each chart already in the script (same spec, so it is known to
 * render well), then every other dataset in data/clean.
 * The data is looked up by key as always; nothing here types a number.
 */
type Item = { key: string; title: string; chart: ChartSpec; dataset: Dataset; from: string };

const TIME = /^(FY|Q[1-4]|\d{4})/;
/** Stage titles may not contain typed numbers (except years and FY labels): drop them from dataset titles. */
export const libTitle = (t: string) =>
  t.replace(/\s*\([^)]*\d[^)]*\)/g, '')
    .replace(/(^|\s)(?!(?:19|20)\d\d\b)(?!FY\d)(?!Q[1-4]\b)[\w.-]*\d[\w.%-]*,?/g, '$1')
    .replace(/,?\s+(out of|of|at)\s*$/i, '')
    .replace(/\s{2,}/g, ' ').trim();
export function generic(d: Dataset): ChartSpec {
  const names = Object.keys(d.series);
  const mixedUnits = new Set(names.map((name) => unitOf(d, name))).size > 1;
  const timeline = d.x.length >= 6 && d.x.every((x) => TIME.test(x));
  if (mixedUnits || (names.length >= 3 && !timeline)) {
    return { type: 'bar', display: 'table', datasetKey: d.key, series: names.slice(0, 5) };
  }
  return { type: timeline ? 'line' : 'bar', datasetKey: d.key, series: names.slice(0, timeline ? 3 : 2) };
}

export function ChartLibrary({ spine, datasets, connected, send }: { spine: SpineSlide[]; datasets: Record<string, Dataset>; connected: boolean; send: (m: ClientMsg) => void }) {
  const [q, setQ] = useState('');
  const items = useMemo(() => {
    const out: Item[] = [];
    const seen = new Set<string>();
    for (const s of spine) {
      if (!s.chart) continue;
      const dataset = datasets[s.chart.datasetKey];
      if (!dataset) continue;
      const id = JSON.stringify(s.chart);
      if (seen.has(id)) continue;
      seen.add(id);
      out.push({ key: `lib-${s.id}`, title: libTitle(dataset.title) || 'CloseOS figures', chart: s.chart, dataset, from: s.id });
    }
    const used = new Set(out.map((i) => i.chart.datasetKey));
    for (const dataset of Object.values(datasets).sort((a, b) => a.key.localeCompare(b.key))) {
      if (used.has(dataset.key) || dataset.key === 'vault_facts' || !dataset.x.length || !Object.keys(dataset.series).length) continue;
      out.push({ key: `lib-${dataset.key}`, title: libTitle(dataset.title) || 'CloseOS figures', chart: generic(dataset), dataset, from: dataset.key });
    }
    return out;
  }, [spine, datasets]);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = items.filter((i) => words.every((w) => `${i.title} ${i.from} ${i.chart.series.join(' ')} ${chartCitation(i.dataset, i.chart)}`.toLowerCase().includes(w)));

  const show = (i: Item) => {
    const slide: Slide = { id: i.key, layout: 'chart', title: i.title, bullets: [], chart: i.chart, sources: [] };
    send({ type: 'push', slide });
  };

  return (
    <details className="op-library">
      <summary>Chart library ({items.length})</summary>
      <input type="search" aria-label="Search chart library" placeholder="Search by title, series or source" value={q} onChange={(e) => setQ(e.target.value)} />
      {shown.length === 0 && <p className="op-meta">{items.length ? 'No charts match your search.' : 'Waiting for CloseOS datasets.'}</p>}
      <ul>
        {shown.map((i) => (
          <li key={i.key}>
            <button disabled={!connected || i.dataset.placeholder} aria-label={`Show ${i.title} on stage`} onClick={() => show(i)}>Show</button>
            <strong>{i.title}</strong>
            <span className="op-meta">{chartCitation(i.dataset, i.chart)}{i.dataset.placeholder ? ' · Placeholder data' : i.dataset.verified === false ? ' · Unverified' : ''}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
