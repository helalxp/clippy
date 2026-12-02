import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

test('prototype defers publishing without exposing clip posting or batch scheduling', () => {
  const app = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  const result = readFileSync(new URL('../src/components/ResultCard.jsx', import.meta.url), 'utf8');
  assert.match(app, /<DeferredFeature title="Publishing Studio"/);
  assert.doesNotMatch(app, /ScheduleWeekModal|schedule week|Publish these clips straight from here/);
  assert.doesNotMatch(app, /fetchUserProfiles|uploadPostKey|\/api\/social\//);
  assert.doesNotMatch(result, /\/api\/social\/post|setShowModal\(true\)|Post Modal/);
});
