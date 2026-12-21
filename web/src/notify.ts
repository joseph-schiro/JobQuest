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
