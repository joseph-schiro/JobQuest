import { useEffect, useState } from 'react'
import { api, type JournalEntry, type JournalToday } from '../api'
import { Icon } from '../components/Icon'
import { useToast } from '../components/Toasts'
import './Journal.css'
import { kept } from '../host'

type Choice = { kind: JournalEntry['kind']; prompt: string; step?: number; label: string }

/** A private place to write. Nothing here earns XP, and nothing is sent to any AI. */
export function Journal() {
  const toast = useToast()
  const [today, setToday] = useState<JournalToday | null>(null)
  const [entries, setEntries] = useState<JournalEntry[]>([])
  const [choice, setChoice] = useState<Choice | null>(null)
  const [text, setText] = useState('')
  const [editing, setEditing] = useState<JournalEntry | null>(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    api.journal().then((j) => {
      setToday(j.today)
      setEntries(j.entries)
    })
  }, [tick])

  const choices: Choice[] = today
    ? [
        ...(today.moment ? [{ kind: 'moment' as const, prompt: today.moment.prompt, label: MOMENT_LABEL[today.moment.kind] }] : []),
        ...(today.series ? [{ kind: 'series' as const, prompt: today.series.prompt, step: today.series.step, label: `Write it out, day ${today.series.step} of ${today.series.of}` }] : []),
        { kind: 'prompt' as const, prompt: today.daily, label: 'Today’s question' },
        { kind: 'free' as const, prompt: '', label: 'Just write' },
      ]
    : []
  const current = choice ?? choices[0] ?? null

  const save = async () => {
    if (!current || !text.trim()) return
    await api.writeJournal({ text, prompt: current.prompt, kind: current.kind, step: current.step })
    setText('')
    setChoice(null)
    toast('Saved', kept('It stays on this computer, just for you.', 'Only you can read it.'))
    setTick((t) => t + 1)
  }

  return (
    <div className="journal">
      <header className="page-head">
        <div>
          <h1>Journal</h1>
          <p>A private place to put things down. Nothing here is scored, and {kept('nothing leaves this computer.', 'only you can read it.')}</p>
        </div>
      </header>

      {current && (
        <section className="panel jr-write">
          <div className="jr-choices" role="tablist" aria-label="What to write about">
            {choices.map((c) => (
              <button key={c.label} role="tab" aria-selected={current.label === c.label} className={`chip toggle ${current.label === c.label ? 'on' : ''}`} onClick={() => setChoice(c)}>
                {c.label}
              </button>
            ))}
          </div>
          {current.prompt && <p className="jr-prompt">{current.prompt}</p>}
          {current.kind === 'series' && (
            <p className="faint small jr-why">
              Five short sessions, one a day, about 15 minutes each. In one study, laid-off workers who wrote like this found new jobs sooner. It can stir things up at first; that’s normal, and you can stop any time.
            </p>
          )}
          <textarea rows={9} value={text} placeholder="Write whatever comes. Spelling doesn’t matter." onChange={(e) => setText(e.target.value)} />
          <div className="row">
            <button className="btn primary" disabled={!text.trim()} onClick={save}>
              Save
            </button>
            <span className="faint small">{text.trim() ? `${text.trim().split(/\s+/).length} words` : ''}</span>
          </div>
        </section>
      )}

      {today && today.series_done > 0 && (
        <p className="faint small">
          Write-it-out series: {today.series_done} of 5 done{today.series_done >= 5 ? '. You finished it.' : today.series ? '' : '. The next one opens tomorrow.'}
        </p>
      )}

      <SetbackPlan />

      {entries.length > 0 && (
        <section className="jr-entries">
          <h3>What you’ve written</h3>
          {entries.map((e) => (
            <details key={e.id} className="jr-entry">
              <summary>
                <span className="jr-date">{new Date(e.day + 'T12:00').toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}</span>
                <span className="jr-first">{e.prompt ? e.prompt : e.text.slice(0, 90)}</span>
                <Icon name="chevron" size={15} />
              </summary>
              {editing?.id === e.id ? (
                <div className="col" style={{ gap: 8 }}>
                  <textarea rows={8} value={editing.text} onChange={(ev) => setEditing({ ...editing, text: ev.target.value })} />
                  <div className="row">
                    <button className="btn sm primary" disabled={!editing.text.trim()} onClick={() => api.editJournal(e.id, editing.text).then(() => (setEditing(null), setTick((t) => t + 1)))}>
                      Save
                    </button>
                    <button className="btn sm ghost" onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="jr-text">{e.text}</p>
                  <div className="row">
                    <button className="btn sm ghost" onClick={() => setEditing(e)}>
                      Edit
                    </button>
                    <button className="btn sm ghost danger" onClick={() => window.confirm('Delete this entry for good?') && api.deleteJournal(e.id).then(() => setTick((t) => t + 1))}>
                      Delete
                    </button>
                  </div>
                </>
              )}
            </details>
          ))}
        </section>
      )}
    </div>
  )
}

/** "When I get a no, I will...": written once, shown back when a rejection arrives (services/tracker.py). */
function SetbackPlan() {
  const [plan, setPlan] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [editing, setEditing] = useState(false)
  useEffect(() => {
    api.settings().then((r) => setPlan(r.settings.setback_plan ?? ''))
  }, [])
  if (plan == null) return null
  const save = async () => {
    const r = await api.setSetbackPlan(draft)
    setPlan(r.plan)
    setEditing(false)
  }
  return (
    <section className="panel jr-plan">
      <h3>Your plan for a hard day</h3>
      {plan && !editing ? (
        <div className="row">
          <p style={{ margin: 0, flex: 1 }}>
            When I get a no, I will <b>{plan.replace(/^(when i get a no,? )?i will /i, '')}</b>
          </p>
          <button className="btn sm ghost" onClick={() => (setDraft(plan), setEditing(true))}>
            Change
          </button>
        </div>
      ) : (
        <>
          <p className="faint small" style={{ margin: 0 }}>
            Deciding ahead of time makes the bad days shorter. JobQuest shows this to you when a rejection comes in.
          </p>
          <div className="row">
            <input type="text" value={draft} maxLength={300} placeholder="When I get a no, I will… (e.g. take a walk, then text my sister)" onChange={(e) => setDraft(e.target.value)} />
            <button className="btn sm" disabled={!draft.trim()} onClick={save}>
              Save
            </button>
          </div>
        </>
      )}
    </section>
  )
}

const MOMENT_LABEL: Record<string, string> = {
  interview: 'Before your interview',
  rejection: 'After today’s news',
  win: 'Something went well',
}
