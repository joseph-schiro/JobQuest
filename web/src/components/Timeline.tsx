import { useState } from 'react'
import { api, type Care, type CloseReason, type InterviewKind, type JobDetail, type JobEvent, type Reward } from '../api'
import { sfx } from '../game/sfx'
import { Icon, type IconName } from './Icon'
import { Raven } from './Raven'
import { SayButton } from './SayButton'
import { useToast } from './Toasts'
import { dayPhrase, fromLocal, inDays, localParts, parseUtc, whenWord } from './when'
import { WizardSprite } from './Wizard'
import './Timeline.css'

const INTERVIEW_KINDS: { key: InterviewKind; label: string }[] = [
  { key: 'phone', label: 'Phone call' },
  { key: 'video', label: 'Video call' },
  { key: 'onsite', label: 'In person' },
  { key: 'assessment', label: 'Test or assignment' },
]
const CLOSE_OPTIONS: { key: CloseReason; label: string; hint: string }[] = [
  { key: 'rejected', label: 'They said no', hint: 'An email, a call, or a portal update' },
  { key: 'no_reply', label: 'Never heard back', hint: 'It’s been long enough' },
  { key: 'withdrew', label: 'I withdrew', hint: 'Not the right fit after all' },
  { key: 'filled', label: 'The job was filled or pulled', hint: 'The listing closed' },
  { key: 'declined', label: 'I turned down an offer', hint: 'You chose' },
  { key: 'other', label: 'Something else', hint: '' },
]
const SCHEDULED = new Set(['interview', 'followup', 'thanks'])

function eventIcon(e: JobEvent): IconName {
  if (e.kind === 'interview') return e.detail === 'phone' ? 'phone' : e.detail === 'assessment' ? 'doc' : 'calendar'
  if (e.kind === 'followup' || e.kind === 'thanks') return 'bell'
  if (e.kind === 'closed') return 'close'
  if (e.kind === 'offer') return 'spark'
  return 'check'
}

