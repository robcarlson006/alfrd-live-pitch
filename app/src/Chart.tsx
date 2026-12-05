import { useEffect, useRef, useState, type CSSProperties } from 'react';
import * as echarts from 'echarts';
import { formatValue, unitOf, type Dataset, type Slide } from '../shared/schema.ts';

const EMERALD = '#10B981';
const GOLD = '#D4A853';
const SLATE = '#94A3B8';
const CRIMSON = '#EF4444';
const INK = '#F1F5F9';
const LINE = '#273140';
const SERIES = [EMERALD, GOLD, SLATE];
const FONT = "'Archivo Variable', system-ui, sans-serif";
const FIGURES = "ui-monospace, 'SF Mono', Menlo, monospace";
const EXCEPTION = /\b(?:threats?|anomal(?:y|ies)|blocked|quarantined)\b/i;

export function chartCitation(dataset: Dataset, spec: NonNullable<Slide['chart']>): string {
  const series = [...spec.series, ...(spec.refLine ? [spec.refLine.series] : [])];
  const sources = [...new Set(series.map((name) => dataset.seriesSources?.[name]?.trim() || dataset.source.trim()).filter(Boolean))];
  return `${sources.join(' · ') || 'Source unavailable'} · ${dataset.asOf.trim() || 'Date unavailable'}`;
}

function ChartCitation({ dataset, spec }: { dataset: Dataset; spec: NonNullable<Slide['chart']> }) {
  return <p className="finops-chart-citation">{chartCitation(dataset, spec)}</p>;
}

function plotColor(dataset: Dataset, series: string, category: string, base: string): string {
  return dataset.key === 'trust_shield_threats' || EXCEPTION.test(series) || EXCEPTION.test(category) ? CRIMSON : base;
}

/** Only the x values from range[0] to range[1], inclusive, minus any the slide excludes. */
function inRange(ds: Dataset, range?: [string, string], exclude: string[] = []): Dataset {
  let a = 0;
  let b = ds.x.length - 1;
  if (range) {
    const ra = ds.x.indexOf(range[0]);
    const rb = ds.x.indexOf(range[1]);
    if (ra >= 0 && rb >= ra) [a, b] = [ra, rb];
  }
  const keep = ds.x.map((x, i) => i >= a && i <= b && !exclude.includes(x));
  return { ...ds, x: ds.x.filter((_, i) => keep[i]), series: Object.fromEntries(Object.entries(ds.series).map(([k, v]) => [k, v.filter((_, i) => keep[i])])) };
}

/** Waterfall: where each bar starts. Steps add to a running total; `totals` are full bars from zero (and reset the total). */
export function waterfallBases(x: string[], values: (number | null)[], totals: string[] = []): number[] {
  let run = 0;
  return x.map((name, i) => {
    const v = values[i] ?? 0;
    if (totals.includes(name)) {
      run = v;
      return 0;
    }
    const base = v >= 0 ? run : run + v;
    run += v;
    return base;
  });
}

/**
 * `display: 'table'`: the same dataset as a summary table (e.g. the DCF at three rates). One row per x value,
 * one column per series. A zoom highlights its row instead of magnifying. `refLine` becomes a dated footer line.
 */
