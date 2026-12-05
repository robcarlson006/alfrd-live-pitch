import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { parse as parseYaml } from 'yaml';
import { CloseOsDatasetKey } from '../shared/schema.ts';
import { loadDatasets, loadSpine, SPINE_FILE } from './state.ts';
import { slideIds } from './closeos-fixture.test.ts';

const FALLBACK = path.resolve(import.meta.dirname, '../public/fallback');
const manifest = path.join(FALLBACK, 'pages.json');
const pages = fs.existsSync(manifest) ? JSON.parse(fs.readFileSync(manifest, 'utf8')) : null;
const closeOsFallback = Array.isArray(pages?.spine) && pages.spine.some((id: string) => slideIds.includes(id));
const publishedSpine = fs.existsSync(SPINE_FILE);
const publishedDatasets = loadDatasets();
const completeData = CloseOsDatasetKey.options.every((key) => publishedDatasets.has(key));

test('the published spine names the locked CloseOS slides in order', { skip: !publishedSpine && 'Script lane has not supplied the spine' }, () => {
  const entries = parseYaml(fs.readFileSync(SPINE_FILE, 'utf8'));
  assert.ok(Array.isArray(entries));
  assert.deepEqual(entries.map(({ id }) => id), slideIds);
});

test('the published spine resolves against the delivered CloseOS evidence', { skip: !(publishedSpine && completeData) && 'Requires the published spine and all eight CloseOS datasets' }, () => {
  assert.deepEqual(loadSpine(publishedDatasets).map(({ id }) => id), slideIds);
});

test('the offline backup contains one ordered static page per locked slide', { skip: !(publishedSpine && closeOsFallback) && 'Requires the published spine and a CloseOS backup manifest' }, () => {
  const names = fs.readdirSync(FALLBACK).filter((f) => /^slide-\d+\.jpg$/.test(f)).sort();
  assert.deepEqual(names, slideIds.map((_, i) => `slide-${String(i + 1).padStart(2, '0')}.jpg`));
  assert.deepEqual(pages.spine, slideIds);
});
