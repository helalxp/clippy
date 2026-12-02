import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

test('Community Highlights stays mounted after leaving the tab', () => {
  const app = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  assert.match(app, /communityHighlightsVisited \|\| activeTab === 'community-highlights'/);
  assert.match(app, /hidden=\{activeTab !== 'community-highlights'\}/);
  assert.match(app, /<CommunityHighlightsMonitor[^>]*isVisible=\{activeTab === 'community-highlights'\}/);
});
