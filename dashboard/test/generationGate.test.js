import { test } from 'node:test';
import assert from 'node:assert/strict';
import { requiresGenerationKey } from '../src/lib/generationGate.js';

test('local clipping accepts a Gemini key without a publishing key', () => {
  assert.equal(requiresGenerationKey({ geminiKey: 'key', localLlm: null }), false);
});

test('local clipping accepts the configured local model without a Gemini key', () => {
  assert.equal(requiresGenerationKey({ geminiKey: '', localLlm: { model: 'local' } }), false);
});

test('local clipping requests a Gemini key when neither source is configured', () => {
  assert.equal(requiresGenerationKey({ geminiKey: '', localLlm: null }), true);
});
