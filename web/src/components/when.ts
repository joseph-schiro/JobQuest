/** Friendly dates for the application timeline ("Tue, Jan 6 at 3:00 PM", "in 2 days", "today"). */

export function parseUtc(iso: string): Date {
  return new Date(iso + (/[Z+]|-\d\d:\d\d$/.test(iso.slice(-6)) ? '' : 'Z'))
}

export function dayDiff(d: Date, from = new Date()): number {
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const b = new Date(from.getFullYear(), from.getMonth(), from.getDate()).getTime()
  return Math.round((a - b) / 86400000)
}

export function dayWord(d: Date): string {
  const diff = dayDiff(d)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Tomorrow'
  if (diff === -1) return 'Yesterday'
  if (diff > 1 && diff < 7) return d.toLocaleDateString(undefined, { weekday: 'long' })
  return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
}

export function timeWord(d: Date): string {
  return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
}

export function whenWord(iso: string, withTime = true): string {
  const d = parseUtc(iso)
  return withTime ? `${dayWord(d)} at ${timeWord(d)}` : dayWord(d)
}

export function daysAgo(iso: string | null | undefined): number | null {
  if (!iso) return null
  return Math.max(0, -dayDiff(parseUtc(iso)))
}

/** Values for <input type="date"> and <input type="time"> in local time. */
export function localParts(d: Date): { date: string; time: string } {
  const pad = (n: number) => String(n).padStart(2, '0')
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, time: `${pad(d.getHours())}:${pad(d.getMinutes())}` }
}

export function fromLocal(date: string, time: string): string {
  return new Date(`${date}T${time || '09:00'}`).toISOString()
}

export function inDays(days: number, hour = 9): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  d.setHours(hour, 0, 0, 0)
  return d.toISOString()
}

/** For the middle of a sentence: "today", "tomorrow", but "Tue, Jan 6" keeps its capitals. */
export function dayPhrase(iso: string): string {
  const word = dayWord(parseUtc(iso))
  return ['Today', 'Tomorrow', 'Yesterday'].includes(word) ? word.toLowerCase() : word
}
