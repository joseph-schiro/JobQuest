import { useState } from 'react'
import { api, type EmailRead } from '../api'
import { sfx } from '../game/sfx'
import { Icon } from './Icon'
import { CloseFlow } from './Timeline'
import { useToast } from './Toasts'
import { fromLocal, localParts, parseUtc } from './when'
import { WizardWorking } from './Wizard'
import './Timeline.css'
import { kept } from '../host'

const ACTION: Record<string, string> = {
  interview: 'Move it to Interviewing',
  next_step: 'Add it to my to-do list',
  offer: 'Mark it as an offer',
  received: 'Note it on the timeline',
  other: 'Note it on the timeline',
}

/** "Got an email?": paste a reply from an employer; JobQuest says what it means and offers to update the tracker. */
export function PasteEmail({ onChanged, className = 'btn' }: { onChanged: () => void; className?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button className={className} onClick={() => setOpen(true)}>
        <Icon name="mail" size={16} /> Got an email?
      </button>
      {open && <EmailDialog onClose={() => setOpen(false)} onChanged={onChanged} />}
    </>
  )
}

function EmailDialog({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const toast = useToast()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [read, setRead] = useState<EmailRead | null>(null)
  const [jobId, setJobId] = useState<number | null>(null)
  const [date, setDate] = useState('')
  const [time, setTime] = useState('')
  const [closing, setClosing] = useState(false)

  const readIt = async () => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.readEmail(text)
      setRead(r)
      setJobId(r.job_id)
      if (r.interview_at) {
        const parts = localParts(parseUtc(r.interview_at))
        setDate(parts.date)
        setTime(parts.time)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const job = read?.candidates.find((j) => j.id === jobId) ?? (read?.job && read.job.id === jobId ? read.job : null)
  const apply = async () => {
    if (!read || !jobId) return
    if (read.kind === 'rejection') return setClosing(true)
    setBusy(true)
    try {
      const at = read.kind === 'interview' && date ? fromLocal(date, time) : null
      await api.applyEmail({ job_id: jobId, kind: read.kind, summary: read.summary, interview_at: at, interview_kind: read.interview_kind, with_whom: read.with_whom, to_do: read.to_do })
      sfx.claim()
      toast('Updated', read.kind === 'interview' ? (at ? 'The interview is on your calendar, with reminders.' : 'Moved to Interviewing. Replying is on today’s list.') : 'It’s on the job’s timeline.')
      onChanged()
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (closing && read && job) {
    return (
      <CloseFlow
        job={job}
        initialReason="rejected"
        initialNote={read.summary}
        onDone={(closed) => {
          if (closed) onChanged()
          onClose()
        }}
      />
    )
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal tl-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Got an email?">
        <div className="row">
          <h3>Got an email from an employer?</h3>
          <span className="spacer" />
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" size={16} />
          </button>
        </div>
        {!read ? (
          busy ? (
            <WizardWorking task="check" note="Reading the email…" />
          ) : (
            <>
              <p className="muted small" style={{ margin: 0 }}>
                Paste it here. JobQuest works out which application it’s about and what changed, and asks before updating anything. {kept('The email stays on this computer.', 'The email stays private to your account.')}
              </p>
              <textarea rows={9} value={text} autoFocus placeholder="Paste the whole email, including who it’s from…" onChange={(e) => setText(e.target.value)} />
              {error && <div className="error-box small">{error}</div>}
              <div className="row">
                <button className="btn primary" disabled={text.trim().length < 20} onClick={readIt}>
                  Read it
                </button>
                <button className="btn ghost" onClick={onClose}>
                  Cancel
                </button>
              </div>
            </>
          )
        ) : (
          <>
            <div className={`email-verdict ${read.kind}`}>
              <span className="faint small">This looks like</span>
              <strong>{read.label}</strong>
              {read.summary && <p>{read.summary}</p>}
              {!read.ai && <span className="faint small">Read with simple rules (no AI set up), so double-check it.</span>}
            </div>
            <label className="field">
              Which application?
              <select value={jobId ?? ''} onChange={(e) => setJobId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">None of these</option>
                {read.candidates.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.title} at {j.company}
                  </option>
                ))}
              </select>
            </label>
            {read.kind === 'interview' && (
              <div className="tl-row">
                <label className="field">
                  Day <span className="hint">{read.interview_at ? '(from the email)' : '(if they set one)'}</span>
                  <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
                </label>
                <label className="field">
                  Time
                  <input type="time" value={time} onChange={(e) => setTime(e.target.value)} />
                </label>
              </div>
            )}
            {read.to_do && (
              <p className="small" style={{ margin: 0 }}>
                <b>Next for you:</b> {read.to_do}
              </p>
            )}
            {error && <div className="error-box small">{error}</div>}
            {!jobId && <p className="faint small">Pick the application, or add the job first with “Check a job”.</p>}
            <div className="row">
              <button className="btn primary" disabled={!jobId || busy} onClick={apply}>
                {read.kind === 'rejection' ? 'Close it as a no' : ACTION[read.kind]}
              </button>
              <button className="btn ghost" onClick={() => setRead(null)}>
                Back
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
