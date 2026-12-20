import { useCallback, useEffect, useRef, useState } from 'react'
import { SayButton } from './SayButton'
import { api, type ScoutChangeKind, type ScoutLesson, type ScoutMessage, type ScoutState } from '../api'
import { useServerEvents } from '../events'
import { onOpenScout, openScout, QUICK_ASKS, SCOUT_INTRO, SCOUT_NAME, type ScoutJobRef } from '../game/scout'
import { Icon } from './Icon'
import './Scout.css'

export type ScoutMood = 'idle' | 'sniffing' | 'listening' | 'thinking' | 'happy'

/** Bramble, a tracker hound in a green bandana, drawn in SVG. Moods: idle (tail wag, blink), sniffing (nose
 *  down, searching), listening (head tilt, one ear up), thinking (eyes up, a question mark), happy (hop, tongue out). */
export function ScoutSprite({ mood = 'idle', size = 48, title }: { mood?: ScoutMood; size?: number; title?: string }) {
  return (
    <svg className={`scout-svg sc-${mood}`} width={size} height={size} viewBox="0 0 120 120" role="img" aria-label={title ?? `${SCOUT_NAME} the scout`}>
      <ellipse cx="60" cy="114" rx="30" ry="4" fill="#000" opacity="0.18" />
      <g className="sc-tail">
        <path d="M79 101 Q97 97 101 79 Q103 72 98 74 Q95 90 78 94 Z" fill="#c98b4f" stroke="#6e4423" strokeWidth="1.5" strokeLinejoin="round" />
        <path d="M99 74 Q103 72 101 79 Q100 76 97 76 Z" fill="#f3dcb6" />
      </g>
      <g className="sc-body">
        <path d="M38 112 Q33 84 46 72 Q60 64 74 72 Q87 84 82 112 Z" fill="#c98b4f" stroke="#6e4423" strokeWidth="1.5" strokeLinejoin="round" />
        <path d="M50 112 Q48 88 60 80 Q72 88 70 112 Z" fill="#f3dcb6" />
        {/* satchel */}
        <path d="M45 74 L80 103" stroke="#7a4f2a" strokeWidth="3" strokeLinecap="round" />
        <rect x="76" y="97" width="15" height="12" rx="3" fill="#8a5a33" stroke="#5a3519" strokeWidth="1.2" />
        <path d="M76 101 H91" stroke="#5a3519" strokeWidth="1.2" />
        <circle cx="83.5" cy="103.5" r="1.4" fill="#e8c46a" />
        {/* front legs and paws */}
        <rect x="44" y="93" width="11" height="18" rx="5" fill="#c98b4f" stroke="#6e4423" strokeWidth="1.3" />
        <rect x="65" y="93" width="11" height="18" rx="5" fill="#c98b4f" stroke="#6e4423" strokeWidth="1.3" />
        <ellipse cx="49.5" cy="111" rx="7" ry="3.6" fill="#f3dcb6" stroke="#6e4423" strokeWidth="1.2" />
        <ellipse cx="70.5" cy="111" rx="7" ry="3.6" fill="#f3dcb6" stroke="#6e4423" strokeWidth="1.2" />
        <path d="M47 110 v2.4 M52 110 v2.4 M68 110 v2.4 M73 110 v2.4" stroke="#b98c5a" strokeWidth="1" strokeLinecap="round" />
        {/* bandana */}
        <path d="M43 69 Q60 78 77 69 L73 76 Q60 84 47 76 Z" fill="#3f9a6b" stroke="#276b48" strokeWidth="1.2" strokeLinejoin="round" />
        <path d="M55.5 77 L64.5 77 L60 89 Z" fill="#3f9a6b" stroke="#276b48" strokeWidth="1.2" strokeLinejoin="round" />
        <circle cx="52" cy="74" r="1" fill="#e9f6ee" />
        <circle cx="67" cy="74.5" r="1" fill="#e9f6ee" />
        <circle cx="60" cy="83" r="1" fill="#e9f6ee" />
      </g>
      <g className="sc-head">
        <g className="sc-ear left">
          <path d="M42 30 Q29 37 30 57 Q31 71 40 73 Q47 66 46 48 Z" fill="#8a5a33" stroke="#5a3519" strokeWidth="1.4" strokeLinejoin="round" />
        </g>
        <g className="sc-ear right">
          <path d="M78 30 Q91 37 90 57 Q89 71 80 73 Q73 66 74 48 Z" fill="#8a5a33" stroke="#5a3519" strokeWidth="1.4" strokeLinejoin="round" />
        </g>
        <path d="M40 44 Q40 21 60 20 Q80 21 80 44 Q80 58 72 64 Q60 70 48 64 Q40 58 40 44 Z" fill="#c98b4f" stroke="#6e4423" strokeWidth="1.5" strokeLinejoin="round" />
        <path d="M57 21 Q60 33 58 45 L62 45 Q60 33 63 21 Z" fill="#f3dcb6" opacity="0.9" />
        <ellipse cx="60" cy="55" rx="13" ry="10" fill="#f3dcb6" stroke="#b98c5a" strokeWidth="1" />
        <g className="sc-eyes">
          <ellipse cx="51" cy="41" rx="3.2" ry="3.8" fill="#2b1d14" />
          <ellipse cx="69" cy="41" rx="3.2" ry="3.8" fill="#2b1d14" />
          <circle cx="52.2" cy="39.6" r="1.1" fill="#fff" />
          <circle cx="70.2" cy="39.6" r="1.1" fill="#fff" />
        </g>
        <g className="sc-lids" fill="#c98b4f">
          <rect x="47" y="36.5" width="8.5" height="9" rx="2" />
          <rect x="65" y="36.5" width="8.5" height="9" rx="2" />
        </g>
        <g className="sc-brows" stroke="#6e4423" strokeWidth="1.6" strokeLinecap="round" fill="none">
          <path className="b-left" d="M46.5 35 Q51 32.5 55 34.5" />
          <path className="b-right" d="M65 34.5 Q69 32.5 73.5 35" />
        </g>
        <path className="sc-tongue" d="M56.8 59.6 Q60 68 63.2 59.6 Z" fill="#ef7f8f" stroke="#b85565" strokeWidth="1" />
        <path d="M60 55.5 V58 M60 58 Q56 61.5 53 59 M60 58 Q64 61.5 67 59" stroke="#5a3519" strokeWidth="1.4" fill="none" strokeLinecap="round" />
        <g className="sc-nose">
          <path d="M54.5 49 Q60 46 65.5 49 Q65 54 60 55.5 Q55 54 54.5 49 Z" fill="#2b1d14" />
          <ellipse cx="58" cy="49" rx="1.8" ry="0.9" fill="#fff" opacity="0.6" />
        </g>
        <g className="sc-sniff" stroke="#8a93a1" strokeWidth="1.4" strokeLinecap="round" fill="none">
          <path d="M45 52 q-4 -1.5 -7 0.5" />
          <path d="M46 56 q-4 0 -6.5 2" />
          <path d="M75 52 q4 -1.5 7 0.5" />
          <path d="M74 56 q4 0 6.5 2" />
        </g>
      </g>
      <g className="sc-think">
        <circle cx="96" cy="22" r="11" fill="#fff" stroke="#c9ced6" strokeWidth="1.2" />
        <text x="96" y="27" textAnchor="middle" fontSize="15" fontWeight="700" fill="#5a6575" fontFamily="system-ui, sans-serif">
          ?
        </text>
      </g>
      <g className="sc-sparkle" fill="#f2c14e">
        <path d="M22 30 l2 5 5 2 -5 2 -2 5 -2 -5 -5 -2 5 -2z" />
        <path d="M98 40 l1.6 4 4 1.6 -4 1.6 -1.6 4 -1.6 -4 -4 -1.6 4 -1.6z" />
      </g>
    </svg>
  )
}

