// Pop-ups for someone using a shared JobQuest from a browser: there's no tray icon on their computer,
// so while the tab is in the background, new finds and reminders arrive as browser notifications.

export function canNotify() {
  return typeof window !== 'undefined' && 'Notification' in window
}

export async function askToNotify(): Promise<boolean> {
  if (!canNotify()) return false
  if (Notification.permission === 'default') await Notification.requestPermission()
  return Notification.permission === 'granted'
}

let pending: string[] = []
let flushTimer: number | undefined

/** New finds arrive in bursts during a search: one notification for the lot, a few seconds after the last. */
export function popUpFind(line: string) {
  pending.push(line)
  window.clearTimeout(flushTimer)
  flushTimer = window.setTimeout(() => {
    const lines = pending
    pending = []
    if (lines.length === 1) popUp('A new job for you', lines[0])
    else popUp(`${lines.length} new jobs for you`, lines.slice(0, 3).join('\n') + (lines.length > 3 ? '\n…' : ''))
  }, 4000)
}

export function popUp(title: string, body: string) {
  if (!canNotify() || Notification.permission !== 'granted' || !document.hidden) return
  try {
    const n = new Notification(title, { body, icon: '/favicon.svg', tag: 'jobquest' })
    n.onclick = () => {
      window.focus()
      n.close()
    }
  } catch {
    /* some browsers only allow notifications from a service worker */
  }
}
