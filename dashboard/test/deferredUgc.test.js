import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

test('deferred prototype surfaces only render the under-investigation notice', async () => {
  const generator = await readFile(new URL('../src/components/SaaShortsTab.jsx', import.meta.url), 'utf8');
  const gallery = await readFile(new URL('../src/components/UGCGallery.jsx', import.meta.url), 'utf8');
  const thumbnail = await readFile(new URL('../src/components/ThumbnailStudio.jsx', import.meta.url), 'utf8');
  const notice = await readFile(new URL('../src/components/DeferredFeature.jsx', import.meta.url), 'utf8');
  assert.match(generator, /<DeferredFeature title="AI Shorts"/);
  assert.match(gallery, /<DeferredFeature title="UGC Gallery"/);
  assert.match(thumbnail, /<DeferredFeature title="Thumbnail Studio"/);
  assert.match(notice, /Under investigation/);
  assert.doesNotMatch(generator + gallery + thumbnail + notice, /\bfetch\s*\(|apiFetch|localStorage/);
});
