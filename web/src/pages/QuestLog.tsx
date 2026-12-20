import { useEffect, useState } from 'react'
import { api, type JobCard as Job, type UserStatus } from '../api'
import { AddJobButton } from '../components/AddJob'
import { Icon } from '../components/Icon'
import { JobCard } from '../components/JobCard'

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

  useEffect(() => {
    api.jobs('tracker').then(setJobs)
    api.jobStats().then((s) => setJourney(s.journey)).catch(() => undefined)
  }, [version])

  const move = async (id: number, status: UserStatus) => {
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
          <p>Drag a card to the next column as things move along. Anything quiet for a week gets a follow-up nudge.</p>
        </div>
        <AddJobButton className="btn" onAdded={(id) => (onChanged(), onOpenJob(id))} />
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
                  {isStale(j) && <span className="stale">Time to follow up?</span>}
                  <JobCard job={j} compact onOpen={() => onOpenJob(j.id)} />
                </div>
              ))}
              {items.length === 0 && <div className="board-empty">{col.status === 'saved' ? 'Jobs you keep land here' : 'Nothing yet'}</div>}
            </div>
          )
        })}
      </div>

      {journey && (
        <details className="more">
          <summary>
            Your numbers so far <Icon name="chevron" size={16} />
          </summary>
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
