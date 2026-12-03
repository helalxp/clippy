import { test } from 'node:test';
import assert from 'node:assert/strict';
import { recoveryNeeded, recoveryMessage } from '../src/lib/recovery.js';

test('recovery remains pending until clips and requested source are saved', () => {
  assert.equal(recoveryNeeded({ archive_pending: true, status: 'completed' }), true);
  assert.equal(recoveryNeeded({ status: 'archive_failed' }), true);
  assert.equal(recoveryMessage({ status: 'completed', archive_pending: true }).ok, false);
  assert.equal(recoveryMessage({ status: 'completed', source_video: { retention_requested: true, retained: false } }).ok, false);
  assert.equal(recoveryMessage({ status: 'completed', source_video: { retention_requested: true, retained: true } }).ok, true);
  assert.equal(recoveryMessage({ status: 'interrupted' }).ok, false);
});
