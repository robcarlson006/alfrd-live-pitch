import filed from '../../data/keane-keith-pack/firm/hmrc-api/vat-return-26A2-larkhall.json';
import type { AuditEvent, BoxNumber, CloseSummary } from './types';

const boxes = [
  [1, 'vatDueSales', 'VAT due on sales'],
  [2, 'vatDueAcquisitions', 'VAT due on acquisitions'],
  [3, 'totalVatDue', 'Total VAT due'],
  [4, 'vatReclaimedCurrPeriod', 'VAT reclaimed'],
  [5, 'netVatDue', 'Net VAT due'],
  [6, 'totalValueSalesExVAT', 'Sales excluding VAT'],
  [7, 'totalValuePurchasesExVAT', 'Purchases excluding VAT'],
  [8, 'totalValueGoodsSuppliedExVAT', 'NI supplies to the EU'],
  [9, 'totalAcquisitionsExVAT', 'NI acquisitions from the EU'],
] as const;

function minorUnits(value: string): bigint {
  if (!/^-?(0|[1-9]\d*)(\.\d{1,2})?$/.test(value)) throw new Error('A VAT amount is invalid.');
  const [whole, fraction = ''] = value.replace(/^-/, '').split('.');
  const minor = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'));
  return value.startsWith('-') ? -minor : minor;
}

function decimal(minor: bigint): string {
  const abs = minor < 0n ? -minor : minor;
  return `${minor < 0n ? '-' : ''}${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`;
}

// Independent of the HMRC JSON. Inputs transcribed from Tom's W4 VAT return,
// C4:C5, C7 and C9:C12. C6 and C8 are replayed from their original formulas.
const replay = {
  1: 343_627n, 2: 0n, 4: 190_410n, 6: 10_467_900n, 7: 6_318_700n, 8: 0n, 9: 0n,
};
const total = replay[1] + replay[2];
const net = total - replay[4];
const replayedBoxes = { ...replay, 3: total, 5: net < 0n ? -net : net };

export function calibrationRows(calibration: CloseSummary['q2_calibration'], offline: boolean) {
  return boxes.map(([box, field, label]) => {
    const submitted = minorUnits(String(filed[field]));
    const reported = calibration.computed_boxes?.[box];
    const fromApi = !offline && (box === 5 || reported !== undefined);
    const computed = fromApi
      ? minorUnits(box === 5 ? calibration.computed_net_vat : reported!)
      : replayedBoxes[box];
    return {
      box, label, fromApi,
      filed: decimal(submitted),
      computed: decimal(computed),
      variance: decimal(computed - submitted),
      exact: computed === submitted,
    };
  });
}

export function hmrcJson(vat: CloseSummary['vat_return']): string {
  if (!/^[A-Za-z0-9#]{4}$/.test(vat.period_key) || vat.boxes.length !== boxes.length) {
    throw new Error('The VAT return must have a valid period key and all nine boxes.');
  }
  const amounts = new Map<BoxNumber, string>(vat.boxes.map(({ box, amount_gbp }) => [box, amount_gbp]));
  const fields = boxes.map(([box, field]) => {
    const value = amounts.get(box);
    if (value == null) throw new Error(`VAT Box ${box} is missing.`);
    const minor = minorUnits(value);
    if (box >= 6 && minor % 100n !== 0n) throw new Error(`VAT Box ${box} must be in whole pounds.`);
    const amount = box >= 6 ? String(minor / 100n) : decimal(box === 5 && minor < 0n ? -minor : minor);
    return `  "${field}": ${amount},`;
  });
  // Preserve exact decimal tokens while emitting JSON numbers for HMRC.
  return ['{', `  "periodKey": ${JSON.stringify(vat.period_key)},`, ...fields, '  "finalised": false', '}', ''].join('\n');
}

const auditFields = [
  'event_id', 'timestamp', 'actor', 'action', 'target_id', 'rule_or_confidence', 'delta_gbp', 'note',
] as const satisfies readonly (keyof AuditEvent)[];

export function chronologicalAudit(events: readonly AuditEvent[]): AuditEvent[] {
  return [...events].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
}

export function auditCsv(events: readonly AuditEvent[]): string {
  const rows = chronologicalAudit(events).map(event => auditFields.map(field => {
    const value = String(event[field] ?? '');
    const numericDelta = field === 'delta_gbp' && /^-?\d+(\.\d{1,2})?$/.test(value);
    const formula = /^[\s\uFEFF]*[=+\-@\uFF1D\uFF0B\uFF0D\uFF20]|^[\t\r\n]/u.test(value);
    const safe = formula && !numericDelta ? "'" + value : value;
    return '"' + safe.replaceAll('"', '""') + '"';
  }).join(','));
  return [auditFields.join(','), ...rows, ''].join('\r\n');
}

export function downloadFile(filename: string, mimeType: string, body: string) {
  downloadBlob(filename, new Blob([body], { type: mimeType }));
}

export function downloadBlob(filename: string, file: Blob) {
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
