// Shared helpers for the CloseOS (ALFRD) dataset pipeline: paths, pence arithmetic and source readers.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(import.meta.dirname, '../..');
export const SRC = path.join(ROOT, 'sources/alfrd-hackathon');
export const PACK = path.join(SRC, 'data/keane-keith-pack');
export const CLEAN = path.join(ROOT, 'data/clean');
export const SNAPSHOT = path.join(import.meta.dirname, 'alfrd-engine-snapshot.json');

export const rel = (abs: string) => path.relative(ROOT, abs).split(path.sep).join('/');
export const srcPath = (p: string) => `sources/alfrd-hackathon/${p}`;
export const packPath = (p: string) => srcPath(p.startsWith('data/keane-keith-pack/') ? p : `data/keane-keith-pack/${p}`);
export const readText = (p: string) => fs.readFileSync(path.join(ROOT, p), 'utf8');
export const readJson = <T = any>(p: string): T => JSON.parse(readText(p));

/** Exact decimal string ("-1532.17", "104679") to integer pence. Throws on anything else. */
export function pence(s: string | number): bigint {
  const t = String(s).trim();
  const m = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(t);
  if (!m) throw new Error(`not a 2dp decimal: ${JSON.stringify(s)}`);
  const v = BigInt(m[2]) * 100n + BigInt((m[3] ?? '').padEnd(2, '0') || '0');
  return m[1] ? -v : v;
}
/** Integer pence to a JSON number whose shortest decimal form is the exact 2dp value. */
export const num = (p: bigint) => Number(p) / 100;
export const gbp = (s: string | number) => num(pence(s));
export const fixed2 = (n: number) => {
  const p = BigInt(Math.round(n * 100));
  if (Number(p) / 100 !== n) throw new Error(`${n} is not a whole number of pence`);
  const a = p < 0n ? -p : p;
  return `${p < 0n ? '-' : ''}${a / 100n}.${String(a % 100n).padStart(2, '0')}`;
};

export function must<T>(v: T | null | undefined, what: string): T {
  if (v === null || v === undefined) throw new Error(`missing in source: ${what}`);
  return v;
}
export function match(text: string, re: RegExp, what: string): RegExpExecArray {
  const m = re.exec(text);
  if (!m) throw new Error(`not found in source: ${what} (${re})`);
  return m;
}

export const isMain = (url: string) => !!process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(url);
