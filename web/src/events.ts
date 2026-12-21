// One shared Server-Sent Events connection to the backend, fanned out to subscribers.
import { useEffect, useRef } from 'react'

export type ServerEvent = { type: string; data: Record<string, unknown> }
type Listener = (e: ServerEvent) => void

const listeners = new Set<Listener>()
let source: EventSource | null = null
let enabled = false // only once someone is signed in (always, on the desktop app)

let retry: number | undefined

/** Open the stream once someone is in; close it when they sign out. `fresh`: someone else now, so start over. */
export function enableEvents(on: boolean, fresh = false) {
  enabled = on
  if (!on || fresh) {
    source?.close()
    source = null
  }
  if (on && listeners.size) connect()
}

function connect() {
  if (source || !enabled) return
  const es = new EventSource('/api/events')
  source = es
  es.onerror = () => {
    // The browser retries on its own after a dropped connection, but gives up for good after an error answer (a
    // restart behind a proxy, an expired sign-in). Then start over in a few seconds, if anyone's still listening.
    if (es.readyState !== EventSource.CLOSED || source !== es) return
    source = null
    window.clearTimeout(retry)
    retry = window.setTimeout(() => {
      if (listeners.size) connect()
    }, 5000)
  }
  es.onmessage = (msg) => {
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
