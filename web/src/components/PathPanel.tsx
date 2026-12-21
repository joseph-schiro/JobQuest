import { useState } from 'react'
import { api, type CareerPath, type PathFocus } from '../api'
import { burst } from '../game/fx'
import { sfx } from '../game/sfx'
import { wizardLine } from '../game/wizard'
import { useToast } from './Toasts'
import { Wizard } from './Wizard'
import './PathPanel.css'
import { Icon, type IconName } from './Icon'

const EXAMPLES = ['Data analytics', 'Software development', 'Cybersecurity', 'Cloud engineering', 'IT project management', 'UX design']
const FOCUS: { key: PathFocus; label: string; icon: IconName; hint: string }[] = [
  { key: 'stay', label: 'Stay the course', icon: 'shield', hint: 'Keep hunting jobs like the ones I have. Just show me the path.' },
  { key: 'blend', label: 'Blend', icon: 'scale', hint: 'Mix in stepping-stone jobs that lead toward my goal.' },
  { key: 'pivot', label: 'Pivot', icon: 'compass', hint: 'Focus my search on getting into the new field.' },
]
const KIND_ICON: Record<string, IconName> = { learn: 'book', build: 'gear', certify: 'scroll', apply: 'send', network: 'users', resume: 'doc' }

/** Choose your path: tell the wizard where you want to go; he finds the stepping stones. */
export function PathPanel({
  path,
  currentClass,
  onChanged,
  aiReady = true,
}: {
  path: CareerPath | null
  currentClass: string
  onChanged: (p: CareerPath | null) => void
  aiReady?: boolean
}) {
  const [wish, setWish] = useState(path?.wish ?? '')
  const [focus, setFocus] = useState<PathFocus>(path?.focus ?? 'blend')
  const [busy, setBusy] = useState(false)
  const [oops, setOops] = useState<string | null>(null)
  const [editing, setEditing] = useState(!path)
  const [castLine, setCastLine] = useState('')
  const toast = useToast()

  const plan = async () => {
    setBusy(true)
    setOops(null)
    setCastLine(wizardLine.working('path'))
    try {
      const r = await api.makePath(wish, focus)
      onChanged(r.path)
      setEditing(false)
      sfx.achievement()
    } catch (e) {
      setOops((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const changeFocus = async (f: PathFocus) => {
    setFocus(f)
    if (!path || editing) return
    try {
      onChanged((await api.setPathFocus(f)).path)
      toast('Search updated', f === 'stay' ? 'Back to jobs like your current ones.' : 'The next scan looks for stepping-stone jobs too.')
    } catch (e) {
      toast('Path', (e as Error).message)
    }
  }
  const tick = async (i: number, done: boolean, el: HTMLElement) => {
    try {
      const r = await api.pathStep(i, done)
      onChanged(r.path)
      if (done && r.reward?.xp_gained) {
        sfx.xp()
        const box = el.getBoundingClientRect()
        burst(box.left + 12, box.top + box.height / 2, ['#f5c04a', '#8ff3ff'])
      }
    } catch (e) {
      toast('Path', (e as Error).message)
    }
  }

  if (editing || !path) {
    return (
      <section className="panel col path-ask" style={{ gap: 14 }}>
        <Wizard
          mood={busy ? 'casting' : oops ? 'oops' : 'idle'}
          line={
            busy
              ? castLine
              : oops
                ? `${wizardLine.oops()} (${oops})`
                : !aiReady
                  ? 'Plotting a path takes an AI, and yours is off. Turn one on in Settings → Your AI and I’ll find the stepping stones.'
                  : `Your sheet says ${currentClass}. A fine class! But is it the road you want? Tell me where you’d like to end up and I’ll find the stepping stones.`
          }
        />
        <label className="field">
          Where do you want to go?
          <textarea rows={2} value={wish} onChange={(e) => setWish(e.target.value)} placeholder="e.g. Data analytics, or something with more programming" disabled={busy} />
        </label>
        <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
          {EXAMPLES.map((x) => (
            <button key={x} className="chip toggle" onClick={() => setWish(x)} disabled={busy}>
              {x}
            </button>
          ))}
        </div>
        <FocusPicker focus={focus} onPick={setFocus} disabled={busy} />
        <div className="row">
          <button className="btn primary" disabled={busy || !aiReady || wish.trim().length < 2} onClick={plan}>
            {busy ? 'The wizard is plotting…' : 'Plan my path'}
          </button>
          {path && (
            <button className="btn ghost" onClick={() => setEditing(false)} disabled={busy}>
              Cancel
            </button>
          )}
        </div>
      </section>
    )
  }

  const done = new Set(path.done)
  const progress = path.quests.length ? Math.round((done.size / path.quests.length) * 100) : 0
  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel path-hero">
        <div className="path-classes">
          <span className="path-from">{currentClass}</span>
          <span className="path-arrow" aria-hidden>
            ➜
          </span>
          <span className="path-to">{path.goal_class || path.goal}</span>
        </div>
        <div className="row" style={{ gap: 14, flexWrap: 'wrap' }}>
          <Meter label={`Ready for ${path.goal} roles`} value={path.readiness} />
          <Meter label="Path quests done" value={progress} gold />
        </div>
        <Wizard line={path.summary} compact size={62} />
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          <span className="faint small">Your words: “{path.wish}”</span>
          <span className="spacer" />
          <button className="btn sm ghost" onClick={() => setEditing(true)}>
            Change my goal
          </button>
          <button
            className="btn sm ghost"
            onClick={async () => {
              await api.clearPath()
              onChanged(null)
              setEditing(true)
            }}
          >
            Clear
          </button>
        </div>
      </section>

      <section className="panel col" style={{ gap: 10 }}>
        <h3 style={{ margin: 0 }}>How hard should the Hunt lean into it?</h3>
        <FocusPicker focus={path.focus} onPick={changeFocus} />
      </section>

      <div className="path-grid">
        <section className="panel col" style={{ gap: 8 }}>
          <h3 style={{ margin: 0 }}>Stepping stones you can land now</h3>
          <p className="muted small" style={{ margin: 0 }}>Jobs that use what you already do and build toward {path.goal}.</p>
          {path.bridge_roles.map((r) => (
            <RoleRow key={r.title} role={r} />
          ))}
        </section>
        <section className="panel col" style={{ gap: 8 }}>
          <h3 style={{ margin: 0 }}>The destination</h3>
          <p className="muted small" style={{ margin: 0 }}>Entry points into {path.goal} itself.</p>
          {path.goal_roles.map((r) => (
            <RoleRow key={r.title} role={r} />
          ))}
        </section>
        <section className="panel col" style={{ gap: 6 }}>
          <h3 style={{ margin: 0 }}>What comes with you</h3>
          <ul className="path-list good">
            {path.transferable.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </section>
        <section className="panel col" style={{ gap: 6 }}>
          <h3 style={{ margin: 0 }}>What to pick up</h3>
          <ul className="path-list gap">
            {path.gaps.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </section>
      </div>

      <section className="panel col" style={{ gap: 10 }}>
        <div className="row">
          <h3 style={{ margin: 0 }}>Your path quests</h3>
          <span className="spacer" />
          <span className="faint small">+30 XP each</span>
        </div>
        <ol className="path-quests">
          {path.quests.map((q, i) => (
            <li key={i} className={done.has(i) ? 'done' : ''}>
              <label className="path-quest">
                <input type="checkbox" checked={done.has(i)} onChange={(e) => tick(i, e.target.checked, e.currentTarget)} />
                <span className="path-quest-icon" aria-hidden>
                  <Icon name={KIND_ICON[q.kind] ?? 'flag'} size={18} />
                </span>
                <span className="col" style={{ gap: 2, minWidth: 0 }}>
                  <b>{q.title}</b>
                  <span className="muted small">{q.detail}</span>
                  <span className="faint small">
                    {q.effort}
                    {q.resource ? ` · try: ${q.resource}` : ''}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ol>
      </section>
    </div>
  )
}

function FocusPicker({ focus, onPick, disabled }: { focus: PathFocus; onPick: (f: PathFocus) => void; disabled?: boolean }) {
  return (
    <div className="path-focus" role="radiogroup" aria-label="Search focus">
      {FOCUS.map((f) => (
        <button key={f.key} role="radio" aria-checked={focus === f.key} className={focus === f.key ? 'on' : ''} onClick={() => onPick(f.key)} disabled={disabled}>
          <span className="path-focus-icon">
            <Icon name={f.icon} size={20} />
          </span>
          <b>{f.label}</b>
          <span className="small muted">{f.hint}</span>
        </button>
      ))}
    </div>
  )
}

function Meter({ label, value, gold }: { label: string; value: number; gold?: boolean }) {
  return (
    <div className="path-meter">
      <div className="row small">
        <span className="muted">{label}</span>
        <span className="spacer" />
        <b className={gold ? 'gold' : ''}>{value}%</b>
      </div>
      <div className={`bar ${gold ? 'gold' : ''}`}>
        <div style={{ width: `${value}%` }} />
      </div>
    </div>
  )
}

function RoleRow({ role }: { role: CareerPath['bridge_roles'][number] }) {
  return (
    <div className="path-role">
      <div className="row" style={{ gap: 8 }}>
        <b>{role.title}</b>
        <span className="spacer" />
        {role.salary_range && <span className="chip small">{role.salary_range}</span>}
        <span className={`chip small ready-${role.readiness >= 70 ? 'hi' : role.readiness >= 45 ? 'mid' : 'lo'}`}>{role.readiness}% ready</span>
      </div>
      <div className="muted small">{role.why}</div>
    </div>
  )
}
