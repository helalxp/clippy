import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8')

test('desktop entry does not initialize attribution or consent telemetry', () => {
  const entry = read('../src/main.jsx')
  assert.doesNotMatch(entry, /captureAttribution|applyConsent|CookieBanner/)
})

test('authentication does not identify, track, or report attribution', () => {
  const auth = read('../src/contexts/AuthContext.jsx')
  assert.doesNotMatch(auth, /lib\/(analytics|attribution)|reportAttribution|resetAnalytics/)
  assert.doesNotMatch(auth, /\/api\/auth|\/api\/me|getToken|setToken|clearToken/)
  assert.doesNotMatch(auth, /billingEnabled|loginWithPassword|requestMagicLink/)
  const api = read('../src/lib/api.js')
  assert.doesNotMatch(api, /getToken|Authorization.*Bearer/)
})
