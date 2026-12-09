import test from 'node:test';
import assert from 'node:assert/strict';
import { getApiUrl, getProcessingPreviewMedia } from '../src/config.js';

const jobId = '8c7285bd-029c-4fea-b181-bb099a6d5fe8';
const youtube = { type: 'url', payload: 'https://youtu.be/abcdefghijk' };
const source = { type: 'server', payload: '/api/source/' + jobId };

test('desktop link jobs use the retained local source in results, including restored URL sessions', () => {
  assert.deepEqual(getProcessingPreviewMedia(youtube, jobId, true, false), { type: 'pending' });
  assert.deepEqual(getProcessingPreviewMedia(youtube, jobId, true, true), source);
  assert.equal(getProcessingPreviewMedia(youtube, jobId, false, true), youtube);
  const upload = { type: 'file', payload: 'local-file' };
  assert.equal(getProcessingPreviewMedia(upload, jobId, true, true), upload);
});

test('native source playback gets the token only for Clippy’s own exact media path', () => {
  globalThis.window = {
    location: { href: 'http://tauri.localhost/' },
    __CLIPPY_API_BASE_URL__: 'http://127.0.0.1:54321',
    __CLIPPY_API_TOKEN__: 'session-test-token',
  };
  try {
    const local = 'http://127.0.0.1:54321' + source.payload;
    assert.equal(getApiUrl(source.payload), local + '?token=session-test-token');
    assert.equal(getApiUrl(local), local + '?token=session-test-token');
    const external = 'https://example.test' + source.payload;
    assert.equal(getApiUrl(external), external);
    assert.equal(getApiUrl('/api/source/not-a-job'), 'http://127.0.0.1:54321/api/source/not-a-job');
    assert.equal(getApiUrl('/api/source-url/' + jobId), 'http://127.0.0.1:54321/api/source-url/' + jobId);
  } finally {
    delete globalThis.window;
  }
});