/** "Tell Bramble": opens his chat, about a job when one is given. */
export function ScoutButton({ job, label = `Tell ${SCOUT_NAME}`, className = 'btn sm ghost' }: { job?: ScoutJobRef | null; label?: string; className?: string }) {
  return (
    <button className={`${className} scout-btn`} onClick={() => openScout({ job })} title={`Tell ${SCOUT_NAME}, your job scout, what to look for`}>
      <ScoutSprite size={22} /> {label}
    </button>
  )
}

const RULES: { kind: ScoutChangeKind; label: string; placeholder: string }[] = [
  { kind: 'avoid_skill', label: 'jobs that need', placeholder: 'a skill, e.g. COBOL' },
  { kind: 'avoid_title', label: 'titles with', placeholder: 'a word, e.g. Sales' },
  { kind: 'avoid_company', label: 'jobs at', placeholder: 'a company' },
  { kind: 'max_years', label: 'jobs asking for more than', placeholder: 'years, e.g. 5' },
  { kind: 'avoid_level', label: 'this level:', placeholder: '' },
]
const LEVEL_OPTIONS = [
  ['senior', 'Senior'],
  ['lead', 'Lead, staff and principal'],
  ['manager', 'Manager'],
  ['director', 'Director and up'],
  ['junior', 'Junior'],
  ['intern', 'Internships'],
]

