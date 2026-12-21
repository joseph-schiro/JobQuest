import type { GameSummary } from '../api'
import { Avatar, classIcon } from './Hud'

/** You, in one quiet line: avatar ring (level progress), name and level. Opens your profile. */
export function MeChip({
  game,
  name,
  avatar,
  characterClass,
  onClick,
}: {
  game: GameSummary | null
  name?: string
  avatar?: string
  characterClass?: string
  onClick: () => void
}) {
  if (!game) return <div className="me-chip placeholder" />
  const span = Math.max(1, game.level_ceiling - game.level_floor)
  const into = game.xp - game.level_floor
  return (
    <button className="me-chip" onClick={onClick} title="Your profile and progress">
      <Avatar icon={avatar || classIcon(characterClass)} level={game.level} progress={into / span} size={34} />
      <span className="me-text">
        <strong>{name ?? 'You'}</strong>
        <small>
          Level {game.level}, {into}/{span} XP
        </small>
      </span>
    </button>
  )
}
