import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

test('the Settings updater stays mounted, but hidden, when switching tabs', () => {
  const app = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  const settings = app.split('{/* View: Settings */}')[1].split('{/* View: SaaS Shorts */}')[0];
  assert.match(app, /if \(activeTab === 'settings'\) setSettingsVisited\(true\)/);
  assert.match(settings, /\(settingsVisited \|\| activeTab === 'settings'\) && \(/);
  assert.match(settings, /<div hidden=\{activeTab !== 'settings'\}/);
  assert.match(settings, /<\/div>\s*\{activeTab === 'settings' && <CommunityHighlightsConnections compact \/>\}\s*<DesktopUpdaterCard \/>/);
  assert.match(settings, /<DesktopUpdaterCard \/>\s*\{activeTab === 'settings' && <>[\s\S]*<LocalModelSettings \/>/);
});

test('a completed preview permits installation while real frontend work blocks it', () => {
  const app = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  const body = app.match(/const activeWork = \[\];[\s\S]*?window\.__CLIPPY_ACTIVE_WORK__ = activeWork;/)?.[0];
  assert.ok(body, 'expected the actual updater guard');
  const readGuard = new Function('window', 'status', 'processingMedia', 'bulkSub',
    'downloadingAll', 'editingClip', 'reframingClip', body);
  const window = {};
  const preview = { type: 'server', payload: '/api/source/completed-job' };
  readGuard(window, 'complete', preview, { running: false }, false, null, null);
  assert.deepEqual(window.__CLIPPY_ACTIVE_WORK__, []);
  readGuard(window, 'processing', preview, { running: true }, true, 0, 0);
  assert.deepEqual(window.__CLIPPY_ACTIVE_WORK__, [
    'clip generation', 'bulk subtitle processing', 'clip download', 'clip editing', 'clip reframing',
  ]);
});