/** The chat with Bramble, mounted once; any page opens it with openScout(). */
export function ScoutPanel() {
  const [open, setOpen] = useState(false)
  const [job, setJob] = useState<ScoutJobRef | null>(null)
  const [state, setState] = useState<ScoutState | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [cheer, setCheer] = useState(false)
  const [view, setView] = useState<'chat' | 'memory'>('chat')
  const [error, setError] = useState<string | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    return onOpenScout((r) => {
      setOpen(true)
      setView('chat')
      setJob(r.job ?? null)
      if (r.text) setText(r.text)
      setError(null)
    })
  }, [])
  const refresh = useCallback(() => api.scout().then(setState).catch((e: Error) => setError(e.message)), [])
  useEffect(() => {
    if (!open) return
    void refresh()
    const t = window.setTimeout(() => input.current?.focus(), 120)
    return () => window.clearTimeout(t)
  }, [open, refresh])
  // While the chat is open, background AI work waits, so his answers come quickly. (The model loads only when asked.)
  useEffect(() => {
    if (!open) return
    void api.interviewCallHold(90, false).catch(() => undefined)
    const id = window.setInterval(() => void api.interviewCallHold(90, false).catch(() => undefined), 45000)
    return () => {
      window.clearInterval(id)
      void api.interviewCallHold(0).catch(() => undefined)
    }
  }, [open])
  useServerEvents((e) => {
    if (open && e.type === 'scout') void refresh()
  })
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [state?.messages.length, busy, open, view])
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])
  useEffect(() => {
    if (!cheer) return
    const t = window.setTimeout(() => setCheer(false), 2200)
    return () => window.clearTimeout(t)
  }, [cheer])

  if (!open) return null

  const run = async (work: () => Promise<ScoutState>) => {
    setBusy(true)
    setError(null)
    try {
      setState(await work())
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }
  const send = async () => {
    const words = text.trim()
    if (!words || busy) return
    setText('')
    setState((s) => (s ? { ...s, messages: [...s.messages, { id: -1, who: 'you', text: words, job_id: job?.id ?? null, proposal: null, at: '' }] } : s))
    if (!(await run(() => api.scoutChat(words, job?.id)))) setText(words)
  }
  const decide = async (m: ScoutMessage, apply: boolean, keep: number[]) => {
    if ((await run(() => api.scoutDecide(m.id, apply ? 'apply' : 'decline', keep))) && apply) setCheer(true)
  }
  const messages = state?.messages ?? []
  const lessons = state?.lessons ?? []

  return (
    <div className="overlay scout-overlay" onClick={() => setOpen(false)}>
      <aside className="drawer scout-panel" onClick={(e) => e.stopPropagation()} aria-label={`Talk to ${SCOUT_NAME}`}>
        <header className="sc-head">
          <ScoutSprite size={54} mood={busy ? 'thinking' : cheer ? 'happy' : 'idle'} />
          <div>
            <h2>{SCOUT_NAME}</h2>
            <p className="faint small">Your job scout. Tell me what’s off and I’ll remember it.</p>
          </div>
          <span className="spacer" />
          <button className="icon-btn" onClick={() => setOpen(false)} aria-label="Close">
            <Icon name="close" size={18} />
          </button>
        </header>

        <div className="seg sc-views" role="tablist">
          <button role="tab" aria-selected={view === 'chat'} className={view === 'chat' ? 'on' : ''} onClick={() => setView('chat')}>
            Chat
          </button>
          <button role="tab" aria-selected={view === 'memory'} className={view === 'memory' ? 'on' : ''} onClick={() => setView('memory')}>
            What he remembers{lessons.length ? ` (${lessons.length})` : ''}
          </button>
        </div>

        {view === 'memory' ? (
          <div className="sc-scroll">
            <p className="faint small sc-memory-intro">{SCOUT_NAME} checks every job against these, on every search. Forget one and the jobs it screened out come back.</p>
            {lessons.length === 0 ? (
              <p className="faint small">Nothing yet. Tell me what to skip in the chat, or add a rule here.</p>
            ) : (
              <ul className="sc-lessons">
                {lessons.map((l) => (
                  <Lesson key={l.id} lesson={l} onForget={() => run(() => api.scoutForget(l.id))} />
                ))}
              </ul>
            )}
            <AddRule onAdd={(kind, value) => run(() => api.scoutAddLesson(kind, value))} />
            {error && <div className="error-box small">{error}</div>}
          </div>
        ) : (
          <div className="sc-scroll">
            <div className="sc-msgs" aria-live="polite">
              <Bubble mood="idle">{SCOUT_INTRO}</Bubble>
              {messages.map((m) =>
                m.who === 'you' ? (
                  <div key={m.id} className="sc-msg you">
                    <p>{m.text}</p>
                  </div>
                ) : (
                  <Bubble key={m.id}>
                    <p>{m.text}</p>
                    <SayButton text={m.text} character="hound" />
                    {m.proposal && <Proposal message={m} busy={busy} onDecide={(apply, keep) => decide(m, apply, keep)} />}
                  </Bubble>
                ),
              )}
              {busy && (
                <Bubble mood="sniffing">
                  <span className="sc-dots" aria-label={`${SCOUT_NAME} is thinking`}>
                    <i />
                    <i />
                    <i />
                  </span>
                </Bubble>
              )}
              {error && <div className="error-box small">{error}</div>}
              <div ref={end} />
            </div>
          </div>
        )}

        {view === 'chat' && (
          <div className="sc-compose">
            {job && (
              <div className="sc-context">
                About <strong>{job.title}</strong>
                {job.company ? ` at ${job.company}` : ''}
                <button className="icon-btn" onClick={() => setJob(null)} aria-label="Not about this job">
                  <Icon name="close" size={14} />
                </button>
              </div>
            )}
            <div className={`sc-quick ${text.trim() ? 'hidden' : ''}`}>
              {QUICK_ASKS.map((q) => (
                <button
                  key={q.label}
                  className="chip toggle"
                  onClick={() => {
                    setText(q.text)
                    window.setTimeout(() => {
                      const el = input.current
                      if (el) {
                        el.focus()
                        el.setSelectionRange(q.text.length, q.text.length)
                      }
                    }, 0)
                  }}
                >
                  {q.label}
                </button>
              ))}
            </div>
            <form
              className="sc-form"
              onSubmit={(e) => {
                e.preventDefault()
                void send()
              }}
            >
              <textarea
                ref={input}
                rows={2}
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    void send()
                  }
                }}
                placeholder={`Tell ${SCOUT_NAME} what’s off about the jobs…`}
                aria-label={`Message to ${SCOUT_NAME}`}
              />
              <button className="btn primary" disabled={busy || !text.trim()}>
                Send
              </button>
            </form>
            {state && !state.ai && (
              <p className="faint small sc-noai">
                No AI is set up, so I only understand simple things like “no COBOL” or “nothing over 5 years”. You can also add a rule under What he remembers.
              </p>
            )}
          </div>
        )}
      </aside>
    </div>
  )
}

