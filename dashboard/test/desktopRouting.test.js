import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const entry = readFileSync(new URL('../src/main.jsx', import.meta.url), 'utf8')

test('desktop entry excludes hosted routes and starts the app after runtime setup', () => {
  assert.doesNotMatch(entry, /Landing|PricingPage|AccountPage|LoginModal|OAuthConsent|DeletedView/)
  assert.doesNotMatch(entry, /openshorts_skip_landing|#\/pricing|#\/account|#\/oauth/)
  assert.match(entry, /window\.location\.hash === '#legal'/)
  assert.match(entry, /showLegal \? <Legal \/> : <App \/>/)
  assert.ok(entry.indexOf('<DesktopRuntimeGate>') < entry.indexOf('<AuthProvider>'))
})
