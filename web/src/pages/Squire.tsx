import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type SquireApp, type SquireCandidate, type SquireOverview, type SquireStatus } from '../api'
import { useServerEvents } from '../events'
import { useToast } from '../components/Toasts'
import { sfx } from '../game/sfx'
import './Squire.css'
import { Icon, type IconName } from '../components/Icon'

type Tab = 'quests' | 'details' | 'answers' | 'ways'

const STATUS: Record<SquireStatus, { label: string; icon: IconName; tone: string }> = {
  queued: { label: 'Waiting its turn', icon: 'hourglass', tone: 'muted' },
  working: { label: 'Working', icon: 'gear', tone: 'blue' },
  waiting_you: { label: 'Ready for your check', icon: 'eye', tone: 'gold' },
  needs_you: { label: 'Needs you', icon: 'alert', tone: 'warn' },
  submitted: { label: 'Sent', icon: 'send', tone: 'ok' },
  failed: { label: "Couldn't apply", icon: 'ban', tone: 'bad' },
  cancelled: { label: 'Stopped', icon: 'pause', tone: 'muted' },
}
const SUPPORT: Record<string, { label: string; icon: IconName }> = {
  full: { label: 'Fills & can submit', icon: 'check' },
  assist: { label: 'Fills, you finish', icon: 'compass' },
  none: { label: 'Apply on the site', icon: 'ban' },
}
const PROMISES: [IconName, string][] = [
  ['doc', 'It never invents facts. Eligibility, salary and personal questions come only from your details; skills only from your resume.'],
  ['alert', 'Anything it can’t back up is left blank and highlighted in yellow for you. It never guesses.'],
  ['ban', 'It never solves CAPTCHAs or bot checks. Those are handed to you.'],
  ['lock', 'It works in its own browser window and never signs in to LinkedIn, Indeed or other job boards, which suspend accounts that use bots.'],
  ['camera', 'An application only counts as sent when the employer’s confirmation page appears; JobQuest keeps a screenshot as proof.'],
]
const SOURCE_LABEL: Record<string, string> = {
  facts: 'your details',
  saved: 'answer book',
  resume: 'from resume',
  drafted: 'AI-written',
  file: 'file',
  consent: 'agreement',
  unknown: 'needs you',
}
const GROUPS: { title: string; keys: string[]; hint?: string }[] = [
  { title: 'Contact', keys: ['first_name', 'last_name', 'email', 'phone', 'address', 'city', 'state', 'zip', 'country', 'linkedin', 'github', 'website'] },
  { title: 'Eligibility', keys: ['citizenship', 'work_authorized', 'needs_sponsorship', 'clearance'], hint: 'Forms ask these constantly. Auto-apply only ever answers them from here.' },
  { title: 'Work', keys: ['current_title', 'current_company', 'years_experience', 'salary_expectation', 'start_date', 'willing_to_relocate', 'how_heard'] },
  {
    title: 'Voluntary self-identification',
    keys: ['gender', 'race', 'hispanic', 'veteran', 'disability'],
    hint: 'Optional questions US employers must ask. Leave “decline” and auto-apply picks “I don’t wish to answer” every time.',
  },
]
const YES_NO = new Set(['work_authorized', 'needs_sponsorship', 'willing_to_relocate'])

