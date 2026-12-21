import { Icon, type IconName } from './Icon'
import './Medal.css'

/** Each achievement's emblem, drawn in the app's own icon style. */
const EMBLEM: Record<string, IconName> = {
  awakening: 'star', cartographer: 'globe', first_loot: 'coin', legendary: 'star', collector: 'chest', wordsmith: 'pen',
  first_strike: 'flag', bounty_hunter: 'trophy', parley: 'users', treasure: 'trophy', kindled: 'flame', unbroken: 'flame',
  self_care: 'moon', weekly_goal: 'check', hunter: 'cards', smith: 'doc', ravenmaster: 'mail', fellowship: 'users',
  treasure_hunter: 'chest', boss_slayer: 'trophy', self_aware: 'battery', pathfinder: 'pin', trailblazer: 'flag',
  face_to_face: 'phone', speak_up: 'mic', fresh_ink: 'pen', good_dog: 'heart', still_standing: 'leaf', well_connected: 'users',
  closure: 'check',
}

/** A medal: inked in once earned, a dashed pencil sketch until then. */
export function Medal({ id, earned, size = 40 }: { id: string; earned: boolean; size?: number }) {
  return (
    <span className={`medal ${earned ? 'on' : ''}`} style={{ width: size, height: size }} aria-hidden="true">
      <Icon name={EMBLEM[id] ?? 'trophy'} size={Math.round(size * 0.5)} />
    </span>
  )
}
