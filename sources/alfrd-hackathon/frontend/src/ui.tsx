import { AlertCircle } from 'lucide-react';
import type { ReactNode } from 'react';

export function gbp(value: string): string {
  const parts = /^(-?)(\d+)(\.\d+)?$/.exec(value);
  if (!parts) return '—';
  const [, sign, whole, fraction] = parts;
  return `${sign ? '−' : ''}£${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}${fraction ?? ''}`;
}

export function Money({ value }: { value: string }) {
  return <span className="num">{gbp(value)}</span>;
}

export function Badge({ tone = 'neutral', children }: {
  tone?: 'matched' | 'warning' | 'mismatch' | 'neutral'; children: ReactNode;
}) {
  return <span className={`badge finops-badge-${tone}`}>{children}</span>;
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return <p className="loading" role="status"><span className="spinner" aria-hidden="true" />{label}</p>;
}

export function ErrorNotice({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div className="notice error-notice" role="alert">
      <AlertCircle size={16} aria-hidden="true" />
      <span>{error instanceof Error ? error.message : 'The request could not be completed.'}</span>
      {retry && <button type="button" className="button" onClick={retry}>Retry</button>}
    </div>
  );
}