function Bubble({ children, mood = 'idle' }: { children: React.ReactNode; mood?: ScoutMood }) {
  return (
    <div className="sc-msg scout">
      <ScoutSprite size={32} mood={mood} />
      <div className="sc-bubble">{children}</div>
    </div>
  )
}

function Proposal({ message, busy, onDecide }: { message: ScoutMessage; busy: boolean; onDecide: (apply: boolean, keep: number[]) => void }) {
  const p = message.proposal!
  const [keep, setKeep] = useState<number[]>(() => p.changes.map((_, i) => i))
  if (p.status !== 'proposed') {
    const kept = new Set(p.kept ?? [])
    return (
      <ul className={`sc-changes settled ${p.status}`}>
        {p.changes.map((c, i) => (
          <li key={i} className={p.status === 'applied' && kept.has(i) ? 'on' : 'off'}>
            <Icon name={p.status === 'applied' && kept.has(i) ? 'check' : 'close'} size={14} /> {c.label}
          </li>
        ))}
      </ul>
    )
  }
  const toggle = (i: number) => setKeep((k) => (k.includes(i) ? k.filter((x) => x !== i) : [...k, i].sort()))
  return (
    <div className="sc-proposal">
      <ul className="sc-changes">
        {p.changes.map((c, i) => (
          <li key={i}>
            <label>
              <input type="checkbox" checked={keep.includes(i)} onChange={() => toggle(i)} />
              <span>
                {c.label}
                {c.impact ? (
                  <small>
                    Clears {c.impact} job{c.impact === 1 ? '' : 's'} from New jobs
                  </small>
                ) : null}
              </span>
            </label>
          </li>
        ))}
      </ul>
      <div className="row">
        <button className="btn primary sm" disabled={busy || !keep.length} onClick={() => onDecide(true, keep)}>
          Do it
        </button>
        <button className="btn ghost sm" disabled={busy} onClick={() => onDecide(false, [])}>
          Not quite
        </button>
      </div>
    </div>
  )
}

