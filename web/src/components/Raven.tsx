import { useState } from 'react'
import { api, type JobDetail } from '../api'
import { sfx } from '../game/sfx'
import { useToast } from './Toasts'
import { WizardWorking } from './Wizard'
import { Icon } from './Icon'

/** "Send a raven": draft a friendly follow-up email for an application that's gone quiet. */
export function Raven({ job, quietDays, onSent, compact, kind = 'followup', label }: { job: JobDetail; quietDays: number | null; onSent: () => void; compact?: boolean; kind?: 'followup' | 'thanks'; label?: string }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [error, setError] = useState<string | null>(null)
  const toast = useToast()

  const draft = async () => {
    setOpen(true)
    setBusy(true)
    setError(null)
    try {
      const d = await api.followup(job.id, kind)
      setSubject(d.subject)
      setBody(d.body)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const sent = async () => {
    await api.followupSent(job.id, kind)
    sfx.claim()
    toast(kind === 'thanks' ? 'Thank-you sent' : 'Follow-up sent', kind === 'thanks' ? 'A small thing that interviewers remember. It went into your notes.' : 'Nice. The follow-up timer restarts, and it went into your notes.')
    setOpen(false)
    onSent()
  }

  return (
    <>
      {compact ? (
        <button className="btn sm ghost" onClick={draft}>
          {label ?? 'Draft a follow-up email'}
        </button>
      ) : (
        <div className="raven-nudge">
          <span className="raven-bird" aria-hidden>
            <Icon name="mail" size={22} />
          </span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <strong>It's been {quietDays} days without news.</strong>
            <div className="faint small">A short, friendly follow-up is normal and often gets things moving.</div>
          </div>
          <button className="btn sm primary" onClick={draft}>
            Send a raven
          </button>
        </div>
      )}
      {open && (
        <div className="modal-overlay" onClick={() => setOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Follow-up email">
            <div className="row">
              <h3 style={{ margin: 0 }}>{kind === 'thanks' ? `Thank-you note for ${job.company}` : `Follow-up for ${job.company}`}</h3>
              <span className="spacer" />
              <button className="btn sm ghost" onClick={() => setOpen(false)} aria-label="Close">✕</button>
            </div>
            {busy ? (
              <WizardWorking task="raven" />
            ) : error ? (
              <div className="error-box small">{error}</div>
            ) : (
              <>
                <label className="field">
                  Subject
                  <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} />
                </label>
                <label className="field">
                  Email
                  <textarea rows={9} value={body} onChange={(e) => setBody(e.target.value)} />
                </label>
                <div className="row">
                  <button className="btn sm" onClick={() => navigator.clipboard.writeText(`${subject}\n\n${body}`).then(() => toast('Copied', 'Paste it into your email.'))}>
                    <Icon name="copy" size={16} /> Copy
                  </button>
                  <a className="btn sm" href={`mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`}>
                    <Icon name="mail" size={16} /> Open in email app
                  </a>
                  <span className="spacer" />
                  <button className="btn sm primary" onClick={sent}>
                    ✓ I sent it
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