export function DataTable({ spec, dataset: full, zoom = null }: { spec: NonNullable<Slide['chart']>; dataset: Dataset; zoom?: string | null }) {
  const dataset = inRange(full, spec.range, spec.exclude);
  const fmt = (v: number | null | undefined, series: string) => (v == null ? '–' : formatValue(v, unitOf(dataset, series)));
  const isDcfWorksheet = dataset.key === 'model_dcf_detail';
  const cell = (s: string, i: number) => {
    const v = dataset.series[s]?.[i];
    if (!isDcfWorksheet || v == null) return fmt(v, s);
    const decimals = dataset.x[i] === 'Discount factor' ? 4 : 2;
    return v.toLocaleString('en-GB', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  };
  const hi = zoom ?? spec.highlight ?? null;
  const ref = spec.refLine ? dataset.series[spec.refLine.series]?.find((v) => v != null) : undefined;
  return (
    <div className="data-table finops-chart-table">
      <table>
        <thead>
          <tr>
            <th scope="col" />
            {spec.series.map((s) => (
              <th key={s} scope="col">{s}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dataset.x.map((x, i) => (
            <tr key={x} className={x === hi ? 'hi' : undefined} style={{ '--row': i } as CSSProperties}>
              <th scope="row">{x}</th>
              {spec.series.map((s, column) => (
                <td key={s} className={plotColor(dataset, s, x, INK) === CRIMSON ? 'finops-chart-anomaly' : undefined} style={{ '--column': column } as CSSProperties}>{cell(s, i)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {spec.refLine && ref != null && (
        <p className="data-table-ref">
          {spec.refLine.series}: {fmt(ref, spec.refLine.series)}, as of {dataset.asOf}
        </p>
      )}
      <ChartCitation dataset={dataset} spec={spec} />
    </div>
  );
}

/**
 * A hand-drawn ring: an ellipse that wobbles a little and overshoots where it closes, like a pen circling a figure.
 * Seeded by the x index so the same bar always gets the same stroke.
 */
export function ringPath(cx: number, cy: number, rx: number, ry: number, seed: number): string {
  let s = seed * 7919 + 17;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  const start = -Math.PI * 0.62; // begin at upper left, as a right-handed pen does
  const sweep = Math.PI * 2 * 1.1; // overshoot past the start
  const pts: string[] = [];
  const n = 28;
  for (let k = 0; k <= n; k++) {
    const t = start + (sweep * k) / n;
    const wobble = 1 + (rnd() - 0.5) * 0.07 + (k / n) * 0.06; // the second pass drifts slightly outward
    pts.push(`${(cx + Math.cos(t) * rx * wobble).toFixed(1)},${(cy + Math.sin(t) * ry * wobble).toFixed(1)}`);
  }
  // A smooth curve through the points (Catmull-Rom as cubic Béziers).
  const P = pts.map((p) => p.split(',').map(Number));
  let d = `M ${P[0][0]} ${P[0][1]}`;
  for (let i = 0; i < P.length - 1; i++) {
    const p0 = P[Math.max(0, i - 1)], p1 = P[i], p2 = P[i + 1], p3 = P[Math.min(P.length - 1, i + 2)];
    d += ` C ${(p1[0] + (p2[0] - p0[0]) / 6).toFixed(1)} ${(p1[1] + (p2[1] - p0[1]) / 6).toFixed(1)}, ${(p2[0] - (p3[0] - p1[0]) / 6).toFixed(1)} ${(p2[1] - (p3[1] - p1[1]) / 6).toFixed(1)}, ${p2[0]} ${p2[1]}`;
  }
  return d;
}

const ZOOM = 2.1; // how far a zoom step magnifies the chart
const ZOOM_MS = 850;

/**
 * Renders any dataset by key. Numbers come only from the dataset; the slide just names series.
 * `zoom` (an x value) magnifies the chart around that bar or point and makes it the highlight, as the presenter talks about it.
 * `ring: false` leaves out the hand-drawn gold ring (Q&A answer slides: it sometimes landed on the wrong spot there).
 */
export function Chart({ spec, dataset: full, zoom = null, ring: showRing = true, quick = false }: { spec: NonNullable<Slide['chart']>; dataset: Dataset; zoom?: string | null; ring?: boolean; quick?: boolean }) {
  const el = useRef<HTMLDivElement>(null);
  const live = useRef<{ restyle: (hi: number) => void; point: (i: number) => [number, number] | null; slot: number; readyAt: number; animate: boolean } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  // The ring around the highlight: redrawn (and re-animated, via its key) whenever the highlight moves.
  const [ring, setRing] = useState<{ d: string; key: string } | null>(null);
  const dataset = inRange(full, spec.range, spec.exclude);
  const specSignature = JSON.stringify(spec);
  const dataSignature = JSON.stringify(full);

  useEffect(() => {
    // Drawn at a higher resolution than the screen, so a zoom stays sharp.
    const node = el.current!;
    const chart = echarts.init(node, undefined, { renderer: 'canvas', devicePixelRatio: Math.min(3, (window.devicePixelRatio || 1) * ZOOM) });
    const animate = !node.closest('.no-motion') && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const vh = Math.min(window.innerHeight, window.innerWidth * 0.5625) / 100; // same unit as --u in styles.css
    const fmt = (v: number, series?: string) => formatValue(v, series ? unitOf(dataset, series) : dataset.unit);
    const isBar = spec.type !== 'line';
    const isFall = spec.type === 'waterfall';
    const baseHi = spec.highlight ? dataset.x.indexOf(spec.highlight) : isBar ? dataset.x.length - 1 : -1;
    const n = dataset.x.length;
    const stagger = quick ? 0 : Math.min(65, 340 / Math.max(1, n));
    const duration = quick ? 280 : spec.type === 'line' ? 900 : 620;
    const drawTime = animate ? duration + Math.max(0, n - 1) * stagger : 0;

    const refValue = spec.refLine ? dataset.series[spec.refLine.series]?.find((v) => v != null) ?? null : null;
    const refLine =
      refValue != null
        ? {
            silent: true,
            symbol: 'none',
            lineStyle: { color: INK, width: Math.max(1, vh * 0.22), type: [vh * 0.9, vh * 0.6] },
            label: { position: 'insideEndTop', color: INK, fontSize: vh * 2.5, fontFamily: FIGURES, formatter: () => `${spec.refLine!.series}: ${fmt(refValue, spec.refLine!.series)}` },
            data: [{ yAxis: refValue }],
            animationDuration: duration,
          }
        : undefined;

    const makeSeries = (hiIdx: number): any[] => {
      if (isFall) {
        const name = spec.series[0];
        const values = dataset.series[name];
        const bases = waterfallBases(dataset.x, values, spec.totals);
        const points = values.map((value, index) => {
          const category = dataset.x[index];
          const total = spec.totals?.includes(category);
          const low = total ? Math.min(0, value ?? 0) : bases[index];
          const high = low + Math.abs(value ?? 0);
          const color = plotColor(dataset, name, category, total || index === hiIdx ? GOLD : (value ?? 0) < 0 ? SLATE : EMERALD);
          return { value, low, high, color };
        });
        // The invisible offset and visible step stack on the same side of zero. A step crossing
        // zero draws both halves so a negative opening or closing balance keeps its real position.
        return [
          {
            name: '_base',
            type: 'bar',
            stack: 'fall',
            silent: true,
            data: points.map(({ low, high }) => low > 0 ? low : Math.min(0, high)),
            itemStyle: { color: 'transparent' },
            barCategoryGap: '28%',
            animation: false,
          },
          ...([true, false] as const).map((positive) => ({
            name,
            type: 'bar',
            stack: 'fall',
            barCategoryGap: '28%',
            animationDuration: duration,
            animationEasing: 'cubicOut',
            animationDelay: (index: number) => index * stagger,
            data: points.map(({ value, low, high, color }, index) => {
              const segment = positive ? Math.max(0, high) - Math.max(0, low) : Math.min(0, low) - Math.min(0, high);
              const labelSide = positive === (high >= 0);
              return {
                value: value == null || (segment === 0 && !labelSide) ? null : segment,
                itemStyle: { color },
                label: {
                  show: labelSide,
                  position: positive ? 'top' : 'bottom',
                  distance: vh,
                  formatter: () => value == null ? '' : fmt(value, name),
                  color: index === hiIdx ? INK : SLATE,
                  fontSize: index === hiIdx ? vh * 3.2 : vh * 2.5,
                  fontWeight: 500,
                  fontFamily: FIGURES,
                },
              };
            }),
          })),
        ];
      }
      return spec.series.map((name, i) => {
        const values = dataset.series[name];
        if (spec.type === 'stackedBar') {
          const color = plotColor(dataset, name, '', SERIES[i % SERIES.length]);
          // A bar that holds only this one series (e.g. actual, then forecast) gets its value on top.
          // Truly stacked bars get none: the top segment's value would read as the total.
          const alone = (j: number) => values[j] != null && spec.series.every((o) => o === name || dataset.series[o]?.[j] == null);
          return {
            name,
            type: 'bar',
            stack: 'total',
            data: values.map((v, j) => ({
              value: v,
              itemStyle: { color: plotColor(dataset, name, dataset.x[j], color) },
              label: {
                show: alone(j) && (n <= 12 || j === hiIdx),
                position: (v ?? 0) < 0 ? 'bottom' : 'top',
                distance: vh,
                formatter: () => (v == null ? '' : fmt(v, name)),
                color: j === hiIdx ? INK : SLATE,
                fontSize: j === hiIdx ? vh * 3.4 : vh * 2.4,
                fontWeight: 500,
                fontFamily: FIGURES,
              },
            })),
            barCategoryGap: '28%',
            itemStyle: { color },
            animationDuration: duration,
            animationEasing: 'cubicOut',
            animationDelay: (j: number) => j * stagger,
          };
        }
        if (isBar) {
          return {
            name,
            type: 'bar',
            barMaxWidth: '64%',
            itemStyle: { color: plotColor(dataset, name, '', SERIES[i % SERIES.length]) },
            barCategoryGap: '28%',
            markLine: i === 0 ? refLine : undefined,
            animationDuration: duration,
            animationEasing: 'cubicOut',
            animationDelay: (j: number) => j * stagger,
            data: values.map((v, j) => ({
              value: v,
              itemStyle: { color: plotColor(dataset, name, dataset.x[j], j === hiIdx && spec.series.length === 1 ? GOLD : SERIES[i % SERIES.length]) },
              label: {
                show: spec.series.length === 1 && (n <= 8 || j === hiIdx), // long series: label only the highlight
                position: (v ?? 0) < 0 ? 'bottom' : 'top',
                distance: vh,
                formatter: () => (v == null ? '' : fmt(v, name)),
                color: j === hiIdx ? INK : SLATE,
                fontSize: j === hiIdx ? vh * 3.4 : vh * 2.6,
                fontWeight: 500,
                fontFamily: FIGURES,
              },
            })),
          };
        }
        const color = plotColor(dataset, name, '', i === 0 && spec.muted ? SLATE : SERIES[i % SERIES.length]);
        return {
          name,
          type: 'line',
          data: values,
          symbol: 'none',
          lineStyle: { width: i === 0 ? vh * 0.45 : vh * 0.2, color, type: i === 0 ? 'solid' : [vh * 0.8, vh * 0.6] },
          animationDuration: duration,
          animationEasing: 'cubicInOut',
          areaStyle: i === 0 ? { color, opacity: 0.08 } : undefined,
          // Direct labels at the line ends instead of a legend.
          endLabel: { show: true, formatter: '{a}', color, fontSize: vh * 2.8, fontFamily: FONT, fontWeight: i === 0 ? 650 : 450, distance: vh },
          markPoint:
            i === 0 && values[hiIdx] != null
              ? {
                  symbol: 'rect',
                  symbolSize: vh * 1.6,
                  itemStyle: { color },
                  // Above the point, not beside it: beside, the figure sat on top of the line it labels.
                  label: { position: 'top', distance: vh * 1.4, color: INK, fontSize: vh * 3.4, fontWeight: 600, fontFamily: FIGURES, formatter: () => fmt(values[hiIdx]!, name) },
                  data: [{ coord: [hiIdx, values[hiIdx]] }],
                }
              : undefined,
        };
      });
    };

    const series = makeSeries(baseHi);
    // Leave room for direct series labels at the right of line charts.
    chart.setOption({
      backgroundColor: 'transparent',
      animation: animate,
      textStyle: { fontFamily: FONT },
      grid: { left: isBar ? vh * (n > 8 ? 8 : 3) : 0, right: isBar ? vh * (n > 8 ? 8 : 3) : vh * Math.max(18, Math.max(...spec.series.map((x) => x.length)) * 1.7 + 2), top: vh * 10, bottom: vh * 3, containLabel: true }, // bars: room for a label wider than its bar
      legend: isBar && spec.series.length > 1 ? { top: 0, left: 0, textStyle: { color: SLATE, fontSize: vh * 2.6 }, icon: 'rect' } : undefined,
      xAxis: {
        type: 'category',
        data: dataset.x,
        boundaryGap: isBar,
        axisLine: { show: !isBar, lineStyle: { color: LINE } },
        axisTick: { show: false },
        // Long category names wrap under their bar instead of running into each other.
        axisLabel: { color: SLATE, fontSize: vh * 2.5, lineHeight: vh * 2.9, margin: vh * 1.4, interval: isBar && n <= 14 ? 0 : 'auto', ...(isBar && n > 0 && n <= 8 ? { width: (el.current!.clientWidth / n) * 0.92, overflow: 'break' } : {}) },
      },
      yAxis: {
        type: 'value',
        show: !isBar,
        splitNumber: 3,
        splitLine: { lineStyle: { color: LINE } },
        axisLabel: { color: SLATE, fontSize: vh * 2.3, fontFamily: FIGURES, formatter: (value: number) => fmt(value, spec.series[0]) },
      },
      // The highlight's label isn't animated by ECharts, so add the highlight once the line has drawn.
      series: series.map((s) => ({ ...s, markPoint: undefined })),
    });
    let curHi = baseHi;
    const highlight = setTimeout(() => {
      chart.setOption({ animation: false, series: makeSeries(curHi) });
      if (showRing) drawRing(curHi);
    }, drawTime);
    live.current = {
      slot: el.current!.clientWidth / Math.max(1, n),
      readyAt: performance.now() + drawTime,
      animate,
      restyle: (hi) => {
        if (hi === curHi) return;
        curHi = hi;
        chart.setOption({ animation: false, series: makeSeries(hi) }); // recolour in place: the bars must not grow again
      },
      point: (i) => {
        // The value drawn at x: the first series with a value there (stacked: the top of the stack; waterfall: the top of the step).
        let v: number | null = null;
        if (isFall) {
          const vals = dataset.series[spec.series[0]];
          const value = vals[i];
          if (value == null) return null;
          const low = spec.totals?.includes(dataset.x[i]) ? Math.min(0, value) : waterfallBases(dataset.x, vals, spec.totals)[i];
          const high = low + Math.abs(value);
          v = high >= 0 ? high : low;
        } else if (spec.type === 'stackedBar') v = spec.series.reduce((a, s) => a + (dataset.series[s]?.[i] ?? 0), 0);
        else v = spec.series.map((s) => dataset.series[s]?.[i]).find((x) => x != null) ?? null;
        if (v == null) return null;
        const p = chart.convertToPixel({ gridIndex: 0 }, [i, v]) as number[] | undefined;
        return p && Number.isFinite(p[0]) && Number.isFinite(p[1]) ? [p[0], p[1]] : null;
      },
    };

    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(node);
    return () => {
      clearTimeout(highlight);
      observer.disconnect();
      live.current = null;
      chart.dispose();
    };
  }, [specSignature, dataSignature, quick, showRing]); // WebSocket snapshots can contain fresh objects with unchanged values.

  // Zoom: magnify around the bar or point being talked about, keeping the chart filling its box.
  useEffect(() => {
    const c = live.current;
    const frame = box.current;
    if (!c || !frame) return;
    frame.style.transitionDuration = c.animate ? '' : '0ms';
    const i = zoom ? dataset.x.indexOf(zoom) : -1;
    const apply = () => {
      const p = i >= 0 ? c.point(i) : null;
      if (!p) {
        frame.style.transform = '';
        const base = spec.highlight ? dataset.x.indexOf(spec.highlight) : spec.type !== 'line' ? dataset.x.length - 1 : -1;
        c.restyle(base);
        if (showRing) drawRing(base);
        return;
      }
      const w = frame.clientWidth, h = frame.clientHeight;
      const lift = spec.type === 'line' ? 0 : h * 0.06; // bars: aim a little above the top, where the label is
      const clamp = (v: number, lo: number) => Math.min(0, Math.max(lo, v));
      const tx = clamp(w * 0.5 - ZOOM * p[0], w - ZOOM * w);
      const ty = clamp(h * 0.55 - ZOOM * (p[1] - lift), h - ZOOM * h);
      frame.style.transform = `translate(${tx}px, ${ty}px) scale(${ZOOM})`;
      c.restyle(i);
      if (showRing) drawRing(i);
    };
    // A zoom built together with its chart waits for the bars to grow first.
    const wait = Math.max(0, c.readyAt - performance.now());
    const t = setTimeout(apply, wait);
    return () => clearTimeout(t);
  }, [zoom, specSignature, dataSignature, quick, showRing]);

  /** Ring the bar or point at x index i: around the top of a bar and its label, or around a point on a line. */
  function drawRing(i: number) {
    const c = live.current;
    const p = i >= 0 ? c?.point(i) : null;
    if (!c || !p) return setRing(null);
    const vh = Math.min(window.innerHeight, window.innerWidth * 0.5625) / 100;
    const isLine = spec.type === 'line';
    const rx = isLine ? vh * 8 : Math.max(c.slot * 0.55, vh * 8.5);
    const ry = isLine ? vh * 5 : vh * 5.8;
    const cy = isLine ? p[1] - vh * 1.8 : p[1] - vh * 2.4; // bars: around the top and the value label above it
    setRing({ d: ringPath(p[0], cy, rx, ry, i + 1), key: `${i}-${zoom ?? ''}` });
  }

  return (
    <div className="finops-chart">
      <div className="chart-clip">
        <div ref={box} className="chart-canvas" style={{ position: 'relative', width: '100%', height: '100%', transformOrigin: '0 0', transition: `transform ${ZOOM_MS}ms cubic-bezier(0.6, 0, 0.2, 1)` }}>
          <div ref={el} style={{ width: '100%', height: '100%' }} />
          {showRing && ring && (
            <svg className="chart-ring" aria-hidden="true">
              <path key={ring.key} d={ring.d} pathLength={1} className="finops-chart-highlight" />
            </svg>
          )}
        </div>
      </div>
      <ChartCitation dataset={dataset} spec={spec} />
    </div>
  );
}
