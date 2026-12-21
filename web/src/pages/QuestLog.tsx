import { useEffect, useState } from 'react'
import { api, type JobCard as Job, type UserStatus } from '../api'
import { AddJobButton } from '../components/AddJob'
import { Icon } from '../components/Icon'
import { JobCard } from '../components/JobCard'
import { Numbers } from '../components/Numbers'
import { PasteEmail } from '../components/PasteEmail'
import { PeopleSection } from '../components/People'
import { CloseFlow } from '../components/Timeline'
import { dayDiff, parseUtc, whenWord } from '../components/when'

const DEFAULT_FOLLOWUP = 'Follow up if you haven’t heard back'
import '../components/Timeline.css'

const touch = typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches // no dragging between columns on a phone

const COLUMNS: { status: Exclude<UserStatus, null | 'hidden'>; title: string }[] = [
  { status: 'saved', title: 'Saved' },
  { status: 'applied', title: 'Applied' },
  { status: 'interviewing', title: 'Interviewing' },
  { status: 'offer', title: 'Offers' },
  { status: 'closed', title: 'Closed' },
]
const STALE_DAYS = 7
const JOURNEY: { key: string; label: string; hint: string }[] = [
  { key: 'scouted', label: 'found', hint: 'Postings JobQuest found' },
  { key: 'reviewed', label: 'reviewed', hint: 'Got a full fit and legitimacy review' },
  { key: 'passed', label: 'matched', hint: 'Passed both checks' },
  { key: 'claimed', label: 'saved', hint: 'Kept for later' },
  { key: 'applied', label: 'applied', hint: 'Applications sent' },
  { key: 'interviews', label: 'interviews', hint: 'Interviews landed' },
  { key: 'offers', label: 'offers', hint: 'Offers received' },
]

/** Applications: where each job you kept stands, from saved to offer. */
export function QuestLog({ onOpenJob, version, onChanged }: { onOpenJob: (id: number) => void; version: number; onChanged: () => void }) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [dragOver, setDragOver] = useState<string | null>(null)
  const [journey, setJourney] = useState<Record<string, number> | null>(null)
  const [closing, setClosing] = useState<Job | null>(null)

  useEffect(() => {
    api.jobs('tracker').then(setJobs)
    api.jobStats().then((s) => setJourney(s.journey)).catch(() => undefined)
  }, [version])

  const move = async (id: number, status: UserStatus) => {
    if (status === 'closed') {
      const job = jobs.find((j) => j.id === id)
      if (job && job.user_status !== 'closed') return setClosing(job) // ask what happened first
    }
    setJobs((js) => js.map((j) => (j.id === id ? { ...j, user_status: status, status_updated_at: new Date().toISOString() } : j)))
    await api.setStatus(id, status)
    onChanged()
  }

  const isStale = (j: Job) =>
    (j.user_status === 'applied' || j.user_status === 'interviewing') &&
    j.status_updated_at != null &&
    Date.now() - new Date(j.status_updated_at + (j.status_updated_at.includes('+') || j.status_updated_at.endsWith('Z') ? '' : 'Z')).getTime() > STALE_DAYS * 86400000

  return (
    <div className="applications">
      <header className="page-head">
        <div>
          <h1>Applications</h1>
          <p>
            {touch ? 'Tap a job to move it along.' : 'Drag a card to the next column as things move along.'} You’ll get a reminder to follow up a week after you apply.
          </p>
        </div>
        <div className="row">
          <PasteEmail onChanged={() => (api.jobs('tracker').then(setJobs), onChanged())} className="btn ghost" />
          <AddJobButton className="btn" onAdded={(id) => (onChanged(), onOpenJob(id))} />
        </div>
      </header>

      <div className="board">
        {COLUMNS.map((col) => {
          const items = jobs.filter((j) => j.user_status === col.status)
          return (
            <div
              key={col.status}
              className={`board-col ${dragOver === col.status ? 'drop' : ''}`}
              onDragOver={(e) => (e.preventDefault(), setDragOver(col.status))}
              onDragLeave={() => setDragOver(null)}
              onDrop={(e) => {
                e.preventDefault()
                setDragOver(null)
                const id = Number(e.dataTransfer.getData('text/plain'))
                if (id) move(id, col.status)
              }}
            >
              <h3>
                {col.title} <span className="board-count">{items.length}</span>
              </h3>
              {items.map((j) => (
                <div key={j.id} draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', String(j.id))} className="col" style={{ gap: 4 }}>
                  {j.next_event ? <NextDate event={j.next_event} /> : isStale(j) && <span className="stale">Time to follow up?</span>}
                  <JobCard job={j} compact onOpen={() => onOpenJob(j.id)} />
                  {j.user_status === 'closed' && j.close_reason && <span className="close-chip">{CLOSED[j.close_reason]}</span>}
                </div>
              ))}
              {items.length === 0 && <div className="board-empty">{col.status === 'saved' ? 'Jobs you keep land here' : 'Nothing yet'}</div>}
            </div>
          )
        })}
      </div>

      {closing && (
        <CloseFlow
          job={closing}
          onDone={(closed) => {
            setClosing(null)
            if (closed) {
              api.jobs('tracker').then(setJobs)
              onChanged()
            }
          }}
        />
      )}

      <details className="more">
        <summary>
          People you know <Icon name="chevron" size={16} />
        </summary>
        <div className="panel" style={{ marginTop: 8 }}>
          <PeopleSection />
        </div>
      </details>

      {journey && (
        <details className="more">
          <summary>
            Your numbers so far <Icon name="chevron" size={16} />
          </summary>
          <Numbers version={version} />
          <h4 className="journey-title">From found to offer</h4>
          <div className="journey" aria-label="Your numbers so far">
            {JOURNEY.map((step) => (
              <div key={step.key} className={`journey-step ${(journey[step.key] ?? 0) > 0 ? 'on' : ''}`} title={step.hint}>
                <strong>{journey[step.key] ?? 0}</strong>
                <small>{step.label}</small>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

const CLOSED: Record<string, string> = {
  rejected: 'They said no',
  no_reply: 'No reply',
  withdrew: 'You withdrew',
  filled: 'Filled or pulled',
  declined: 'You declined',
  other: 'Closed',
}

function NextDate({ event }: { event: NonNullable<Job['next_event']> }) {
  const at = parseUtc(event.at)
  const due = event.kind !== 'interview' && at.getTime() < Date.now()
  const soon = event.kind === 'interview' && dayDiff(at) <= 1
  return (
    <span className={`card-date ${due ? 'due' : soon ? 'soon' : ''}`}>
      <Icon name={event.kind === 'interview' ? 'calendar' : 'bell'} size={13} />
      {event.kind === 'interview' ? whenWord(event.at) : due ? `${event.title === DEFAULT_FOLLOWUP ? 'Follow up' : event.title}: due` : `${event.title === DEFAULT_FOLLOWUP ? 'Follow up' : event.title} · ${whenWord(event.at, false)}`}
    </span>
  )
}
