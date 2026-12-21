// One shared Server-Sent Events connection to the backend, fanned out to subscribers.
import { useEffect, useRef } from 'react'

export type ServerEvent = { type: string; data: Record<string, unknown> }
type Listener = (e: ServerEvent) => void

const listeners = new Set<Listener>()
let source: EventSource | null = null
let enabled = false // only once someone is signed in (always, on the desktop app)

/** Open the stream once someone is in; close it when they sign out. */
export function enableEvents(on: boolean) {
  enabled = on
  if (!on) {
    source?.close()
    source = null
  } else if (listeners.size) connect()
}

function connect() {
  if (source || !enabled) return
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

/** Start over with a fresh connection: after signing in or out, the stream must be the new person's. */
export function reconnectEvents() {
  source?.close()
  source = null
  if (listeners.size) connect()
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
