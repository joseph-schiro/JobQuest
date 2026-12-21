import { useEffect, useRef, useState } from 'react'
import type { Power, PowerChanges, PowerKey } from '../api'
import { LEVEL_INFO, LEVELS, MODES, powerStatus, quietLine, usePower } from '../game/power'
import { isSearching, SCOUT_NAME } from '../game/scout'
import { Icon } from './Icon'
import { ScoutSprite } from './Scout'
import { WizardSprite } from './Wizard'
import { isGuest, useMe } from '../host'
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

/** How JobQuest uses the computer: the level while you're at it, the automatic quiet times, and a pause button.
 *  Shared by the sidebar pop-over, Settings and setup. */
export function PowerControls({ power, onChange, stack = false, live = true }: { power: Power; onChange: (c: PowerChanges) => unknown; stack?: boolean; live?: boolean }) {
  const set = (c: PowerChanges) => void onChange({ ...c, explained: true })
  const quiet = quietLine(power)
  return (
    <div className={`power-controls ${stack ? 'stack' : ''}`}>
      {quiet && (
        <div className={`power-quiet ${power.pause_reason}`} role="status">
          <Icon name={power.pause_reason === 'waiting' ? 'moon' : 'pause'} size={16} />
          <span>{quiet}</span>
          {power.pause_reason === 'snoozed' && (
            <button className="btn sm" onClick={() => set({ snooze_minutes: 0 })}>
              Resume now
            </button>
          )}
        </div>
      )}
      <div className="power-label">While you’re using the computer</div>
      <div className="power-options" role="radiogroup" aria-label="AI power">
        {MODES.map((k) => (
          <button key={k} role="radio" aria-checked={power.mode === k} className={`power-option ${power.mode === k ? 'on' : ''}`} onClick={() => set({ mode: k })}>
            <span className="power-option-head">
              {k === 'away' ? <Icon name="moon" size={15} /> : <PowerBars level={k} />}
              <strong>{LEVEL_INFO[k].title}</strong>
              {power.mode === k && <Icon name="check" size={16} className="power-check" />}
            </span>
            <small>{LEVEL_INFO[k].line}</small>
          </button>
        ))}
      </div>
      <div className="power-label">Automatically</div>
      <div className="power-switches">
        <label className="power-switch">
          <input type="checkbox" checked={power.pause_fullscreen} onChange={(e) => set({ pause_fullscreen: e.target.checked })} />
          <span>
            <strong>Go completely quiet during games and full-screen video</strong>
            <small>The moment a game or video goes full-screen, JobQuest stops all work and the AI lets go of its memory, so your graphics card is all yours.</small>
          </span>
        </label>
        {power.gpu_watch && (
          <label className="power-switch">
            <input type="checkbox" checked={power.pause_gpu} onChange={(e) => set({ pause_gpu: e.target.checked })} />
            <span>
              <strong>Also when another app is working the graphics card hard</strong>
              <small>Catches games in a window, video editing and the like.</small>
            </span>
          </label>
        )}
        {power.mode !== 'away' && (
          <label className="power-switch">
            <input type="checkbox" checked={power.away_full} onChange={(e) => set({ away_full: e.target.checked })} />
            <span>
              <strong>Full power while I’m away</strong>
              <small>After {power.away_minutes} minutes without the mouse or keyboard.</small>
            </span>
          </label>
        )}
        {power.battery && (
          <label className="power-switch">
            <input type="checkbox" checked={power.battery_low} onChange={(e) => set({ battery_low: e.target.checked })} />
            <span>
              <strong>Go easy on battery</strong>
              <small>Low power whenever the laptop is unplugged.</small>
            </span>
          </label>
        )}
      </div>
      {power.pause_reason !== 'snoozed' && (
        <div className="power-snooze">
          <span className="power-label">Take a break</span>
          <span className="small muted">Pause JobQuest:</span>
          <button className="btn sm" onClick={() => set({ snooze_minutes: 60 })}>
            1 hour
          </button>
          <button className="btn sm" onClick={() => set({ snooze_minutes: 180 })}>
            3 hours
          </button>
          <button className="btn sm ghost" onClick={() => set({ snooze_minutes: -1 })}>
            Until I turn it back on
          </button>
        </div>
      )}
      {live && <PowerLive power={power} />}
    </div>
  )
}

/** Right now, in plain numbers. */
export function PowerLive({ power }: { power: Power }) {
  const m = power.memory
  const inForce =
    power.reason && power.level !== power.mode ? ` Running at ${LEVEL_INFO[power.level].title} power right now (${power.reason === 'away' ? 'you’re away' : 'on battery'}).` : ''
  return (
    <p className="power-live small">
      <Icon name="info" size={15} />
      <span>
        {m && m.models.length
          ? `The AI model is holding ${m.gb} GB of memory${m.vram_gb ? ` (${m.vram_gb} GB on your graphics card)` : ''}. It lets go a few minutes after its last job, or at once when a game starts.`
          : 'No model is loaded right now, so the AI isn’t using any memory.'}
        {power.threads && power.cpu_threads ? ` It may use ${power.threads} of your ${power.cpu_threads} processor threads.` : ''}
        {inForce}
      </span>
    </p>
  )
}

/** The sidebar corner: who's working (Bramble searching, Mumblewick reviewing), the power meter and what's going on.
 *  Click for the controls. */
export function AiDock({ doing, scanPaused, readOnly = false, queue = 0 }: { doing: string | null; scanPaused: boolean; readOnly?: boolean; queue?: number }) {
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
  if (!power || !power.local || readOnly) {
    // readOnly: someone using a shared JobQuest; the host computer's power is its owner's to set.
    return (
      <div className="ai-dock">
        <div className="ai-dock-btn static">
          {who}
          <span className="ai-dock-text">
            <span className="ai-dock-top">Your AI</span>
            <small>
              {doing ??
                (queue > 1
                  ? `The AI is busy: ${queue - 1} ${queue - 1 === 1 ? 'request' : 'requests'} in line`
                  : scanPaused
                    ? 'Job search paused'
                    : readOnly && power?.paused
                      ? 'Resting while the host computer is busy'
                      : 'Watching for new jobs')}
            </small>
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
            {power.paused ? <Icon name="pause" size={13} /> : <PowerBars level={power.level} size="sm" />} {power.paused ? 'Quiet' : `${LEVEL_INFO[power.level].title} power`}
          </span>
          <small className={doing ? 'pulse' : ''}>{powerStatus(power, restLeft, doing)}</small>
        </span>
      </button>
      {open && (
        <div className="power-pop" role="dialog" aria-label="AI power">
          <div className="power-pop-head">
            <strong>How JobQuest uses your computer</strong>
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
  const guest = isGuest(useMe()) // the host computer's power is its owner's to set
  if (guest || !power || !power.local || (power.explained && !force)) return null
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