export function Squire({ onOpenJob }: { onOpenJob: (id: number) => void }) {
  const [data, setData] = useState<SquireOverview | null>(null)
  const [tab, setTab] = useState<Tab | null>(null)
  const toast = useToast()
  const timer = useRef<number | undefined>(undefined)

  const load = () =>
    api
      .squire()
      .then(setData)
      .catch((e: Error) => toast('Squire', e.message))
  useEffect(() => {
    load()
  }, [])
  useServerEvents((e) => {
    if (e.type === 'squire' || e.type === 'settings') {
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(load, 300)
    }
  })
  if (!data) return <div className="spinner" />
  const current = tab ?? (data.missing.length || !data.resume_file ? 'details' : 'quests')

  const active = data.applications.filter((a) => ['queued', 'working', 'waiting_you', 'needs_you'].includes(a.status))
  const history = data.applications.filter((a) => !active.includes(a))
  const sent = data.applications.filter((a) => a.status === 'submitted').length
  const learned = data.answers.length
  const ready = !data.missing.length && !!data.resume_file

  return (
    <div className="squire col" style={{ gap: 16 }}>
      <SquireHero data={data} active={active} ready={ready} />
      <div className="sq-stats">
        <Stat icon="send" value={sent} label="sent" />
        <Stat icon="bolt" value={`${data.submitted_today}/${data.settings.squire_daily_cap}`} label="auto today" />
        <Stat icon="book" value={learned} label="answers known" />
        <Stat icon={data.settings.squire_mode === 'auto' ? 'bolt' : 'eye'} value={data.settings.squire_mode === 'auto' ? 'Auto' : 'Review'} label="mode" />
      </div>
      <div className="seg sq-tabs" role="tablist">
        {(
          [
            ['quests', 'Applications', active.length || undefined],
            ['details', 'Your details', data.missing.length ? '!' : undefined],
            ['answers', 'Saved answers', learned || undefined],
            ['ways', 'How it works', undefined],
          ] as [Tab, string, number | string | undefined][]
        ).map(([key, label, badge]) => (
          <button key={key} role="tab" aria-selected={current === key} className={current === key ? 'on' : ''} onClick={() => setTab(key)}>
            {label}
            {badge !== undefined && <span className={`sq-badge ${badge === '!' ? 'warn' : ''}`}>{badge}</span>}
          </button>
        ))}
      </div>
      {current === 'quests' && <Quests data={data} active={active} history={history} ready={ready} onOpenJob={onOpenJob} reload={load} />}
      {current === 'details' && <Details data={data} reload={load} />}
      {current === 'answers' && <Answers data={data} setData={setData} />}
      {current === 'ways' && <Ways data={data} reload={load} />}
    </div>
  )
}

function Stat({ icon, value, label }: { icon: IconName; value: number | string; label: string }) {
  return (
    <div className="sq-stat">
      <span aria-hidden>
        <Icon name={icon} size={18} />
      </span>
      <b>{value}</b>
      <span className="faint small">{label}</span>
    </div>
  )
}

function SquireHero({ data, active, ready }: { data: SquireOverview; active: SquireApp[]; ready: boolean }) {
  const needs = active.find((a) => a.status === 'needs_you')
  const waiting = active.find((a) => a.status === 'waiting_you')
  const working = active.find((a) => a.status === 'working')
  let line = `Ready when you are. ${data.candidates.length ? `${data.candidates.length} claimed quest${data.candidates.length === 1 ? ' is' : 's are'} waiting for an application.` : 'Claim some quests in the Hunt and I’ll fill in the applications.'}`
  let mood = 'idle'
  if (!data.resume_file) {
    line = 'First, hand me your resume file (PDF or Word). It’s what I attach to every application.'
    mood = 'ask'
  } else if (data.missing.length) {
    line = `Before I can apply anywhere I need a few details: ${data.missing.slice(0, 3).join(', ')}${data.missing.length > 3 ? '…' : ''}.`
    mood = 'ask'
  } else if (needs) {
    line = `I’m stuck on ${needs.job?.title ?? 'an application'}: ${needs.message}`
    mood = 'ask'
  } else if (waiting) {
    line = `${waiting.job?.title ?? 'An application'} is filled in. Look it over in my browser window and press Submit.`
    mood = 'proud'
  } else if (working) {
    line = `${working.message ?? 'Working on it…'} (${working.job?.title ?? ''})`
    mood = 'busy'
  }
  return (
    <section className={`sq-hero panel ${mood}`}>
      <div className="sq-knight" aria-hidden>
        <span className="sq-body">
          <Icon name="wand" size={40} />
        </span>
        {mood === 'busy' && <span className="sq-sparks">…</span>}
      </div>
      <div className="col" style={{ gap: 6, flex: 1, minWidth: 0 }}>
        <div className="sq-title">Auto-apply</div>
        <div className="sq-bubble">{line}</div>
        {!ready && <div className="faint small">Auto-apply fills in job applications in its own browser window, from your details and resume. You stay in charge of what gets sent.</div>}
      </div>
    </section>
  )
}

