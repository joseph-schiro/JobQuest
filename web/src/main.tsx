import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/rubik'
import '@fontsource-variable/atkinson-hyperlegible-next'
import '@fontsource/jersey-15'
import '@fontsource-variable/literata/opsz.css' // the journal's book face
import '@fontsource-variable/inter'
import '@fontsource-variable/nunito'
import '@fontsource-variable/fraunces'
import '@fontsource-variable/baloo-2'
import '@fontsource/cinzel/600.css'
import '@fontsource/cinzel/800.css'
import '@fontsource/lilita-one/400.css'
import '@fontsource/bungee/400.css'
import './index.css'
import App from './App'
import { reportClientError } from './api'
import { applyCalm } from './game/calm'
import { applyCachedTheme } from './game/themes'

applyCalm()
applyCachedTheme()

// Anything that escapes React (event handlers, async code) still gets logged.
window.addEventListener('error', (e) => reportClientError('error', e.message, e.error?.stack))
window.addEventListener('unhandledrejection', (e) => {
  const reason = e.reason as { message?: string; stack?: string } | undefined
  reportClientError('unhandledrejection', reason?.message ?? String(e.reason), reason?.stack)
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
