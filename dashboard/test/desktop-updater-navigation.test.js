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
