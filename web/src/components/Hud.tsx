import { useEffect, useState } from 'react'
import type { GameSummary } from '../api'
import { isMuted, onMutedChange, setMuted, sfx } from '../game/sfx'
import './Hud.css'

const CLASS_ICONS: [RegExp, string][] = [
  [/paladin|guardian|defender|sentinel|warden/i, '🛡️'],
  [/mage|wizard|sorcer|warlock|arcan/i, '🧙'],
  [/ranger|hunter|tracker|scout/i, '🏹'],
  [/rogue|thief|assassin|shadow/i, '🗡️'],
  [/bard|herald|storyteller|minstrel/i, '🎻'],
  [/cleric|healer|priest|medic/i, '🕯️'],
  [/druid|shaman|nature/i, '🌿'],
  [/engineer|artificer|tinker|smith|builder|architect/i, '⚙️'],
  [/alchemist|chemist|data|sage|scholar|oracle|seer/i, '🔮'],
  [/knight|warrior|fighter|champion|barbarian|berserk/i, '⚔️'],
  [/monk|mystic/i, '🧘'],
  [/merchant|trader|quartermaster/i, '💰'],
  [/navigator|cartographer|pilot|captain/i, '🧭'],
]

export function classIcon(characterClass: string | undefined): string {
  if (!characterClass) return '🧝'
  return CLASS_ICONS.find(([re]) => re.test(characterClass))?.[1] ?? '🧝'
}

export function tierColor(level: number): string {
  return level >= 16 ? '#fbbf24' : level >= 10 ? '#c084fc' : level >= 6 ? '#60a5fa' : level >= 3 ? '#4ade80' : '#a49cc8'
}

/** Circular avatar: class sigil inside a ring that shows level progress, colored by level tier. */
export function Avatar({ icon, level, progress = 0, size = 44 }: { icon: string; level: number; progress?: number; size?: number }) {
  return (
    <span
      className="avatar"
      style={{ width: size, height: size, ['--ring' as string]: tierColor(level), ['--pct' as string]: `${Math.round(progress * 100)}%` }}
    >
      <span className="avatar-inner" style={{ fontSize: size * 0.48 }}>
        {icon}
      </span>
      <span className="avatar-lvl">{level}</span>
    </span>
  )
}

export function Hud({ game, characterClass, avatar, onProfile }: { game: GameSummary | null; characterClass?: string; avatar?: string; onProfile: () => void }) {
  const [muted, setMutedState] = useState(isMuted())
  useEffect(() => {
    const unsubscribe = onMutedChange(setMutedState)
    return unsubscribe
  }, [])
  if (!game) return <header className="hud" />
  const span = Math.max(1, game.level_ceiling - game.level_floor)
  const progress = (game.xp - game.level_floor) / span
  const questsDone = game.quests.filter((q) => q.done).length
  return (
    <header className="hud">
      <button className="hud-avatar" onClick={onProfile} title="Your character">
        <Avatar icon={avatar || classIcon(characterClass)} level={game.level} progress={progress} />
      </button>
      <div className="hud-xp">
        <div className="hud-xp-top">
          <strong>{game.title}</strong>
          <span className="faint">{game.xp - game.level_floor}/{span} XP</span>
        </div>
        <div className="bar gold hud-bar">
          <div style={{ width: `${progress * 100}%` }} />
        </div>
      </div>
      <div className={`hud-stat ${game.streak > 0 ? 'lit' : ''}`} title={`${game.streak}-day streak (best ${game.best_streak})`}>
        <span className="flame">🔥</span>
        {game.streak}
      </div>
      <div className={`hud-stat ${questsDone === game.quests.length ? 'done' : ''}`} title="Today's quests">
        📜 {questsDone}/{game.quests.length}
      </div>
      <button
        className="hud-stat hud-sound"
        onClick={() => {
          setMuted(!muted)
          if (muted) setTimeout(() => sfx.claim(), 30)
        }}
        title={muted ? 'Sound is off' : 'Sound is on'}
        aria-label={muted ? 'Turn sound on' : 'Turn sound off'}
      >
        {muted ? '🔇' : '🔊'}
      </button>
    </header>
  )
}
