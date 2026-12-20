import { useEffect, useState } from 'react'
import { api, type Person, type PersonAsk } from '../api'
import { useServerEvents } from '../events'
import { sfx } from '../game/sfx'
import { Icon } from './Icon'
import { useToast } from './Toasts'
import { WizardWorking } from './Wizard'
import './People.css'

const HOW: { key: Person['how']; label: string }[] = [
  { key: 'friend', label: 'Friend or family' },
  { key: 'coworker', label: 'Worked together' },
  { key: 'school', label: 'From school' },
  { key: 'recruiter', label: 'Recruiter' },
  { key: 'met', label: 'Met them somewhere' },
  { key: 'other', label: 'Other' },
]
const ASKS: { key: PersonAsk; label: string; needsJob?: boolean }[] = [
  { key: 'referral', label: 'Ask for a referral', needsJob: true },
  { key: 'intro', label: 'Ask what it’s like there' },
  { key: 'checkin', label: 'Just say hello' },
  { key: 'thanks', label: 'Say thank you' },
]

/** People you know: everyone, or just the ones at one company (on a job). */
export function PeopleSection({ company, job }: { company?: string; job?: { id: number; title: string; company: string } }) {
  const [list, setList] = useState<Person[] | null>(null)
  const [editing, setEditing] = useState<Person | 'new' | null>(null)
  const [writing, setWriting] = useState<Person | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    ;(company ? api.peopleAt(company) : api.people()).then(setList).catch(() => setList([]))
  }, [company, tick])
  useServerEvents((e) => {
    if (e.type === 'people') setTick((t) => t + 1)
  })
  if (!list) return null
  return (
    <section className="people">
      <div className="tl-head">
        <h3>{company ? `People you know at ${company}` : 'People you know'}</h3>
        <span className="spacer" />
        <button className="btn sm" onClick={() => setEditing('new')}>
          <Icon name="plus" size={14} /> Add someone
        </button>
      </div>
      {list.length === 0 && !editing && (
        <p className="faint small" style={{ margin: 0 }}>
          {company
            ? `Know anyone at ${company}? A friend, a former coworker, a recruiter? A referral is often the fastest way in.`
            : 'Friends, former coworkers, classmates, recruiters. JobQuest shows who you know on each job, and helps you write to them.'}
        </p>
      )}
      {editing && (
        <PersonForm
          person={editing === 'new' ? null : editing}
          company={company}
          onDone={() => {
            setEditing(null)
            setTick((t) => t + 1)
          }}
        />
      )}
      {list.length > 0 && (
        <ul className="ppl-list">
          {list.map((p) => (
            <li key={p.id}>
              <span className="ppl-avatar" aria-hidden="true">
                {p.name.slice(0, 1).toUpperCase()}
              </span>
              <div className="ppl-text">
                <strong>{p.name}</strong>
                <span className="faint small">
                  {[p.role, !company && p.company, p.how_label].filter(Boolean).join(' · ')}
                  {p.last_contact && ` · last in touch ${new Date(p.last_contact + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`}
                </span>
              </div>
              <div className="ppl-actions">
                <button className="btn sm" onClick={() => setWriting(p)}>
                  <Icon name="mail" size={14} /> Write
                </button>
                <button className="btn sm ghost" onClick={() => setEditing(p)}>
                  Edit
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {writing && <PersonMessage person={writing} job={job} onDone={() => (setWriting(null), setTick((t) => t + 1))} />}
    </section>
  )
}

function PersonForm({ person, company, onDone }: { person: Person | null; company?: string; onDone: () => void }) {
  const [f, setF] = useState({
    name: person?.name ?? '',
    company: person?.company ?? company ?? '',
    role: person?.role ?? '',
    how: person?.how ?? ('coworker' as Person['how']),
    email: person?.email ?? '',
    link: person?.link ?? '',
    notes: person?.notes ?? '',
  })
  const set = (k: keyof typeof f, v: string) => setF((cur) => ({ ...cur, [k]: v }))
  const save = async () => {
    if (person) await api.updatePerson(person.id, { ...f, next_contact: person.next_contact })
    else await api.addPerson(f)
    onDone()
  }
  return (
    <div className="tl-form">
      <div className="tl-row">
        <label className="field">
          Name
          <input type="text" value={f.name} autoFocus onChange={(e) => set('name', e.target.value)} />
        </label>
        <label className="field">
          Company <span className="hint">(where they work now)</span>
          <input type="text" value={f.company} onChange={(e) => set('company', e.target.value)} />
        </label>
      </div>
      <div className="tl-chips" role="group" aria-label="How you know them">
        {HOW.map((h) => (
          <button key={h.key} className={`chip toggle ${f.how === h.key ? 'on' : ''}`} onClick={() => set('how', h.key)}>
            {h.label}
          </button>
        ))}
      </div>
      <div className="tl-row">
        <label className="field">
          Their role <span className="hint">(optional)</span>
          <input type="text" value={f.role} onChange={(e) => set('role', e.target.value)} />
        </label>
        <label className="field">
          Email or LinkedIn <span className="hint">(optional)</span>
          <input type="text" value={f.email || f.link} onChange={(e) => (e.target.value.includes('@') ? set('email', e.target.value) : set('link', e.target.value))} />
        </label>
      </div>
      <label className="field">
        Notes <span className="hint">(how you know them, what you talked about: it helps the message sound like you)</span>
        <textarea rows={2} value={f.notes} onChange={(e) => set('notes', e.target.value)} />
      </label>
      <div className="row">
        <button className="btn primary sm" disabled={!f.name.trim()} onClick={save}>
          <Icon name="check" size={14} /> Save
        </button>
        <button className="btn sm ghost" onClick={onDone}>
          Cancel
        </button>
        <span className="spacer" />
        {person && (
          <button className="btn sm ghost danger" onClick={() => api.deletePerson(person.id).then(onDone)}>
            Remove
          </button>
        )}
      </div>
    </div>
  )
}

/** Draft a short message to someone you know, then note that you sent it (and when to check back). */
export function PersonMessage({ person, job, onDone }: { person: Person; job?: { id: number; title: string; company: string }; onDone: () => void }) {
  const toast = useToast()
  const asks = ASKS.filter((a) => !a.needsJob || job)
  const [ask, setAsk] = useState<PersonAsk>(job ? 'referral' : 'checkin')
  const [busy, setBusy] = useState(true)
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)

  useEffect(() => {
    let live = true
    setBusy(true)
    setError(null)
    api
      .draftToPerson(person.id, ask, job?.id)
      .then((d) => {
        if (!live) return
        setSubject(d.subject)
        setBody(d.body)
      })
      .catch((e: Error) => live && setError(e.message))
      .finally(() => live && setBusy(false))
    return () => {
      live = false
    }
  }, [person.id, ask, job?.id])

  const done = async (days: number | null) => {
    await api.personContacted(person.id, days)
    sfx.claim()
    toast('Nice. That’s a brave one.', days ? `JobQuest will remind you to check back in ${days} days.` : 'Noted that you were in touch.')
    onDone()
  }
  const to = person.email ? `mailto:${encodeURIComponent(person.email)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}` : null

  return (
    <div className="modal-overlay" onClick={onDone}>
      <div className="modal tl-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={`Write to ${person.name}`}>
        <div className="row">
          <h3>Write to {person.name}</h3>
          <span className="spacer" />
          <button className="icon-btn" onClick={onDone} aria-label="Close">
            <Icon name="close" size={16} />
          </button>
        </div>
        {!sent ? (
          <>
            <div className="tl-chips" role="group" aria-label="What kind of message">
              {asks.map((a) => (
                <button key={a.key} className={`chip toggle ${ask === a.key ? 'on' : ''}`} onClick={() => setAsk(a.key)} disabled={busy}>
                  {a.label}
                </button>
              ))}
            </div>
            {busy ? (
              <WizardWorking task="raven" />
            ) : error ? (
              <div className="error-box small">{error}</div>
            ) : (
              <>
                {subject && (
                  <label className="field">
                    Subject
                    <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} />
                  </label>
                )}
                <label className="field">
                  Message <span className="hint">(make it yours: change anything)</span>
                  <textarea rows={8} value={body} onChange={(e) => setBody(e.target.value)} />
                </label>
                <div className="row">
                  <button className="btn sm" onClick={() => navigator.clipboard.writeText(subject ? `${subject}\n\n${body}` : body).then(() => toast('Copied', 'Paste it into your email or LinkedIn.'))}>
                    Copy
                  </button>
                  {to && (
                    <a className="btn sm" href={to}>
                      Open in email
                    </a>
                  )}
                  {person.link && (
                    <a className="btn sm ghost" href={person.link.startsWith('http') ? person.link : `https://${person.link}`} target="_blank" rel="noreferrer">
                      Their profile
                    </a>
                  )}
                  <span className="spacer" />
                  <button className="btn sm primary" onClick={() => setSent(true)}>
                    <Icon name="check" size={14} /> I sent it
                  </button>
                </div>
              </>
            )}
          </>
        ) : (
          <>
            <p style={{ margin: 0 }}>Reaching out takes courage. Want a reminder to check back if you don’t hear anything?</p>
            <div className="row">
              <button className="btn primary sm" onClick={() => done(7)}>
                In a week
              </button>
              <button className="btn sm" onClick={() => done(14)}>
                In two weeks
              </button>
              <button className="btn sm ghost" onClick={() => done(null)}>
                No reminder
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
