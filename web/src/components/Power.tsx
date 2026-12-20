import { useEffect, useRef, useState } from 'react'
import type { Power, PowerChanges, PowerKey } from '../api'
import { LEVEL_INFO, LEVELS, powerStatus, usePower } from '../game/power'
import { isSearching, SCOUT_NAME } from '../game/scout'
import { Icon } from './Icon'
import { ScoutSprite } from './Scout'
import { WizardSprite } from './Wizard'
import './Power.css'

export function PowerBars({ level, size = 'md' }: { level: PowerKey; size?: 'sm' | 'md' }) {
  const filled = LEVELS.indexOf(level) + 1
  return (
    <span className={`power-bars ${size}`} aria-hidden="true">
      {LEVELS.map((k, i) => (
        <span key={k} className={i < filled ? 'on' : ''} />
      ))}
    </span>
  )
}

/** Pick a level, plus the automatic switches. Shared by the sidebar pop-over, Settings and setup. */
export function PowerControls({ power, onChange, stack = false, live = true }: { power: Power; onChange: (c: PowerChanges) => unknown; stack?: boolean; live?: boolean }) {
  const set = (c: PowerChanges) => void onChange({ ...c, explained: true })
  return (
    <div className={`power-controls ${stack ? 'stack' : ''}`}>
      <div className="power-options" role="radiogroup" aria-label="AI power">
        {LEVELS.map((k) => (
          <button key={k} role="radio" aria-checked={power.mode === k} className={`power-option ${power.mode === k ? 'on' : ''}`} onClick={() => set({ mode: k })}>
            <span className="power-option-head">
              <PowerBars level={k} />
              <strong>{LEVEL_INFO[k].title}</strong>
              {power.mode === k && <Icon name="check" size={16} className="power-check" />}
            </span>
            <small>{LEVEL_INFO[k].line}</small>
          </button>
        ))}
      </div>
      <div className="power-switches">
        <label className="power-switch">
          <input type="checkbox" checked={power.away_full} onChange={(e) => set({ away_full: e.target.checked })} />
          <span>
            <strong>Full power while I’m away</strong>
            <small>After {power.away_minutes} minutes without the mouse or keyboard.</small>
          </span>
        </label>
        {power.battery && (
          <label className="power-switch">
            <input type="checkbox" checked={power.battery_low} onChange={(e) => set({ battery_low: e.target.checked })} />
            <span>
              <strong>Go easy on battery</strong>
              <small>Low power whenever the laptop is unplugged.</small>
            </span>
          </label>
        )}
        <label className="power-switch">
          <input type="checkbox" checked={power.pause_fullscreen} onChange={(e) => set({ pause_fullscreen: e.target.checked })} />
          <span>
            <strong>Pause during games and full-screen video</strong>
            <small>Background work waits until you’re done.</small>
          </span>
        </label>
      </div>
      {live && <PowerLive power={power} />}
    </div>
  )
}

/** Right now, in plain numbers. */
export function PowerLive({ power }: { power: Power }) {
  const m = power.memory
  const inForce =
    power.level !== power.mode ? ` Running at ${LEVEL_INFO[power.level].title} power right now (${power.reason === 'away' ? 'you’re away' : 'on battery'}).` : ''
  return (
    <p className="power-live small">
      <Icon name="info" size={15} />
      <span>
        {m && m.models.length
          ? `The AI model is holding ${m.gb} GB of memory${m.vram_gb ? ` (${m.vram_gb} GB on your graphics card)` : ''}. It lets go a few minutes after its last job.`
          : 'No model is loaded right now, so the AI isn’t using any memory.'}
        {power.threads && power.cpu_threads ? ` It may use ${power.threads} of your ${power.cpu_threads} processor threads.` : ''}
        {inForce}
      </span>
    </p>
  )
}

/** The sidebar corner: who's working (Bramble searching, Mumblewick reviewing), the power meter and what's going on.
 *  Click for the controls. */
export function AiDock({ doing, scanPaused }: { doing: string | null; scanPaused: boolean }) {
  const { power, restLeft, change } = usePower()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  const mood = doing ? 'casting' : 'idle'
  const who = isSearching(doing) ? <ScoutSprite mood="sniffing" size={34} title={`${SCOUT_NAME} is searching`} /> : <WizardSprite mood={mood} size={34} />
  if (!power || !power.local) {
    return (
      <div className="ai-dock">
        <div className="ai-dock-btn static">
          {who}
          <span className="ai-dock-text">
            <span className="ai-dock-top">Your AI</span>
            <small>{doing ?? (scanPaused ? 'Job search paused' : 'Watching for new jobs')}</small>
          </span>
        </div>
      </div>
    )
  }
  return (
    <div className="ai-dock" ref={box}>
      <button className={`ai-dock-btn ${open ? 'open' : ''}`} onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog" title="AI power">
        {who}
        <span className="ai-dock-text">
          <span className="ai-dock-top">
            <PowerBars level={power.level} size="sm" /> {LEVEL_INFO[power.level].title} power
          </span>
          <small className={doing ? 'pulse' : ''}>{powerStatus(power, restLeft, doing)}</small>
        </span>
      </button>
      {open && (
        <div className="power-pop" role="dialog" aria-label="AI power">
          <div className="power-pop-head">
            <strong>How hard should the AI work?</strong>
            <button className="icon-btn" onClick={() => setOpen(false)} aria-label="Close">
              <Icon name="close" size={16} />
            </button>
          </div>
          <PowerControls power={power} onChange={change} stack />
        </div>
      )}
    </div>
  )
}

/** First meeting: what local AI costs, said kindly, and the choice. Hidden once they've picked. */
export function PowerIntro({ onDone, force = false }: { onDone?: () => void; force?: boolean }) {
  const { power, change } = usePower(30000)
  if (!power || !power.local || (power.explained && !force)) return null
  return (
    <section className="panel power-intro">
      <div className="power-intro-head">
        <span className="power-intro-icon">
          <Icon name="bolt" size={22} />
        </span>
        <div>
          <h3>Your AI runs on this computer</h3>
          <p className="muted">
            While it’s thinking it can use a lot of your graphics card, memory and processor, much like a game, so your fans may spin up. You
            decide how hard it works, and you can change it any time from the AI power meter.
          </p>
        </div>
      </div>
      <PowerControls power={power} onChange={change} live={false} />
      <div className="row">
        <span className="spacer" />
        <button
          className="btn primary"
          onClick={async () => {
            await change({ explained: true })
            onDone?.()
          }}
        >
          Sounds good
        </button>
      </div>
    </section>
  )
}
