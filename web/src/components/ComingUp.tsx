import { useEffect, useState } from 'react'
import { api, type Agenda, type AgendaItem, type Person } from '../api'
import { useServerEvents } from '../events'
import { sfx } from '../game/sfx'
import { Icon } from './Icon'
import { PersonMessage } from './People'
import { CloseFlow, DebriefDialog } from './Timeline'
import { useToast } from './Toasts'
import { dayDiff, dayPhrase, inDays, parseUtc, whenWord } from './when'
import './Timeline.css'

/** Home: interviews in the next two weeks, reminders that are due, and applications that have gone quiet.
 *  Hidden entirely when there's nothing to show. */
export function ComingUp({ onOpenJob, version }: { onOpenJob: (id: number) => void; version: number }) {
  const toast = useToast()
  const [agenda, setAgenda] = useState<Agenda | null>(null)
  const [debrief, setDebrief] = useState<AgendaItem | null>(null)
  const [closing, setClosing] = useState<{ id: number; title: string; company: string } | null>(null)
  const [tick, setTick] = useState(0)
  const [writing, setWriting] = useState<Person | null>(null)

  useEffect(() => {
    api.agenda().then(setAgenda).catch(() => undefined)
  }, [version, tick])
  useServerEvents((e) => {
    if (e.type === 'tracker') setTick((t) => t + 1)
  })
  const refresh = () => setTick((t) => t + 1)

  if (!agenda) return null
  const { items, quiet, past_interviews: past, people } = agenda
  if (!items.length && !quiet.length && !past.length && !people.length) return null

  return (
    <section className="home-section coming-up">
      <h3>Coming up</h3>
      <ul className="cu-list">
        {past.map((e) => (
          <li key={`p${e.id}`}>
            <Icon name="calendar" size={18} />
            <div className="cu-text">
              <button className="linkish" onClick={() => onOpenJob(e.job_id)}>
                {e.job_title} at {e.job_company}
              </button>
              <span className="cu-when">
                {e.title}, {dayPhrase(e.at)}
              </span>
            </div>
            <div className="cu-actions">
              <button className="btn sm primary" onClick={() => setDebrief(e)}>
                How did it go?
              </button>
            </div>
          </li>
        ))}
        {items.map((e) => {
          const at = parseUtc(e.at)
          const soon = e.kind === 'interview' && dayDiff(at) <= 1
          return (
            <li key={e.id}>
              <Icon name={e.kind === 'interview' ? 'calendar' : 'bell'} size={18} />
              <div className="cu-text">
                <button className="linkish" onClick={() => onOpenJob(e.job_id)}>
                  {e.title}
                </button>
                <span className={`cu-when ${soon ? 'soon' : ''}`}>
                  {e.job_title} at {e.job_company} · {e.kind === 'interview' ? whenWord(e.at) : at.getTime() < Date.now() ? 'due now' : dayPhrase(e.at)}
                </span>
              </div>
              <div className="cu-actions">
                {e.kind === 'interview' ? (
                  <button className="btn sm" onClick={() => onOpenJob(e.job_id)}>
                    Practice
                  </button>
                ) : (
                  <>
                    <button className="btn sm" onClick={() => onOpenJob(e.job_id)}>
                      {e.kind === 'thanks' ? 'Write it' : 'Draft it'}
                    </button>
                    <button
                      className="btn sm ghost"
                      onClick={async () => {
                        await api.updateEvent(e.id, { done: true })
                        sfx.claim()
                        refresh()
                      }}
                    >
                      <Icon name="check" size={14} /> Done
                    </button>
                    <button className="btn sm ghost" onClick={() => api.updateEvent(e.id, { at: inDays(3) }).then(refresh)} title="Remind me in 3 days">
                      Later
                    </button>
                  </>
                )}
              </div>
            </li>
          )
        })}
        {people.map((p) => (
          <li key={`ppl${p.id}`}>
            <Icon name="users" size={18} />
            <div className="cu-text">
              <span className="cu-who">Check in with {p.name}</span>
              <span className="cu-when">{[p.role, p.company].filter(Boolean).join(' at ') || p.how_label}</span>
            </div>
            <div className="cu-actions">
              <button className="btn sm" onClick={() => setWriting(p)}>
                Write
              </button>
              <button className="btn sm ghost" onClick={() => api.personContacted(p.id, null).then(refresh)}>
                <Icon name="check" size={14} /> Done
              </button>
            </div>
          </li>
        ))}
        {quiet.map((q) => (
          <li key={`q${q.job_id}`}>
            <Icon name="mail" size={18} />
            <div className="cu-text">
              <button className="linkish" onClick={() => onOpenJob(q.job_id)}>
                {q.job_title} at {q.job_company}
              </button>
              <span className="cu-when">No word in {q.days} days. That’s on them, not you.</span>
            </div>
            <div className="cu-actions">
              <button className="btn sm" onClick={() => setClosing({ id: q.job_id, title: q.job_title, company: q.job_company })}>
                Close it
              </button>
              <button
                className="btn sm ghost"
                onClick={async () => {
                  await api.keepWaiting(q.job_id)
                  toast('Still hoping', 'JobQuest will check back with you in two weeks.')
                  refresh()
                }}
              >
                Keep waiting
              </button>
            </div>
          </li>
        ))}
      </ul>
      {writing && <PersonMessage person={writing} onDone={() => (setWriting(null), refresh())} />}
      {debrief && <DebriefDialog event={debrief} onDone={() => (setDebrief(null), refresh())} />}
      {closing && <CloseFlow job={closing} initialReason="no_reply" onDone={() => (setClosing(null), refresh())} />}
    </section>
  )
}
