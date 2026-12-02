import { StrictMode, useState, useEffect, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { AuthProvider } from './contexts/AuthContext'
import DesktopRuntimeGate from './components/DesktopRuntimeGate'

const App = lazy(() => import('./App.jsx'))
const Legal = lazy(() => import('./Legal.jsx'))

function Root() {
  const [showLegal, setShowLegal] = useState(() => window.location.hash === '#legal')

  useEffect(() => {
    const invoke = window.__TAURI__?.core?.invoke
    if (typeof invoke !== 'function') return undefined

    // Tauri's webview needs the native shell to open external links.
    const handleExternalLink = (event) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      const anchor = event.target instanceof Element ? event.target.closest('a[href]') : null
      if (!anchor) return

      let target
      try {
        target = new URL(anchor.href, window.location.href)
      } catch {
        return
      }
      if (!['http:', 'https:', 'mailto:'].includes(target.protocol)) return
      if (target.protocol !== 'mailto:' && target.origin === window.location.origin) return

      event.preventDefault()
      invoke('open_external_url', { url: target.href }).catch((error) => {
        console.error('Could not open external link:', error)
      })
    }

    document.addEventListener('click', handleExternalLink, true)
    return () => document.removeEventListener('click', handleExternalLink, true)
  }, [])

  useEffect(() => {
    const handleHashChange = () => setShowLegal(window.location.hash === '#legal')
    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  return showLegal ? <Legal /> : <App />
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <DesktopRuntimeGate>
      <AuthProvider>
        <Suspense fallback={<div className="min-h-screen bg-paper flex items-center justify-center text-muted text-sm lowercase">loading…</div>}>
          <Root />
        </Suspense>
      </AuthProvider>
    </DesktopRuntimeGate>
  </StrictMode>,
)
