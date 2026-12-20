import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import { useServerEvents } from '../events'

type Toast = { id: number; title: string; body?: string }
const ToastCtx = createContext<(title: string, body?: string) => void>(() => {})

export const useToast = () => useContext(ToastCtx)

let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const push = useCallback((title: string, body?: string) => {
    const id = nextId++
    setToasts((t) => [...t.slice(-3), { id, title, body }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000)
  }, [])

  // XP, quests, achievements and level-ups are celebrated by the game layer (game/fx.tsx).
  useServerEvents((e) => {
    if (e.type === 'job_found') {
      const line = String(e.data.line)
      push('🎁 New loot found!', line)
      if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
        new Notification('JobQuest found a job', { body: line, icon: '/favicon.svg' })
      }
    }
    if (e.type === 'notify') push(String(e.data.title), String(e.data.message))
    if (e.type === 'letter_ready') {
      const line = `${e.data.title} @ ${e.data.company}`
      push('🪶 Your cover letter is ready', line)
      if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
        new Notification('Your cover letter is ready', { body: line, icon: '/favicon.svg' })
      }
    }
  })

  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div className="toast" key={t.id}>
            <div className="t-title">{t.title}</div>
            {t.body && <div className="small muted" style={{ whiteSpace: 'pre-line' }}>{t.body}</div>}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
