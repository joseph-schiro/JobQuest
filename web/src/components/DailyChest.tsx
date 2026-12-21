import { useRef, useState } from 'react'
import { api } from '../api'
import { burst, confetti, RARITY_COLORS } from '../game/fx'
import { sfx } from '../game/sfx'
import './DailyChest.css'
import { ChestArt } from './ChestArt'

type Result = { rarity: string; xp: number; tip: string }

/** Once a day: tap the chest, it shakes, bursts open, and reveals a little XP and a job-search tip. */
export function DailyChest({ onStart, onOpened }: { onStart: () => void; onOpened: () => void }) {
  const [phase, setPhase] = useState<'closed' | 'shaking' | 'open'>('closed')
  const [result, setResult] = useState<Result | null>(null)
  const chest = useRef<HTMLButtonElement>(null)

  const open = async () => {
    if (phase !== 'closed') return
    onStart()
    setPhase('shaking')
    sfx.flip()
    const [r] = await Promise.all([api.openChest(), new Promise((ok) => setTimeout(ok, 900))])
    setResult(r)
    setPhase('open')
    const rect = chest.current?.getBoundingClientRect()
    if (rect) burst(rect.left + rect.width / 2, rect.top + rect.height / 3, RARITY_COLORS[r.rarity] ?? RARITY_COLORS.gold, r.rarity === 'Legendary' ? 80 : 40, 1.3)
    sfx.reveal(r.rarity)
    if (r.rarity === 'Legendary' || r.rarity === 'Epic') confetti(RARITY_COLORS[r.rarity], 90)
  }

  return (
    <section className={`panel chest-card ${phase} ${result ? `rarity-${result.rarity}` : ''}`}>
      <button ref={chest} className="chest-btn" onClick={open} disabled={phase !== 'closed'} aria-label="Open today's chest">
        <span className="chest-art">
          <ChestArt open={phase === 'open'} />
        </span>
      </button>
      <div className="chest-text">
        {phase !== 'open' ? (
          <>
            <h3 style={{ margin: 0 }}>Today's treasure chest</h3>
            <p className="muted small" style={{ margin: '4px 0 0' }}>{phase === 'shaking' ? 'Something is rattling inside…' : 'Tap to open. A new one appears every day.'}</p>
          </>
        ) : (
          result && (
            <>
              <div className="row" style={{ gap: 8 }}>
                <span className="rarity-tag">{result.rarity}</span>
                <strong className="gold">+{result.xp} XP</strong>
              </div>
              <p className="chest-tip">{result.tip}</p>
              <button className="btn sm ghost" onClick={onOpened}>
                Nice!
              </button>
            </>
          )
        )}
      </div>
    </section>
  )
}
