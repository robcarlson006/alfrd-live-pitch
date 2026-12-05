import { Dataset, SpineSlide } from '../shared/schema.ts';

export const q2 = Dataset.parse({
  key: 'q2_calibration',
  title: 'HMRC VAT calibration',
  source: 'Keane & Keith HMRC reference vat-return-26A2-larkhall.json',
  asOf: '2026-12-05',
  unit: 'GBP',
  x: ['Sales VAT', 'Input VAT', 'Net VAT'],
  series: { Amount: [3436.27, 1904.10, 1532.17] },
  verified: true,
  placeholder: false,
});

export const unverified = Dataset.parse({
  ...q2,
  key: 'unverified_fixture',
  title: 'Unverified input VAT',
  verified: false,
});

export const datasets = new Map([[q2.key, q2], [unverified.key, unverified]]);

export const slideIds = [
  'hook-pain', 'closeos-intro', 'q2-calibration', 'q3-reconciliation', 'this-week-chase',
  'trust-shield', 'pqc-seal', 'pocket-fd', 'practice-triage', 'assure-ecosystem', 'close-mic-drop',
];

const titles = [
  'The bookkeeping pain', 'Meet CloseOS', 'HMRC exact penny match', 'VAT evidence lineage',
  'Resolve missing receipts', 'Trust Shield', 'Post-quantum audit seal', 'Pocket FD cash bridge',
  'Practice triage queue', 'ASSURE ecosystem', 'Partner sign-off',
];

export const spine = slideIds.map((id, i) => {
  const title = titles[i];
  const speaker = ['Panshul', 'Panshul', 'Gabriel', 'Gabriel', 'Rob', 'Clinton', 'Clinton', 'Panshul', 'Gabriel', 'Rob', 'Rob'][i];
  const base = { id, title, cues: [title], layout: 'statement', speaker, say: `${title}.` };
  if (id !== 'q2-calibration') return SpineSlide.parse(base);
  return SpineSlide.parse({
    ...base,
    say: `${title}. Match the ledger. Reclaim input tax. Net VAT reconciles.`,
    layout: 'split',
    bullets: ['Match the ledger', 'Reclaim input tax', 'Net VAT reconciles to {{q2_calibration | Amount | Net VAT}}'],
    chart: { type: 'bar', datasetKey: q2.key, series: ['Amount'] },
    steps: [{ chart: true }, { bullet: 0 }, { bullet: 1 }, { bullet: 2 }, { zoom: 'Net VAT' }],
    elementCues: [null, ['match the ledger'], ['reclaim input tax'], ['net VAT reconciles'], null],
  });
});
