// One shared Server-Sent Events connection to the backend, fanned out to subscribers.
import { useEffect, useRef } from 'react'

export type ServerEvent = { type: string; data: Record<string, unknown> }
type Listener = (e: ServerEvent) => void

const listeners = new Set<Listener>()
let source: EventSource | null = null

function connect() {
  if (source) return
  source = new EventSource('/api/events')
  source.onmessage = (msg) => {
    try {
      const event = JSON.parse(msg.data) as ServerEvent
      listeners.forEach((l) => l(event))
    } catch {
      /* ignore malformed */
    }
  }
}

export function useServerEvents(handler: Listener) {
  const ref = useRef(handler)
  ref.current = handler
  useEffect(() => {
    connect()
    const l: Listener = (e) => ref.current(e)
    listeners.add(l)
    return () => {
      listeners.delete(l)
    }
  }, [])
}