function Lesson({ lesson, onForget }: { lesson: ScoutLesson; onForget: () => void }) {
  return (
    <li>
      <div>
        <strong>{lesson.label}</strong>
        {lesson.said && <small>You said: “{lesson.said}”</small>}
        {lesson.skipped > 0 && (
          <small>
            {lesson.skipped} job{lesson.skipped === 1 ? '' : 's'} screened out so far
          </small>
        )}
      </div>
      <button className="btn sm ghost" onClick={onForget}>
        Forget
      </button>
    </li>
  )
}

function AddRule({ onAdd }: { onAdd: (kind: ScoutChangeKind, value: unknown) => Promise<boolean> }) {
  const [kind, setKind] = useState<ScoutChangeKind>('avoid_skill')
  const [value, setValue] = useState('')
  const [level, setLevel] = useState('senior')
  const rule = RULES.find((r) => r.kind === kind)!
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    const v = kind === 'avoid_level' ? level : kind === 'max_years' ? Number(value) : value.trim()
    if (kind !== 'avoid_level' && !value.trim()) return
    if (await onAdd(kind, v)) setValue('')
  }
  return (
    <form className="sc-add" onSubmit={submit}>
      <span className="small muted">Add one yourself: skip</span>
      <select value={kind} onChange={(e) => setKind(e.target.value as ScoutChangeKind)} aria-label="What to skip">
        {RULES.map((r) => (
          <option key={r.kind} value={r.kind}>
            {r.label}
          </option>
        ))}
      </select>
      {kind === 'avoid_level' ? (
        <select value={level} onChange={(e) => setLevel(e.target.value)} aria-label="Level">
          {LEVEL_OPTIONS.map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
      ) : (
        <input
          type={kind === 'max_years' ? 'number' : 'text'}
          min={kind === 'max_years' ? 0 : undefined}
          max={kind === 'max_years' ? 30 : undefined}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={rule.placeholder}
          aria-label={rule.placeholder}
        />
      )}
      <button className="btn sm">Add</button>
    </form>
  )
}