function Quests({ data, active, history, ready, onOpenJob, reload }: { data: SquireOverview; active: SquireApp[]; history: SquireApp[]; ready: boolean; onOpenJob: (id: number) => void; reload: () => void }) {
  const toast = useToast()
  const sendable = data.candidates.filter((c) => c.support !== 'none')
  const send = async (jobs: SquireCandidate[]) => {
    for (const c of jobs) await api.squireApply(c.id).catch((e: Error) => toast('Squire', e.message))
    sfx.claim(jobs.length)
    reload()
  }
  return (
    <div className="col" style={{ gap: 16 }}>
      {active.length > 0 && (
        <section className="col" style={{ gap: 10 }}>
          <h3 style={{ margin: 0 }}>On it now</h3>
          {active.map((a) => (
            <AppCard key={a.id} app={a} onOpenJob={onOpenJob} reload={reload} />
          ))}
        </section>
      )}
      <section className="panel col" style={{ gap: 10 }}>
        <div className="row">
          <h3 style={{ margin: 0 }}>Claimed quests</h3>
          <span className="spacer" />
          {sendable.length > 1 && ready && (
            <button className="btn sm primary" onClick={() => send(sendable)}>
              Fill in all {sendable.length}
            </button>
          )}
        </div>
        {!data.candidates.length && <p className="muted small" style={{ margin: 0 }}>Nothing waiting. Claim jobs in the Hunt (swipe right) and they’ll show up here.</p>}
        {data.candidates.map((c) => (
          <div key={c.id} className="sq-cand">
            <button className="linkish" onClick={() => onOpenJob(c.id)}>
              <b>{c.title}</b> <span className="muted">· {c.company}</span>
            </button>
            {c.match_score != null && <span className="chip small">{c.match_score}% fit</span>}
            <span className={`chip small sq-support ${c.support}`} title={c.note || undefined}>
              <Icon name={SUPPORT[c.support].icon} size={13} /> {SUPPORT[c.support].label}
            </span>
            <span className="spacer" />
            {c.support !== 'none' ? (
              <button className="btn sm" disabled={!ready} onClick={() => send([c])} title={ready ? undefined : 'Finish your details first'}>
                Send
              </button>
            ) : (
              <span className="faint small">{c.note.split('.')[0]}.</span>
            )}
          </div>
        ))}
      </section>
      {history.length > 0 && (
        <section className="col" style={{ gap: 10 }}>
          <h3 style={{ margin: 0 }}>The chronicle</h3>
          {history.slice(0, 25).map((a) => (
            <AppCard key={a.id} app={a} onOpenJob={onOpenJob} reload={reload} compact />
          ))}
        </section>
      )}
    </div>
  )
}

