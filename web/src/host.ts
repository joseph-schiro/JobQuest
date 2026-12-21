// Who's using JobQuest: the desktop app's own person, or someone signed in to a shared JobQuest.
import { useEffect, useState } from 'react'
import type { Me } from './api'
import { enableEvents, reconnectEvents } from './events'

export const DESKTOP: Me = { host_mode: false, signed_in: true, needs_setup: false, role: 'owner', name: null, username: null }

let current: Me | null = null
const listeners = new Set<(me: Me) => void>()

export function setMe(me: Me) {
  const changed = current !== null && (current.username !== me.username || current.signed_in !== me.signed_in)
  current = me
  enableEvents(me.signed_in)
  if (changed) reconnectEvents() // someone else now: the old live stream was the previous person's
  listeners.forEach((f) => f(me))
}

export function useMe(): Me | null {
  const [me, set] = useState<Me | null>(current)
  useEffect(() => {
    listeners.add(set)
    return () => {
      listeners.delete(set)
    }
  }, [])
  return me
}

/** Signed in to someone else's shared JobQuest: the computer-wide controls belong to its owner. */
export const isGuest = (me: Me | null) => !!me && me.host_mode && me.role === 'member'
export const isOwner = (me: Me | null) => !me || me.role === 'owner'

/** Where someone's things are kept, in words: their own computer, or their own account on a shared JobQuest. */
export const kept = (desktop: string, shared: string) => (current?.host_mode ? shared : desktop) // set before any page renders
