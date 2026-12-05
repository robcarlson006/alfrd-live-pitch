import type { Dataset } from '../../shared/schema.ts';

/**
 * Every figure the CloseOS scenes draw, in one place.
 *
 * Each figure is read from data/clean first (`datasets[key].series[series][x]`), so once the data lane lands the
 * clean datasets the stage shows exactly what they hold. Until then the scene falls back to the verified value below,
 * copied from the CloseOS engine and its locked contract, never typed from memory:
 *   - SPEC.md §2.1 and AGENTS.md "Verified CloseOS Numbers" (Q2 26A2 return)
 *   - backend/engine/advise_engine.py profit_to_cash() and simulate_steamline() outputs, asserted in
 *     tests/test_engine_larkhall.py (closing bank 20779.62, net change -9299.09, receivables -7127.82, FX -772.53 …)
 *   - backend/ingest/practice_triage.py get_practice_queue() (5 clients, Jordan Lee £3,000.00 lie detector)
 *   - backend/ingest/price_audit.py audit_price_lists() (2 price lists, 10 bills, 3 findings)
 * Money is held in pence (integers) so any sum a scene draws is exact.
 */

export type Datasets = Record<string, Dataset> | undefined;

/** A raw value from data/clean, or the verified fallback. */
export function val(datasets: Datasets, key: string, series: string, x: string, fallback: number): number {
  const ds = datasets?.[key];
  const v = ds?.series[series]?.[ds.x.indexOf(x)];
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback;
}

/** £1,532.17 — pounds to two decimals (or whole pounds), en-GB grouping, a true minus sign. */
export function gbp(v: number, dp = 2): string {
  const s = Math.abs(v).toLocaleString('en-GB', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  return `${v < 0 ? '−' : ''}£${s}`;
}

export const pence = (v: number) => Math.round(v * 100);

// ---------------------------------------------------------------- Q2 calibration (HMRC period 26A2, Larkhall)
export const Q2_KEY = 'closeos_q2_calibration';
export const Q2_BOXES = [
  { box: 1, label: 'VAT due on sales', series: 'vatDueSales', value: 3436.27, dp: 2 },
  { box: 4, label: 'VAT reclaimed on purchases', series: 'vatReclaimedCurrPeriod', value: 1904.1, dp: 2 },
  { box: 5, label: 'Net VAT due', series: 'netVatDue', value: 1532.17, dp: 2 },
  { box: 6, label: 'Total sales ex VAT', series: 'totalValueSalesExVAT', value: 104679, dp: 0 },
  { box: 7, label: 'Total purchases ex VAT', series: 'totalValuePurchasesExVAT', value: 63187, dp: 0 },
] as const;

// ---------------------------------------------------------------- Pocket FD: Q3 profit-to-cash bridge
export const BRIDGE_KEY = 'closeos_profit_to_cash';
export const BRIDGE = {
  operatingProfit: 17245.62,
  bankNetChange: -9299.09,
  openingBank: 30078.71,
  closingBank: 20779.62,
  /** Every bridge item, as profit_to_cash() returns them. Sorted and grouped for the waterfall in PocketFd. */
  items: [
    { key: 'payables_change', label: 'Suppliers paid down', amount: -8469.08 },
    { key: 'receivables_growth', label: 'Cafés paying later', amount: -7127.82 },
    { key: 'grinder_capex', label: 'EK43S grinder (CapEx)', amount: -4800.0 },
    { key: 'loan_capital', label: 'Loan capital', amount: -1486.92 },
    { key: 'q2_vat_paid', label: 'Q2 VAT paid to HMRC', amount: -1532.17 },
    { key: 'annual_insurance', label: 'Insurance, paid annually', amount: -1500.0 },
    { key: 'fx_impact', label: 'FX on USD exports', amount: -772.53 },
    { key: 'unidentified', label: 'Unidentified payment', amount: -400.0 },
    { key: 'loan_interest', label: 'Loan interest', amount: -313.08 },
    { key: 'cash_float', label: 'Market stall float', amount: -300.0 },
    { key: 'personal_spend', label: 'Personal card spend', amount: -158.97 },
    { key: 'q3_vat_timing', label: 'Q3 VAT timing', amount: 32.38 },
    { key: 'clearing_timing', label: 'Card & till clearing', amount: 283.48 },
  ],
} as const;

// ---------------------------------------------------------------- Pocket FD: Steamline 60-day deal simulator
export const STEAMLINE_KEY = 'closeos_steamline';
export const STEAMLINE = {
  opening: 20779.62,
  kgPerMonth: 1400,
  cafes: 11,
  deadline: '11 Dec',
  /** Weekly closing balance, weeks 1–12. */
  d60: [20689.86, 20600.1, 20510.34, 20420.58, 20330.82, 20241.06, 20639.13, 20269.58, 6233.34, 5863.79, 5494.24, -8542.0],
  d30: [20689.86, 20600.1, 20510.34, 20420.58, 20330.82, 20241.06, 20639.13, 20269.58, 6233.34, 5863.79, 10825.06, 2119.64],
};

// ---------------------------------------------------------------- Practice-wide Monday queue (as of Mon 7 Dec 2026)
export const QUEUE = [
  { name: 'Jordan Lee', filing: 'Self Assessment 2025–26', due: '31 Jan 2027', risk: 'CRITICAL', why: 'AI-assistant claim contradicts client voice note' },
  { name: 'Hughes Build & Renovate', filing: 'CIS statements check', due: '19 Nov 2026', risk: 'HIGH', why: 'Overdue by 18 days' },
  { name: 'Marram & Moth Ltd', filing: 'VAT return & payment (Q3)', due: '7 Dec 2026', risk: 'HIGH', why: 'Due today' },
  { name: 'Larkhall Coffee Roasters', filing: 'PAYE & NI payment', due: '22 Dec 2026', risk: 'MEDIUM', why: 'Due in 15 days' },
  { name: 'Helen Carter', filing: 'MTD Income Tax update (Q3)', due: '7 Feb 2027', risk: 'LOW', why: 'Next deadline in 62 days' },
] as const;
export const JORDAN = { amount: 3000, date: '6 Nov 2026' };

// ---------------------------------------------------------------- Trust Shield
export const BEC = {
  spoofed: { email: 'accounts@bluebell-coffee.test', sort: '12-39-99', account: '99887766', file: 'bluebell_bank_update.eml' },
  verified: { email: 'accounts@bluebellcoffee.test', sort: '12-35-10', account: '81002345', file: 'BCI-5549.xml · Peppol UBL' },
};
export const PRICE_AUDIT = { lists: 2, bills: 10, findings: 3 };

// ---------------------------------------------------------------- Build proof
export const BUILD_KEY = 'closeos_build';
export const BUILD = { testsPassed: 582, testsTotal: 582 };