function AppCard({ app, onOpenJob, reload, compact }: { app: SquireApp; onOpenJob: (id: number) => void; reload: () => void; compact?: boolean }) {
  const [open, setOpen] = useState(false)
  const toast = useToast()
  const st = STATUS[app.status]
  const counts = useMemo(() => {
    const c = { filled: 0, drafted: 0, you: 0 }
    for (const f of app.fields) {
      if (f.source === 'unknown') {
        if (f.required) c.you++
      } else if (f.source === 'drafted' || f.source === 'consent') c.drafted++
      else if (f.value) c.filled++
    }
    return c
  }, [app.fields])
  const act = (p: Promise<unknown>) => p.then(reload).catch((e: Error) => toast('Squire', e.message))
  return (
    <div className={`sq-app panel tight ${st.tone} ${compact ? 'compact' : ''}`}>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <span className={`sq-status ${st.tone}`}>
          <Icon name={st.icon} size={13} /> {st.label}
        </span>
        <button className="linkish" onClick={() => onOpenJob(app.job_id)}>
          <b>{app.job?.title}</b> <span className="muted">· {app.job?.company}</span>
        </button>
        {app.mode === 'auto' && (
          <span className="chip small">
            <Icon name="bolt" size={12} /> auto
          </span>
        )}
        <span className="spacer" />
        {app.status === 'waiting_you' && (
          <button className="btn sm primary" onClick={() => act(api.squireSubmitted(app.id).then(() => sfx.apply()))}>
            <Icon name="check" size={16} /> It went through
          </button>
        )}
        {['queued', 'working', 'waiting_you', 'needs_you'].includes(app.status) && (
          <button className="btn sm ghost" onClick={() => act(api.squireCancel(app.id))}>
            Stop
          </button>
        )}
        {app.has_screenshot && (
          <a className="btn sm ghost" href={api.squireScreenshotUrl(app.id)} target="_blank" rel="noreferrer">
            <Icon name="camera" size={16} /> Proof
          </a>
        )}
      </div>
      {app.message && <div className={`sq-msg ${compact ? 'faint small' : ''}`}>{app.message}</div>}
      {app.fields.length > 0 && (
        <div className="row small" style={{ gap: 10, flexWrap: 'wrap' }}>
          <span className="sq-count ok">
            <Icon name="check" size={13} /> {counts.filled} filled
          </span>
          {counts.drafted > 0 && (
            <span className="sq-count blue">
              <Icon name="pen" size={13} /> {counts.drafted} to read
            </span>
          )}
          {counts.you > 0 && (
            <span className="sq-count warn">
              <Icon name="alert" size={13} /> {counts.you} for you
            </span>
          )}
          {app.learned > 0 && (
            <span className="sq-count gold">
              <Icon name="book" size={13} /> learned {app.learned}
            </span>
          )}
          <button className="linkish small" onClick={() => setOpen(!open)}>
            {open ? 'Hide answers' : 'See every answer'}
          </button>
        </div>
      )}
      {open && (
        <ul className="sq-fields">
          {app.fields.map((f, i) => (
            <li key={i} className={f.source}>
              <span className="sq-q">
                {f.label}
                {f.required && !/[*✱]\s*$/.test(f.label) && <span className="faint"> *</span>}
              </span>
              <span className="sq-a">{f.value || '—'}</span>
              <span className={`sq-src ${f.source}`}>{SOURCE_LABEL[f.source] ?? f.source}</span>
              {f.note && <span className="faint small sq-note">{f.note}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Details({ data, reload }: { data: SquireOverview; reload: () => void }) {
  const [facts, setFacts] = useState(data.facts)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const fileRef = useRef<HTMLInputElement>(null)
  const save = async () => {
    setBusy(true)
    try {
      await api.squireFacts(facts)
      setDirty(false)
      toast('Saved', 'Auto-apply will use these on every application.')
      reload()
    } catch (e) {
      toast('Save failed', (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const upload = async (file: File | undefined) => {
    if (!file) return
    try {
      await api.squireResumeFile(file)
      toast('Resume file saved', file.name)
      reload()
    } catch (e) {
      toast('Upload failed', (e as Error).message)
    }
  }
  const set = (k: string, v: string) => {
    setFacts({ ...facts, [k]: v })
    setDirty(true)
  }
  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel col" style={{ gap: 8 }}>
        <h3 style={{ margin: 0 }}>Resume file</h3>
        <div className="row" style={{ flexWrap: 'wrap' }}>
          {data.resume_file ? (
            <span className="chip">
              <Icon name="doc" size={14} /> {data.resume_file}
            </span>
          ) : <span className="warn-text">No file yet: auto-apply needs one to attach.</span>}
          <button className="btn sm" onClick={() => fileRef.current?.click()}>
            {data.resume_file ? 'Replace' : 'Choose PDF or Word file'}
          </button>
          <input ref={fileRef} type="file" accept=".pdf,.doc,.docx" hidden onChange={(e) => upload(e.target.files?.[0])} />
        </div>
        <div className="faint small">With “tailored resumes” on (How it works), each application gets a version forged for that job instead.</div>
      </section>
      {data.missing.length > 0 && <div className="info-box small">Still needed before auto-apply can start: {data.missing.join(', ')}.</div>}
      {GROUPS.map((g) => (
        <section key={g.title} className="panel col" style={{ gap: 10 }}>
          <h3 style={{ margin: 0 }}>{g.title}</h3>
          {g.hint && <p className="muted small" style={{ margin: 0 }}>{g.hint}</p>}
          <div className="sq-grid">
            {g.keys.map((k) => (
              <label key={k} className="field">
                {data.fact_labels[k]}
                {YES_NO.has(k) ? (
                  <select value={facts[k] || ''} onChange={(e) => set(k, e.target.value)}>
                    <option value="">Not set</option>
                    <option>Yes</option>
                    <option>No</option>
                  </select>
                ) : g.title.startsWith('Voluntary') ? (
                  <input type="text" value={facts[k] || ''} onChange={(e) => set(k, e.target.value)} placeholder="decline" />
                ) : (
                  <input type="text" value={facts[k] || ''} onChange={(e) => set(k, e.target.value)} />
                )}
              </label>
            ))}
          </div>
        </section>
      ))}
      <div className="sq-savebar">
        <button className="btn primary" disabled={!dirty || busy} onClick={save}>
          {busy ? 'Saving…' : dirty ? 'Save details' : 'Saved'}
        </button>
        <span className="faint small">Stored only on this PC. Filled into application forms you send.</span>
      </div>
    </div>
  )
}

function Answers({ data, setData }: { data: SquireOverview; setData: (d: SquireOverview) => void }) {
  const [q, setQ] = useState('')
  const [a, setA] = useState('')
  const toast = useToast()
  const update = (p: Promise<{ answers: SquireOverview['answers'] }>) =>
    p.then((r) => setData({ ...data, answers: r.answers })).catch((e: Error) => toast('Answer book', e.message))
  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="muted small" style={{ margin: 0 }}>
        When a form asks something auto-apply doesn’t know, it leaves it for you. Whatever you type before pressing Submit lands here, and next time the
        Squire answers it for you. Edit or remove anything.
      </p>
      <section className="panel tight col" style={{ gap: 8 }}>
        <div className="sq-grid">
          <label className="field">
            Question
            <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Are you able to work rotating shifts?" />
          </label>
          <label className="field">
            Your answer
            <input type="text" value={a} onChange={(e) => setA(e.target.value)} placeholder="Yes" />
          </label>
        </div>
        <div>
          <button className="btn sm" disabled={!q.trim() || !a.trim()} onClick={() => update(api.squireAddAnswer(q, a)).then(() => (setQ(''), setA('')))}>
            Add to the book
          </button>
        </div>
      </section>
      {!data.answers.length && <div className="faint small">The book is empty so far.</div>}
      {data.answers.map((row) => (
        <AnswerRow key={row.id} row={row} onSave={(question, answer) => update(api.squireEditAnswer(row.id, question, answer))} onDelete={() => update(api.squireDeleteAnswer(row.id))} />
      ))}
    </div>
  )
}

function AnswerRow({ row, onSave, onDelete }: { row: SquireOverview['answers'][number]; onSave: (q: string, a: string) => void; onDelete: () => void }) {
  const [answer, setAnswer] = useState(row.answer)
  return (
    <div className="sq-answer panel tight">
      <div className="sq-q">{row.question}</div>
      <div className="row" style={{ gap: 8 }}>
        <input type="text" value={answer} onChange={(e) => setAnswer(e.target.value)} style={{ flex: 1 }} />
        {answer !== row.answer && (
          <button className="btn sm" onClick={() => onSave(row.question, answer)}>
            Save
          </button>
        )}
        <button className="btn sm ghost" onClick={onDelete} aria-label="Remove">
          <Icon name="trash" size={16} />
        </button>
      </div>
      {row.uses > 0 && <div className="faint small">Used {row.uses} time{row.uses === 1 ? '' : 's'}</div>}
    </div>
  )
}

function Ways({ data, reload }: { data: SquireOverview; reload: () => void }) {
  const s = data.settings
  const toast = useToast()
  const save = (changes: Partial<SquireOverview['settings']>) =>
    api
      .saveSettings(changes)
      .then(reload)
      .catch((e: Error) => toast('Save failed', e.message))
  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel col" style={{ gap: 10 }}>
        <h3 style={{ margin: 0 }}>How should it apply?</h3>
        <div className="sq-modes">
          <button className={`sq-mode ${s.squire_mode === 'review' ? 'on' : ''}`} onClick={() => save({ squire_mode: 'review' })}>
            <span className="sq-mode-icon">
              <Icon name="eye" size={22} />
            </span>
            <b>Review first</b>
            <span className="small muted">Auto-apply fills in the form; you look it over and press Submit yourself. Recommended.</span>
          </button>
          <button className={`sq-mode ${s.squire_mode === 'auto' ? 'on' : ''}`} onClick={() => save({ squire_mode: 'auto' })}>
            <span className="sq-mode-icon">
              <Icon name="bolt" size={22} />
            </span>
            <b>Auto-submit</b>
            <span className="small muted">Sends by itself, but only when every required answer came from you or your resume and no CAPTCHA shows up.</span>
          </button>
        </div>
        {s.squire_mode === 'auto' && (
          <label className="field" style={{ maxWidth: 320 }}>
            Most auto-sent applications per day
            <input type="number" min={1} max={40} value={s.squire_daily_cap} onChange={(e) => save({ squire_daily_cap: Math.max(1, Math.min(40, Number(e.target.value) || 1)) })} />
            <span className="hint">Fewer, better applications beat a flood: recruiters now see hundreds per job.</span>
          </label>
        )}
      </section>
      <section className="panel col" style={{ gap: 10 }}>
        <h3 style={{ margin: 0 }}>What it sends</h3>
        <label className="check">
          <input type="checkbox" checked={s.squire_tailor} onChange={(e) => save({ squire_tailor: e.target.checked })} /> Tailor my resume for each job (the Forge
          rewrites it from your real resume for that posting; adds a minute or two per application)
        </label>
        <label className="field" style={{ maxWidth: 420 }}>
          Cover letters
          <select value={s.squire_cover_letter} onChange={(e) => save({ squire_cover_letter: e.target.value as SquireOverview['settings']['squire_cover_letter'] })}>
            <option value="if_asked">Only when the form asks for one</option>
            <option value="always">Always write and attach one</option>
            <option value="never">Never</option>
          </select>
        </label>
      </section>
      <section className="panel col" style={{ gap: 10 }}>
        <h3 style={{ margin: 0 }}>Autopilot</h3>
        <label className="check">
          <input type="checkbox" checked={s.squire_autopilot} onChange={(e) => save({ squire_autopilot: e.target.checked })} /> Queue every new find at or above
          this fit for auto-apply (it still follows the mode above)
        </label>
        <label className="field" style={{ maxWidth: 420 }}>
          <div className="row">
            Minimum fit <span className="spacer" />
            <b className="gold">{s.squire_autopilot_min_fit}%</b>
          </div>
          <input type="range" min={50} max={100} step={5} value={s.squire_autopilot_min_fit} onChange={(e) => save({ squire_autopilot_min_fit: Number(e.target.value) })} />
        </label>
      </section>
      <section className="panel col sq-promises" style={{ gap: 6 }}>
        <h3 style={{ margin: 0 }}>Auto-apply’s promises</h3>
        {PROMISES.map(([icon, text]) => (
          <div key={icon} className="sq-promise">
            <Icon name={icon} size={16} />
            <span>{text}</span>
          </div>
        ))}
        <div className="faint small">Works best with Greenhouse, Lever, Ashby, Workable, Recruitee and SmartRecruiters forms. On Workday and similar sites (which need an account per employer) it fills each page while you click through.</div>
      </section>
    </div>
  )
}
