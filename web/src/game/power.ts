// The AI power level, kept fresh for the meter (see components/Power.tsx and services/power.py).
import { useCallback, useEffect, useState } from 'react'
import { api, type Power, type PowerChanges, type PowerKey } from '../api'
import { useServerEvents } from '../events'

export const LEVELS: PowerKey[] = ['low', 'balanced', 'full']

export const LEVEL_INFO: Record<PowerKey, { title: string; line: string }> = {
  low: { title: 'Low', line: 'Takes breaks and leaves most of your computer free. Slower.' },
  balanced: { title: 'Balanced', line: 'A steady pace with short breaks.' },
  full: { title: 'Full', line: 'As fast as it can go. Best when you’re away from the computer.' },
}

let lastKnown: Power | null = null // so a meter that opens later (the phone's More sheet) shows at once

/** The power level and what the AI is doing, kept fresh (and counting down rests locally). */
export function usePower(pollMs = 10000) {
  const [power, setPower] = useState<Power | null>(lastKnown)
  const [restLeft, setRestLeft] = useState(lastKnown?.rest_left ?? 0)
  const take = useCallback((p: Power) => {
    lastKnown = p
    setPower(p)
    setRestLeft(p.rest_left)
    return p
  }, [])
  const refresh = useCallback(() => api.power().then(take).catch(() => null), [take])
  useEffect(() => {
    void refresh()
    const id = window.setInterval(refresh, pollMs)
    return () => window.clearInterval(id)
  }, [refresh, pollMs])
  useServerEvents((e) => {
    if (e.type === 'power') void refresh()
  })
  const resting = restLeft > 0
  useEffect(() => {
    if (!resting) return
    const id = window.setInterval(() => setRestLeft((r) => Math.max(0, r - 1)), 1000)
    return () => window.clearInterval(id)
  }, [resting])
  const change = async (changes: PowerChanges) => take(await api.setPower(changes))
  return { power, restLeft, change }
}

function clock(seconds: number) {
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return m ? `${m}:${String(s).padStart(2, '0')}` : `${s}s`
}

/** One plain line: what the AI is up to right now. */
export function powerStatus(p: Power, restLeft: number, doing: string | null) {
  if (p.paused) return 'Paused while a game or video is full-screen'
  if (doing) return doing
  if (p.activity === 'resting' && restLeft > 0) return `Resting · next job in ${clock(restLeft)}`
  if (p.reason === 'away') return 'Full power while you’re away'
  if (p.reason === 'battery') return 'Going easy while on battery'
  return 'Ready when there’s work'
}