/** The dates on one job: interviews and reminders coming up, and what's happened so far. */
export function JobTimeline({ job, onChanged, startAdding }: { job: JobDetail; onChanged: () => void; startAdding?: 'interview' | 'reminder' | null }) {
  const [adding, setAdding] = useState<'interview' | 'reminder' | null>(startAdding ?? null)
  const [debrief, setDebrief] = useState<JobEvent | null>(null)
  const [moving, setMoving] = useState<number | null>(null)
  const now = Date.now()
  const upcoming = job.events.filter((e) => SCHEDULED.has(e.kind) && !e.done).sort((a, b) => parseUtc(a.at).getTime() - parseUtc(b.at).getTime())
  const history = job.events.filter((e) => !SCHEDULED.has(e.kind) || e.done).sort((a, b) => parseUtc(b.at).getTime() - parseUtc(a.at).getTime())
  const closed = job.user_status === 'closed' || job.user_status === 'hidden'

  const update = async (e: JobEvent, changes: Partial<JobEvent>) => {
    await api.updateEvent(e.id, changes)
    onChanged()
  }

  return (
    <section className="tl">
      <div className="tl-head">
        <h3>Dates</h3>
        <span className="spacer" />
        {!closed && (
          <>
            <button className="btn sm" onClick={() => setAdding(adding === 'interview' ? null : 'interview')}>
              <Icon name="calendar" size={15} /> Add an interview
            </button>
            <button className="btn sm ghost" onClick={() => setAdding(adding === 'reminder' ? null : 'reminder')}>
              <Icon name="bell" size={15} /> Remind me
            </button>
          </>
        )}
      </div>
      {adding === 'interview' && <InterviewForm jobId={job.id} onCancel={() => setAdding(null)} onSaved={() => (setAdding(null), onChanged())} />}
      {adding === 'reminder' && <ReminderForm jobId={job.id} onCancel={() => setAdding(null)} onSaved={() => (setAdding(null), onChanged())} />}

      {upcoming.length > 0 && (
        <ul className="tl-list">
          {upcoming.map((e) => {
            const past = parseUtc(e.at).getTime() < now
            return (
              <li key={e.id} className={`tl-item ${e.kind} ${past ? 'due' : ''}`}>
                <span className="tl-icon">
                  <Icon name={eventIcon(e)} size={16} />
                </span>
                <div className="tl-text">
                  <strong>{e.title}</strong>
                  <span className="faint small">
                    {e.kind === 'interview' ? whenWord(e.at) : past ? `Due ${dayPhrase(e.at)}` : whenWord(e.at, false)}
                    {e.note && ` · ${e.note}`}
                  </span>
                  {moving === e.id && <MoveForm at={e.at} onCancel={() => setMoving(null)} onSave={(at) => (setMoving(null), update(e, { at }))} />}
                </div>
                <div className="tl-actions">
                  {e.kind === 'interview' ? (
                    past ? (
                      <button className="btn sm primary" onClick={() => setDebrief(e)}>
                        How did it go?
                      </button>
                    ) : (
                      <>
                        <a className="btn sm ghost" href={api.calendarUrl(e.id)} download title="Add it to Outlook, Google Calendar or your phone">
                          <Icon name="download" size={14} /> Calendar
                        </a>
                        <button className="btn sm ghost" onClick={() => setMoving(e.id)}>
                          Move
                        </button>
                      </>
                    )
                  ) : (
                    <>
                      {(e.kind === 'thanks' || e.title.startsWith('Follow up') || e.title.startsWith('Check in')) && (
                        <Raven job={job} quietDays={null} compact kind={e.kind === 'thanks' ? 'thanks' : 'followup'} label="Draft it" onSent={onChanged} />
                      )}
                      <button className="btn sm" onClick={() => (sfx.claim(), update(e, { done: true }))}>
                        <Icon name="check" size={14} /> Done
                      </button>
                      <button className="btn sm ghost" onClick={() => update(e, { at: inDays(7) })} title="Remind me in a week">
                        Later
                      </button>
                    </>
                  )}
                  <button className="icon-btn" aria-label="Remove" title="Remove" onClick={() => api.deleteEvent(e.id).then(onChanged)}>
                    <Icon name="close" size={14} />
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {upcoming.length === 0 && !adding && !closed && (
        <p className="faint small tl-empty">
          {job.user_status === 'applied'
            ? 'Nothing scheduled. JobQuest reminds you to follow up a week after you apply.'
            : 'Got an interview? Add it here for a reminder the day before and an hour before.'}
        </p>
      )}

      {history.length > 0 && (
        <ul className="tl-history">
          {history.map((e) => (
            <li key={e.id}>
              <Icon name={eventIcon(e)} size={13} />
              <span>
                <b>{e.title}</b> · {whenWord(e.at, false)}
                {e.note && <span className="tl-note"> {e.note}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      {debrief && <DebriefDialog event={debrief} onDone={() => (setDebrief(null), onChanged())} />}
    </section>
  )
}

function InterviewForm({ jobId, onSaved, onCancel }: { jobId: number; onSaved: () => void; onCancel: () => void }) {
  const toast = useToast()
  const tomorrow = localParts(new Date(Date.now() + 86400000))
  const [date, setDate] = useState(tomorrow.date)
  const [time, setTime] = useState('10:00')
  const [kind, setKind] = useState<InterviewKind>('video')
  const [who, setWho] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      const res = await api.addInterview(jobId, { at: fromLocal(date, time), kind, with_whom: who, note })
      sfx.apply()
      toast('Interview added', res.moved ? 'Moved to Interviewing. You’ll get a reminder the day before and an hour before.' : 'You’ll get a reminder the day before and an hour before.')
      onSaved()
    } catch (e) {
      toast('Couldn’t add it', (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="tl-form">
      <div className="tl-row">
        <label className="field">
          Day
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="field">
          Time
          <input type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        </label>
      </div>
      <div className="tl-chips" role="group" aria-label="What kind of interview">
        {INTERVIEW_KINDS.map((k) => (
          <button key={k.key} className={`chip toggle ${kind === k.key ? 'on' : ''}`} onClick={() => setKind(k.key)}>
            {k.label}
          </button>
        ))}
      </div>
      <label className="field">
        With <span className="hint">(optional)</span>
        <input type="text" value={who} placeholder="e.g. Dana, the hiring manager" onChange={(e) => setWho(e.target.value)} />
      </label>
      <label className="field">
        Notes <span className="hint">(optional: a link, an address, what to bring)</span>
        <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="row">
        <button className="btn primary sm" onClick={save} disabled={busy || !date}>
          {busy ? <span className="spinner" /> : <Icon name="check" size={14} />} Save
        </button>
        <button className="btn sm ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}

function ReminderForm({ jobId, onSaved, onCancel }: { jobId: number; onSaved: () => void; onCancel: () => void }) {
  const [title, setTitle] = useState('Follow up')
  const [date, setDate] = useState(localParts(new Date(Date.now() + 3 * 86400000)).date)
  const quick = (days: number) => setDate(localParts(new Date(Date.now() + days * 86400000)).date)
  const save = async () => {
    await api.addReminder(jobId, fromLocal(date, '09:00'), title)
    onSaved()
  }
  return (
    <div className="tl-form">
      <label className="field">
        Remind me to
        <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <div className="tl-row">
        <label className="field">
          On
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <div className="tl-chips">
          <button className="chip toggle" onClick={() => quick(1)}>
            Tomorrow
          </button>
          <button className="chip toggle" onClick={() => quick(3)}>
            In 3 days
          </button>
          <button className="chip toggle" onClick={() => quick(7)}>
            Next week
          </button>
        </div>
      </div>
      <div className="row">
        <button className="btn primary sm" onClick={save} disabled={!date || !title.trim()}>
          <Icon name="check" size={14} /> Save
        </button>
        <button className="btn sm ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}

function MoveForm({ at, onSave, onCancel }: { at: string; onSave: (at: string) => void; onCancel: () => void }) {
  const start = localParts(parseUtc(at))
  const [date, setDate] = useState(start.date)
  const [time, setTime] = useState(start.time)
  return (
    <div className="tl-row tl-move">
      <input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label="New day" />
      <input type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-label="New time" />
      <button className="btn sm primary" onClick={() => onSave(fromLocal(date, time))}>
        Save
      </button>
      <button className="btn sm ghost" onClick={onCancel}>
        Cancel
      </button>
    </div>
  )
}

const DEBRIEF_REPLY = {
  great: 'Lovely. Write down what worked while it’s fresh: it’s your script for next time.',
  okay: 'Okay is a real result. Most interviews feel like this from the inside.',
  rough: 'Rough ones still count as practice, and they get easier. Be kind to yourself tonight.',
}

/** After an interview: how it felt and what to remember. Then a thank-you reminder appears. */
export function DebriefDialog({ event, onDone }: { event: JobEvent & { job_title?: string; job_company?: string }; onDone: () => void }) {
  const [feeling, setFeeling] = useState<'great' | 'okay' | 'rough' | null>(null)
  const [note, setNote] = useState('')
  const [saved, setSaved] = useState<Reward | null>(null)
  const save = async () => {
    if (!feeling) return
    const res = await api.debrief(event.id, feeling, note)
    sfx.claim()
    setSaved(res.reward)
  }
  return (
    <div className="modal-overlay" onClick={onDone}>
      <div className="modal tl-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="How did the interview go?">
        <h3>How did it go?</h3>
        <p className="muted small" style={{ margin: 0 }}>
          {event.title}
          {event.job_title && ` · ${event.job_title} at ${event.job_company}`}
        </p>
        {!saved ? (
          <>
            <div className="tl-feel" role="group" aria-label="How it felt">
              {(['great', 'okay', 'rough'] as const).map((f) => (
                <button key={f} className={`tl-feel-btn ${feeling === f ? 'on' : ''}`} onClick={() => setFeeling(f)}>
                  {f === 'great' ? 'It went well' : f === 'okay' ? 'It was okay' : 'It was rough'}
                </button>
              ))}
            </div>
            <label className="field">
              Anything to remember? <span className="hint">(questions they asked, names, next steps)</span>
              <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div className="row">
              <button className="btn primary" disabled={!feeling} onClick={save}>
                Save
              </button>
              <button className="btn ghost" onClick={onDone}>
                Not now
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="tl-care-line">
              <WizardSprite size={56} mood="happy" />
              <p>{feeling && DEBRIEF_REPLY[feeling]}</p>
            </div>
            <p className="small muted">A reminder to send a short thank-you note is waiting in Coming up.{saved.xp_gained ? ` +${saved.xp_gained} XP.` : ''}</p>
            <div className="row">
              <button className="btn primary" onClick={onDone}>
                Done
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

/** Closing a job: what happened, then a short, kind moment instead of silence. */
export function CloseFlow({ job, onDone, initialReason, initialNote }: { job: { id: number; title: string; company: string }; onDone: (closed: boolean) => void; initialReason?: CloseReason; initialNote?: string }) {
  const [reason, setReason] = useState<CloseReason | null>(initialReason ?? null)
  const [note, setNote] = useState(initialNote ?? '')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<{ care: Care; reward: Reward } | null>(null)
  const submit = async () => {
    if (!reason) return
    setBusy(true)
    try {
      setResult(await api.closeJob(job.id, reason, note))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="modal-overlay" onClick={() => onDone(result != null)}>
      <div className="modal tl-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Close this job">
        {!result ? (
          <>
            <h3>What happened?</h3>
            <p className="muted small" style={{ margin: 0 }}>
              {job.title} at {job.company}
            </p>
            <div className="tl-reasons">
              {CLOSE_OPTIONS.map((o) => (
                <button key={o.key} className={`tl-reason ${reason === o.key ? 'on' : ''}`} onClick={() => setReason(o.key)}>
                  <strong>{o.label}</strong>
                  {o.hint && <span className="faint small">{o.hint}</span>}
                </button>
              ))}
            </div>
            <label className="field">
              Anything to remember? <span className="hint">(optional, just for you)</span>
              <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div className="row">
              <button className="btn primary" disabled={!reason || busy} onClick={submit}>
                Close it
              </button>
              <button className="btn ghost" onClick={() => onDone(false)}>
                Cancel
              </button>
            </div>
          </>
        ) : (
          <CareCard care={result.care} reward={result.reward} jobId={job.id} onDone={() => onDone(true)} />
        )}
      </div>
    </div>
  )
}

function CareCard({ care, reward, jobId, onDone }: { care: Care; reward: Reward; jobId: number; onDone: () => void }) {
  const toast = useToast()
  const [plan, setPlan] = useState('')
  const [planSaved, setPlanSaved] = useState(care.plan)
  const [reflection, setReflection] = useState('')
  const [reflected, setReflected] = useState(false)
  const [rested, setRested] = useState(false)
  return (
    <div className="tl-care">
      <div className="tl-care-line">
        <WizardSprite size={64} mood={care.reason === 'declined' ? 'happy' : 'idle'} />
        <div>
          <h3>{care.title}</h3>
          <p>{care.body}</p>
          <SayButton text={`${care.title} ${care.body}`} character="wizard" />
          {care.count_line && <p className="small muted">{care.count_line}</p>}
        </div>
      </div>
      {reward.xp_gained > 0 && <p className="tl-xp small">+{reward.xp_gained} XP {care.reason === 'rejected' ? 'for facing it' : 'for closing the loop'}</p>}

      {planSaved ? (
        <div className="tl-plan">
          <span className="faint small">{care.plan ? 'Your plan for a day like this' : 'Saved. Next time, this will be here waiting'}</span>
          <p>{planSaved}</p>
        </div>
      ) : (
        care.ask_plan && (
          <div className="tl-plan ask">
            <label className="field">
              When I get a no, I will…
              <span className="hint">Write it once. JobQuest shows it to you the next time one arrives.</span>
              <input type="text" value={plan} placeholder="e.g. take a walk, then text my sister" onChange={(e) => setPlan(e.target.value)} />
            </label>
            <button className="btn sm" disabled={!plan.trim()} onClick={() => api.setSetbackPlan(plan).then((r) => setPlanSaved(r.plan))}>
              Save my plan
            </button>
          </div>
        )
      )}

      {care.reflect &&
        (reflected ? (
          <p className="small muted">Saved privately with this job.</p>
        ) : (
          <details className="more tl-reflect">
            <summary>
              What would you tell a friend who got this news? <Icon name="chevron" size={15} />
            </summary>
            <textarea rows={3} value={reflection} onChange={(e) => setReflection(e.target.value)} placeholder="Only you will see this." />
            <button className="btn sm" disabled={!reflection.trim()} onClick={() => api.reflect(jobId, reflection).then(() => setReflected(true))}>
              Keep it
            </button>
          </details>
        ))}

      {care.reason === 'rejected' && (
        <p className="small" style={{ margin: 0 }}>
          <a href="#journal" onClick={onDone}>
            Write about it in your journal
          </a>{' '}
          <span className="faint">(private, never scored)</span>
        </p>
      )}

      {care.steps.length > 0 && (
        <div className="tl-steps">
          <span className="faint small">If you want something to do next</span>
          <ul>
            {care.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="row">
        <button className="btn primary" onClick={onDone}>
          Okay
        </button>
        {care.reason === 'rejected' && !rested && (
          <button
            className="btn ghost"
            onClick={async () => {
              await api.rest()
              setRested(true)
              toast('Rest day taken', 'The rest of today is yours. Your streak is safe.')
            }}
          >
            <Icon name="moon" size={15} /> Take the rest of the day off
          </button>
        )}
      </div>
    </div>
  )
}
