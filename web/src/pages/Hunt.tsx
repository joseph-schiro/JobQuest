import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fitWord, formatPay, SENIORITY_LABEL, WORK_MODE, type JobCard as Job, type JobDetail, type PassReason, type Status } from '../api'
import { AddJobButton } from '../components/AddJob'
import { Icon } from '../components/Icon'
import { ScoutButton } from '../components/Scout'
import { useToast } from '../components/Toasts'
import { openScout, SCOUT_NAME } from '../game/scout'
import { sfx } from '../game/sfx'
import './Hunt.css'

type Decision = 'claim' | 'pass'
type Leaving = { id: number; dir: 'left' | 'right' | 'up' } | null

const REASONS: { key: PassReason; label: string }[] = [
  { key: 'pay', label: 'Pay' },
  { key: 'location', label: 'Location' },
  { key: 'skills', label: 'Skills' },
  { key: 'seniority', label: 'Level' },
  { key: 'company', label: 'Company' },
  { key: 'sketchy', label: 'Seems off' },
  { key: 'vibe', label: 'Not for me' },
]
const SWIPE = 110
const NOTES_KEY = 'jq-hunt-notes'

/** New jobs, one card at a time: keep the ones you like, pass on the rest. */
export function Hunt({
  feed,
  status,
  skills,
  drawerOpen,
  onOpenJob,
  onChanged,
  onGo,
}: {
  feed: Job[]
  status: Status
  skills: string[]
  drawerOpen: boolean
  onOpenJob: (id: number) => void
  onChanged: () => void
  onGo: (page: 'loot' | 'quests' | 'character') => void
}) {
  const toast = useToast()
  const [decided, setDecided] = useState<Map<number, Decision>>(new Map())
  const [history, setHistory] = useState<{ job: Job; action: Decision }[]>([])
  const [drag, setDrag] = useState({ dx: 0, dy: 0, active: false })
  const [leaving, setLeaving] = useState<Leaving>(null)
  const [passFor, setPassFor] = useState<Job | null>(null)
  const [demo, setDemo] = useState<'right' | 'left' | null>(null) // first-visit gesture demo
  const [session, setSession] = useState({ claimed: 0, passed: 0 })
  const [notes, setNotes] = useState(() => {
    try {
      return localStorage.getItem(NOTES_KEY) === '1'
    } catch {
      return false
    }
  })
  const start = useRef<{ x: number; y: number } | null>(null)
  const cardRef = useRef<HTMLDivElement>(null)
  const busy = useRef(false)

  // Undecided finds: new ones first, then best fit. Saved/applied/hidden jobs aren't here.
  const queue = useMemo(
    () =>
      feed
        .filter((j) => j.user_status == null && !decided.has(j.id))
        .sort((a, b) => Number(a.seen) - Number(b.seen) || (b.match_score ?? 0) - (a.match_score ?? 0)),
    [feed, decided],
  )
  const top = queue[0]
  const topId = top?.id

  // First visit ever: show how swiping works.
  useEffect(() => {
    if (topId == null) return
    let seen = true
    try {
      seen = localStorage.getItem('jq-hunt-demo') === '1'
      localStorage.setItem('jq-hunt-demo', '1')
    } catch {
      /* private mode: skip the demo */
    }
    if (seen) return
    const timers = [setTimeout(() => setDemo('right'), 700), setTimeout(() => setDemo('left'), 2000), setTimeout(() => setDemo(null), 3300)]
    return () => timers.forEach(clearTimeout)
    // Only for the first card of the first visit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topId == null])

  const decide = useCallback(
    async (action: Decision) => {
      if (!top || busy.current) return
      busy.current = true
      const job = top
      setLeaving({ id: job.id, dir: action === 'claim' ? 'right' : 'left' })
      if (action === 'claim') sfx.claim(1)
      else sfx.pass()
      setTimeout(() => {
        setDecided((m) => new Map(m).set(job.id, action))
        setHistory((h) => [...h.slice(-19), { job, action }])
        setLeaving(null)
        setDrag({ dx: 0, dy: 0, active: false })
        busy.current = false
      }, 240)
      setSession((s) => ({ claimed: s.claimed + (action === 'claim' ? 1 : 0), passed: s.passed + (action === 'pass' ? 1 : 0) }))
      setPassFor(action === 'pass' ? job : null)
      try {
        await api.decide(job.id, action)
      } catch (e) {
        sfx.error()
        toast("Couldn't save that", (e as Error).message)
      }
    },
    [top, toast],
  )

  const undo = useCallback(async () => {
    const last = history[history.length - 1]
    if (!last || busy.current) return
    setHistory((h) => h.slice(0, -1))
    setDecided((m) => {
      const next = new Map(m)
      next.delete(last.job.id)
      return next
    })
    setPassFor(null)
    setSession((s) => ({ claimed: s.claimed - (last.action === 'claim' ? 1 : 0), passed: s.passed - (last.action === 'pass' ? 1 : 0) }))
    sfx.click()
    await api.decide(last.job.id, 'undo').catch(() => undefined)
  }, [history])

  const inspect = useCallback(() => {
    if (!top) return
    sfx.click()
    onOpenJob(top.id)
  }, [top, onOpenJob])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (drawerOpen || e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.ctrlKey || e.metaKey) return
      if (document.querySelector('.levelup, .modal-overlay, .tour-overlay')) return // a dialog is in front
      const k = e.key.toLowerCase()
      if (k === 'arrowleft' || k === 'a') decide('pass')
      else if (k === 'arrowright' || k === 'd') decide('claim')
      else if (k === 'arrowup' || k === 'w' || k === 'enter') inspect()
      else if (k === 'backspace' || k === 'z') undo()
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [decide, inspect, undo, drawerOpen])

  // Pass-reason chips fade away on their own; answering is optional.
  useEffect(() => {
    if (!passFor) return
    const t = setTimeout(() => setPassFor(null), 5000)
    return () => clearTimeout(t)
  }, [passFor])

  const toggleNotes = () => {
    setNotes((n) => {
      try {
        localStorage.setItem(NOTES_KEY, n ? '0' : '1')
      } catch {
        /* private mode */
      }
      return !n
    })
  }

  const onPointerDown = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest('button')) return
    start.current = { x: e.clientX, y: e.clientY }
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    setDrag({ dx: 0, dy: 0, active: true })
  }
  const onPointerMove = (e: React.PointerEvent) => {
    if (!start.current) return
    setDrag({ dx: e.clientX - start.current.x, dy: e.clientY - start.current.y, active: true })
  }
  const onPointerUp = () => {
    if (!start.current) return
    start.current = null
    const { dx, dy } = drag
    if (dx > SWIPE) decide('claim')
    else if (dx < -SWIPE) decide('pass')
    else if (dy < -SWIPE && Math.abs(dx) < SWIPE) {
      setDrag({ dx: 0, dy: 0, active: false })
      inspect()
    } else setDrag({ dx: 0, dy: 0, active: false })
  }

  const done = session.claimed + session.passed
  const remaining = queue.length
  const head = (
    <header className="page-head">
      <div>
        <h1>New jobs</h1>
        <p>{remaining ? `${remaining} to review. Keep the ones you like, pass on the rest.` : 'Nothing new to review right now.'}</p>
      </div>
      <div className="row">
        <ScoutButton />
        <button className="btn sm ghost" onClick={undo} disabled={!history.length} title="Undo (Z)">
          Undo
        </button>
        {top && (
          <button className={`btn sm ${notes ? '' : 'ghost'} notes-toggle`} onClick={toggleNotes} aria-pressed={notes}>
            {notes ? 'Hide details' : 'Show details'}
          </button>
        )}
      </div>
    </header>
  )

  if (!top) {
    return (
      <div className="hunt-page">
        {head}
        {done > 0 ? (
          <HuntComplete session={session} onGo={onGo} onChanged={onChanged} />
        ) : (
          <div className="hunt-empty panel">
            <h2>All sorted</h2>
            <p className="muted">
              {status.scanner.current ? 'JobQuest is searching right now.' : 'JobQuest checks the job boards on its own; new jobs appear here.'} Found one
              somewhere else? Add it and JobQuest will check it for you.
            </p>
            <div className="row" style={{ justifyContent: 'center' }}>
              <button className="btn primary" onClick={() => api.scan().then(() => toast('Searching now', 'Checking the job boards.'))}>
                <Icon name="search" size={16} /> Search now
              </button>
              <AddJobButton className="btn" onAdded={onOpenJob} />
              <button className="btn ghost" onClick={() => onGo('quests')}>
                Applications
              </button>
            </div>
            <p className="faint small" style={{ marginTop: 14 }}>
              Not finding the right kind of jobs?{' '}
              <button className="linkish" onClick={() => openScout()}>
                Tell {SCOUT_NAME}, your job scout
              </button>
              , and he’ll adjust the searches.
            </p>
          </div>
        )}
      </div>
    )
  }

  const rot = drag.dx / 22
  const stamp = Math.min(1, Math.abs(drag.dx) / SWIPE)
  const style: React.CSSProperties =
    leaving?.id === top.id
      ? { transform: `translate(${leaving.dir === 'right' ? 130 : -130}%, ${drag.dy}px) rotate(${leaving.dir === 'right' ? 12 : -12}deg)`, opacity: 0, transition: 'transform 0.24s ease-in, opacity 0.24s ease-in' }
      : demo
        ? { transform: `translate(${demo === 'right' ? 60 : -60}px, 0) rotate(${demo === 'right' ? 3 : -3}deg)`, transition: 'transform 0.6s ease' }
        : { transform: `translate(${drag.dx}px, ${drag.dy * 0.5}px) rotate(${rot}deg)`, transition: drag.active ? 'none' : 'transform 0.25s ease' }

  return (
    <div className="hunt-page">
      {head}
      <div className={`hunt-layout ${notes ? 'with-notes' : ''}`}>
        <div className="hunt">
          <div className="hunt-stage">
            {queue.slice(1, 3).reverse().map((j, i, arr) => (
              <div key={j.id} className="hcard behind" style={{ transform: `translateY(${(arr.length - i) * 8}px) scale(${1 - (arr.length - i) * 0.03})` }}>
                <div className="hcard-back" />
              </div>
            ))}
            <div
              ref={cardRef}
              key={top.id}
              className="hcard top"
              style={style}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
              onPointerCancel={onPointerUp}
              role="group"
              aria-label={`${top.title} at ${top.company}`}
            >
              <CardFront job={top} skills={skills} />
              <div className="stamp keep" style={{ opacity: demo === 'right' ? 1 : drag.dx > 0 ? stamp : 0 }}>
                Keep
              </div>
              <div className="stamp pass" style={{ opacity: demo === 'left' ? 1 : drag.dx < 0 ? stamp : 0 }}>
                Pass
              </div>
            </div>
          </div>

          {demo && <div className="hunt-demo-tip">{demo === 'right' ? 'Swipe right (or press →) to keep a job' : 'Swipe left (or press ←) to pass'}</div>}
          {passFor ? (
            <div className="pass-why" role="group" aria-label="Why pass?">
              <span className="faint small">Why pass? (optional)</span>
              <div className="pass-chips">
                {REASONS.map((r) => (
                  <button
                    key={r.key}
                    className="chip toggle"
                    onClick={() => {
                      api.passReason(passFor.id, r.key).catch(() => undefined)
                      setPassFor(null)
                      sfx.click()
                    }}
                  >
                    {r.label}
                  </button>
                ))}
                <button
                  className="chip toggle scout-chip"
                  onClick={() => {
                    openScout({ job: { id: passFor.id, title: passFor.title, company: passFor.company } })
                    setPassFor(null)
                  }}
                >
                  Tell {SCOUT_NAME} to skip jobs like this
                </button>
              </div>
            </div>
          ) : (
            <div className="hunt-actions">
              <button className="btn hunt-btn pass" onClick={() => decide('pass')} title="Pass (← or A)">
                <Icon name="close" size={18} /> Pass
              </button>
              <button className="btn ghost hunt-btn details" onClick={inspect} title="Details (↑ or Enter)">
                Details
              </button>
              <button className="btn primary hunt-btn keep" onClick={() => decide('claim')} title="Keep (→ or D)">
                <Icon name="check" size={18} /> Keep
              </button>
            </div>
          )}
          <div className="hunt-meta faint small">
            {done > 0 && (
              <span>
                {session.claimed} kept · {session.passed} passed
              </span>
            )}
            <span className="key-hints">
              <kbd>←</kbd> pass <kbd>→</kbd> keep <kbd>↑</kbd> details <kbd>Z</kbd> undo
            </span>
            <span className="touch-only">Swipe the card, or use the buttons</span>
          </div>
        </div>
        {notes && <FieldNotes job={top} onInspect={inspect} />}
      </div>
    </div>
  )
}

/** The details for the card in front of you, beside it (on wide screens). */
function FieldNotes({ job, onInspect }: { job: Job; onInspect: () => void }) {
  const [detail, setDetail] = useState<JobDetail | null>(null)
  useEffect(() => {
    setDetail(null)
    let live = true
    const t = window.setTimeout(() => {
      api.job(job.id).then((d) => live && setDetail(d)).catch(() => undefined)
    }, 250)
    return () => {
      live = false
      window.clearTimeout(t)
    }
  }, [job.id])
  const m = detail?.match_detail
  const checks = detail?.brief_checks?.must_have ?? []
  const concerns = detail?.legit_detail?.review?.concerns ?? []
  return (
    <aside className="hunt-notes panel" aria-label="Details">
      {!detail ? (
        <p className="faint small pulse">Reading the posting…</p>
      ) : (
        <>
          {m?.verdict && <p className="notes-verdict">{m.verdict}</p>}
          {m?.toward_goal != null && (
            <p className="notes-path small">
              Toward your path: <b>{m.toward_goal}%</b> {m.goal_note}
            </p>
          )}
          {checks.length > 0 && (
            <>
              <h4>Must have</h4>
              <ul className="notes-checks">
                {checks.slice(0, 7).map((c, i) => (
                  <li key={i} className={c.status}>
                    <span className="mark">{c.status === 'have' ? <Icon name="check" size={12} /> : c.status === 'gap' ? '!' : '·'}</span>
                    {c.text}
                  </li>
                ))}
              </ul>
            </>
          )}
          {(m?.why_fits?.length ?? 0) > 0 && (
            <>
              <h4>Why it fits</h4>
              <ul className="notes-list">
                {m!.why_fits!.slice(0, 3).map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </>
          )}
          {(m?.gaps?.length ?? 0) > 0 && (
            <>
              <h4>Gaps</h4>
              <ul className="notes-list">
                {m!.gaps!.slice(0, 3).map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </>
          )}
          {concerns.length > 0 && (
            <>
              <h4>Watch out for</h4>
              <ul className="notes-list bad">
                {concerns.slice(0, 3).map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </>
          )}
          <button className="btn sm" onClick={onInspect}>
            Open the full job
          </button>
        </>
      )}
    </aside>
  )
}

function CardFront({ job, skills }: { job: Job; skills: string[] }) {
  const g = job.glance
  const pay = formatPay(g?.pay)
  const mode = WORK_MODE[g?.work_mode ?? 'unclear'] ?? WORK_MODE.unclear
  const known = skills.map((s) => s.toLowerCase()).filter((s) => s.length > 1)
  const reqs = (g?.must_have?.length ? g.must_have : []).slice(0, 4)
  const has = (text: string) => known.some((k) => new RegExp(`(^|[^\\w+#])${k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}([^\\w+#]|$)`, 'i').test(text))
  const schedule = g?.schedule?.split(' · ')[0] || job.employment_type
  const fit = job.match_score ?? 0
  return (
    <div className="hcard-front">
      <div className="hcard-tags">
        <span className={`fit-chip ${fit >= 85 ? 'great' : fit >= 70 ? 'good' : 'meh'}`}>
          <b>{fit}%</b> {fitWord(job.match_score)}
        </span>
        {(job.legit_score ?? 100) < 60 && <span className="warn-chip">Check this one carefully</span>}
        {job.ghost && (
          <span className={`ghost-chip ${job.ghost.level}`} title={job.ghost.reasons.join('\n')}>
            {job.ghost.level === 'likely' ? 'Likely a ghost job' : 'Maybe a ghost job'}
          </span>
        )}
        {(job.toward_goal ?? 0) >= 60 && <span className="path-chip">On your path</span>}
      </div>
      <div>
        <div className="hcard-title">{job.title}</div>
        <div className="hcard-company">{job.company}</div>
      </div>
      <div className="hcard-facts loot-facts">
        <span className={pay ? '' : 'dim'}>
          <Icon name="coin" size={15} /> {pay ?? 'Pay not listed'}
        </span>
        <span>
          <Icon name={mode.icon} size={15} /> {mode.label}
        </span>
        {SENIORITY_LABEL[g?.seniority ?? ''] && (
          <span>
            <Icon name="star" size={15} /> {SENIORITY_LABEL[g?.seniority ?? '']}
          </span>
        )}
        {schedule && (
          <span>
            <Icon name="clock" size={15} /> {schedule}
          </span>
        )}
      </div>
      {g?.summary && <p className="hcard-summary">{g.summary}</p>}
      {job.verdict && (
        <p className="hcard-verdict">
          <span>{job.verdict}</span>
        </p>
      )}
      {reqs.length > 0 && (
        <ul className="hcard-reqs" aria-label="Must-haves">
          {reqs.map((r) => (
            <li key={r} className={has(r) ? 'have' : ''}>
              <span className="mark">{has(r) && <Icon name="check" size={12} />}</span>
              <span>{r}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function HuntComplete({ session, onGo, onChanged }: { session: { claimed: number; passed: number }; onGo: (p: 'loot' | 'quests' | 'character') => void; onChanged: () => void }) {
  const [reasons, setReasons] = useState<Partial<Record<PassReason, number>>>({})
  useEffect(() => {
    api.huntInsights().then((r) => setReasons(r.pass_reasons)).catch(() => undefined)
    onChanged()
    // Once, when everything is sorted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const top = Object.entries(reasons).sort((a, b) => (b[1] ?? 0) - (a[1] ?? 0))[0]
  const tips: Record<string, string> = {
    pay: 'You pass on pay a lot. Raising your minimum pay in your preferences filters those out before you see them.',
    location: 'Location is a common dealbreaker for you. Tighten your work modes or locations in your preferences.',
    skills: "Many jobs don't match your skills. Re-check your target roles, or have the AI read your resume again.",
    seniority: 'The level is often off. Set the seniority you want in your preferences.',
    sketchy: 'Lots of jobs feel off to you. Raise the minimum legitimacy in Settings.',
  }
  return (
    <div className="hunt-done panel">
      <h2>All done for now</h2>
      <p className="muted">
        You kept {session.claimed} and passed on {session.passed}. Nice work.
      </p>
      {top && (top[1] ?? 0) >= 3 && tips[top[0]] && (
        <div className="info-box small">
          {tips[top[0]]} Or just{' '}
          <button className="linkish" onClick={() => openScout()}>
            tell {SCOUT_NAME}
          </button>{' '}
          what’s off.
        </div>
      )}
      <div className="row" style={{ justifyContent: 'center' }}>
        {session.claimed > 0 && (
          <button className="btn primary" onClick={() => onGo('quests')}>
            See the ones you kept
          </button>
        )}
        <button className="btn ghost" onClick={() => onGo('loot')}>
          All matches
        </button>
      </div>
    </div>
  )
}
