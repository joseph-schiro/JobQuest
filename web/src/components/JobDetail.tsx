import { useEffect, useRef, useState } from 'react'
import { api, fitWord, timeAgo, type JobBrief as Brief, type JobDetail as Detail, type SquireApp, type SquireTarget, type UserStatus } from '../api'
import { useServerEvents } from '../events'
import { openScout, SCOUT_NAME } from '../game/scout'
import { sfx } from '../game/sfx'
import { BossBattle } from './BossBattle'
import { CoverLetterPanel } from './CoverLetterPanel'
import { Forge } from './Forge'
import { Icon } from './Icon'
import { Raven } from './Raven'
import { ScoutSprite } from './Scout'
import { OfferPanel } from './OfferPanel'
import { PeopleSection, PersonMessage } from './People'
import { CloseFlow, JobTimeline } from './Timeline'
import { parseUtc, whenWord } from './when'
import { useToast } from './Toasts'
import { boardLabel, legitClass, sourceLabel } from './JobCard'
import { JobBrief, PostingText } from './JobBrief'
import './Jobs.css'
import './JobDetail.css'
import { kept } from '../host'

type Tab = 'overview' | 'resume' | 'letter' | 'interview' | 'posting' | 'notes'

const CHAIN: { status: Exclude<UserStatus, null | 'hidden' | 'closed'>; label: string }[] = [
  { status: 'saved', label: 'Saved' },
  { status: 'applied', label: 'Applied' },
  { status: 'interviewing', label: 'Interviewing' },
  { status: 'offer', label: 'Offer' },
]

function trustWord(score: number | null) {
  if (score == null) return 'Not checked yet'
  return score >= 80 ? 'Looks trustworthy' : score >= 50 ? 'Mostly trustworthy' : 'Check this one carefully'
}

export function JobDetail({
  jobId,
  aiReady,
  skills,
  onClose,
  onChanged,
}: {
  jobId: number
  aiReady: boolean
  skills: string[]
  onClose: () => void
  onChanged: () => void
}) {
  const [job, setJob] = useState<Detail | null>(null)
  const [notes, setNotes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const [reading, setReading] = useState(false)
  const [briefError, setBriefError] = useState<string | null>(null)
  const [askApplied, setAskApplied] = useState(false)
  const [closing, setClosing] = useState(false)
  const [askWhen, setAskWhen] = useState(false)
  const [addDate, setAddDate] = useState<'interview' | null>(null)
  const [writeTo, setWriteTo] = useState<Detail['people'][number] | null>(null)
  const asked = useRef(false)

  // Fetch only when the job changes. (Depending on onClose, a new function every parent render,
  // used to refetch on every app update and wipe whatever was being typed in the journal.)
  useEffect(() => {
    api.job(jobId).then((j) => {
      setJob(j)
      setNotes(j.notes ?? '')
    }).catch((e) => setError(e.message))
  }, [jobId])

  // Jobs still in the pipeline (e.g. just added by hand): poll until the checks finish.
  const checking = job != null && job.stage.startsWith('queued')
  useEffect(() => {
    if (!checking) return
    const t = setInterval(() => {
      api.job(jobId).then((j) => setJob((cur) => (cur ? { ...j, brief: cur.brief.source === 'ai' && j.brief.source !== 'ai' ? cur.brief : j.brief } : j)))
    }, 4000)
    return () => clearInterval(t)
  }, [checking, jobId])

  // Upgrade the quick rules-based brief to an AI one while the user reads (once per opening).
  useEffect(() => {
    if (!job || asked.current || !aiReady || job.brief.source === 'ai') return
    asked.current = true
    setReading(true)
    api
      .makeBrief(job.id)
      .then(({ brief }) => setJob((j) => (j ? { ...j, brief: brief as Brief } : j)))
      .then(() => api.job(jobId).then((j) => setJob((cur) => (cur ? { ...cur, brief_checks: j.brief_checks } : j))))
      .catch((e: Error) => setBriefError(e.message))
      .finally(() => setReading(false))
  }, [job, aiReady, jobId])

  const onCloseRef = useRef(onClose)
  useEffect(() => {
    onCloseRef.current = onClose
  }, [onClose])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Escape while typing (e.g. editing a cover letter) shouldn't throw the drawer away.
      const typing = e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement
      if (e.key === 'Escape' && !typing) onCloseRef.current()
    }
    window.addEventListener('keydown', onKey)
    const scrollY = window.scrollY
    document.body.classList.add('no-scroll')
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.classList.remove('no-scroll')
      window.scrollTo(0, scrollY)
    }
  }, [])

  const onLettersChanged = () => {
    api.job(jobId).then((j) => setJob((current) => (current ? { ...current, letter_count: j.letter_count } : j)))
    onChanged()
  }

  const setStatus = async (status: UserStatus) => {
    const res = await api.setStatus(jobId, status)
    setJob((j) => (j ? { ...j, user_status: status } : j))
    if (status && status !== 'hidden' && status !== 'closed') {
      if (status === 'applied' || status === 'offer' || status === 'interviewing') sfx.apply()
      else if (res.reward?.xp_gained) sfx.claim()
    }
    if (status === 'applied') setAskApplied(false)
    if (status === 'interviewing') {
      setTab('interview')
      if (!job?.events.some((e) => e.kind === 'interview' && !e.done)) setAskWhen(true)
    }
    refreshJob()
    onChanged()
    if (status === 'hidden') onClose()
  }
  const openDates = (adding: 'interview' | null = null) => {
    setAddDate(adding)
    setTab('notes')
    setAskWhen(false)
  }

  const nextEvent = job?.events
    .filter((e) => ['interview', 'followup', 'thanks'].includes(e.kind) && !e.done)
    .sort((a, b) => parseUtc(a.at).getTime() - parseUtc(b.at).getTime())[0]
  const quietDays = job?.status_updated_at ? Math.floor((Date.now() - new Date(job.status_updated_at + (/[Z+]/.test(job.status_updated_at.slice(-6)) ? '' : 'Z')).getTime()) / 86400000) : null
  const waiting = job?.user_status === 'applied' || job?.user_status === 'interviewing'
  const refreshJob = () =>
    api.job(jobId).then((j) => {
      setJob((cur) => (cur ? { ...j, brief: cur.brief } : j))
      setNotes(j.notes ?? '')
    })
  const m = job?.match_detail
  const l = job?.legit_detail
  const stepIndex = job ? CHAIN.findIndex((c) => c.status === job.user_status) : -1

  return (
    <div className="overlay" onClick={onClose}>
      <aside className="drawer jd" onClick={(e) => e.stopPropagation()} aria-label="Job details">
        <div className="jd-top">
          <button className="icon-btn jd-close" onClick={onClose} aria-label="Close">
            <Icon name="close" size={18} />
          </button>
          <span className="spacer" />
          {job && <ShareToParty title={job.title} company={job.company} url={job.apply_url || job.url} />}
          {job && (
            <a className="btn sm primary" href={job.apply_url || job.url} target="_blank" rel="noreferrer" onClick={() => (!job.user_status || job.user_status === 'saved' ? setAskApplied(true) : undefined)}>
              Apply <Icon name="right" size={15} />
            </a>
          )}
        </div>
        {error && <div className="error-box">{error}</div>}
        {!job ? (
          !error && <div className="spinner" />
        ) : (
          <div className="col" style={{ gap: 16 }}>
            <header className="jd-hero">
              <h2 className="jd-title">{job.title}</h2>
              <div className="jd-company">{job.company}</div>
              <div className="jd-chips">
                {job.match_score != null && (
                  <span className={`fit-chip ${job.match_score >= 85 ? 'great' : job.match_score >= 70 ? 'good' : 'meh'}`}>
                    {fitWord(job.match_score)} · {job.match_score}%
                  </span>
                )}
                <span className={`trust-chip ${legitClass(job.legit_score)}`}>{trustWord(job.legit_score)}</span>
                <span className="faint small">
                  via {boardLabel(job)}
                  {job.posted_at && ` · posted ${timeAgo(job.posted_at)}`}
                </span>
              </div>
            </header>

            <div className="jd-progress" role="group" aria-label="Where this application stands">
              <div className="jd-steps">
                {CHAIN.map((c, i) => (
                  <button
                    key={c.status}
                    className={`jd-step ${i <= stepIndex ? 'on' : ''} ${i === stepIndex ? 'current' : ''}`}
                    onClick={() => setStatus(job.user_status === c.status ? (i > 0 ? CHAIN[i - 1].status : null) : c.status)}
                    title={job.user_status === c.status ? 'Click to step back' : `Mark as ${c.label.toLowerCase()}`}
                  >
                    <span className="jd-step-dot">{i <= stepIndex && <Icon name="check" size={12} />}</span>
                    <span>{c.label}</span>
                  </button>
                ))}
              </div>
              <div className="jd-step-extra">
                <button className={`linkish ${job.user_status === 'closed' ? 'on' : ''}`} onClick={() => (job.user_status === 'closed' ? setStatus(null) : setClosing(true))}>
                  {job.user_status === 'closed' ? 'Reopen' : 'Close it'}
                </button>
                <button className="linkish" onClick={() => setStatus('hidden')}>
                  Not for me
                </button>
                <button className="linkish" onClick={() => openScout({ job: { id: job.id, title: job.title, company: job.company } })}>
                  Tell {SCOUT_NAME} what’s off
                </button>
              </div>
            </div>

            {nextEvent && (
              <button className="jd-next" onClick={() => openDates()}>
                <Icon name={nextEvent.kind === 'interview' ? 'calendar' : 'bell'} size={15} />
                <span>
                  <b>{nextEvent.title}</b> · {nextEvent.kind === 'interview' ? whenWord(nextEvent.at) : whenWord(nextEvent.at, false)}
                </span>
              </button>
            )}
            {job.user_status === 'closed' && job.close_reason && (
              <div className="faint small">Closed: {CLOSED_LABEL[job.close_reason]}.</div>
            )}

            {job.user_status === 'offer' && (
              <section className="panel">
                <OfferPanel jobId={job.id} onChanged={() => (refreshJob(), onChanged())} />
              </section>
            )}

            {job.people.length > 0 && (job.user_status === 'saved' || job.user_status == null) && (
              <div className="jd-know">
                <span>
                  You know <b>{job.people.map((p) => p.name).join(', ')}</b> at {job.company}. A referral is often the fastest way in.
                </span>
                <span className="spacer" />
                <button className="btn sm" onClick={() => setWriteTo(job.people[0])}>
                  <Icon name="mail" size={14} /> Write to {job.people[0].name.split(' ')[0]}
                </button>
              </div>
            )}

            {job.ghost && !['applied', 'interviewing', 'offer', 'closed'].includes(job.user_status ?? '') && (
              <div className={`jd-ghost ${job.ghost.level}`}>
                <strong>{job.ghost.level === 'likely' ? 'This may not be a real opening right now.' : 'This might be a ghost job.'}</strong>
                <ul>
                  {job.ghost.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
                <span className="faint small">
                  Some companies leave listings up long after they stop hiring. It could still be real: if you love it, apply, then check in with a short note after a week. Just don’t pin your hopes on it.
                </span>
              </div>
            )}

            {askWhen && (
              <div className="jd-note">
                <span>When is the interview? JobQuest will remind you the day before and an hour before.</span>
                <span className="spacer" />
                <button className="btn sm primary" onClick={() => openDates('interview')}>
                  Add the date
                </button>
                <button className="btn sm ghost" onClick={() => setAskWhen(false)}>
                  Not yet
                </button>
              </div>
            )}

            {job.skip_reason && (
              <div className="jd-note">
                <ScoutSprite size={30} />
                <div>
                  <strong>
                    {SCOUT_NAME} skipped this one: {job.skip_reason}.
                  </strong>
                  <div className="faint small">Because of something you told him. He can forget it if you’d like jobs like this back.</div>
                </div>
                <span className="spacer" />
                <button className="btn sm" onClick={() => openScout({ job: { id: job.id, title: job.title, company: job.company } })}>
                  Talk to {SCOUT_NAME}
                </button>
              </div>
            )}

            {askApplied && (
              <div className="jd-note">
                <span>Did you send an application?</span>
                <span className="spacer" />
                <button className="btn sm primary" onClick={() => setStatus('applied')}>
                  Yes, I applied
                </button>
                <button className="btn sm ghost" onClick={() => setAskApplied(false)}>
                  Not yet
                </button>
              </div>
            )}

            {checking && (
              <div className="jd-note">
                <span className="spinner" />
                <div>
                  <strong>{job.stage === 'queued_match' ? 'Checking how well it fits…' : 'Checking that it’s trustworthy…'}</strong>
                  <div className="faint small">Results appear here in a minute or two.</div>
                </div>
              </div>
            )}

            {(job.user_status === 'saved' || job.user_status == null) && job.stage === 'ready' && (
              <ApplySteps job={job} onTab={setTab} onApply={() => setAskApplied(true)} />
            )}

            <SquireBar jobId={job.id} applied={['applied', 'interviewing', 'offer'].includes(job.user_status ?? '')} />

            {waiting && quietDays != null && quietDays >= 7 && <Raven job={job} quietDays={quietDays} onSent={() => (refreshJob(), onChanged())} />}

            <div className="jd-tabbar">
            <div className="seg jd-tabs" role="tablist">
              {(
                [
                  ['overview', 'Overview'],
                  ['resume', 'Resume'],
                  ['letter', 'Cover letter'],
                  ['interview', 'Interview'],
                  ['posting', 'Posting'],
                  ['notes', 'Dates & notes'],
                ] as [Tab, string][]
              ).map(([key, label]) => (
                <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(key)}>
                  {label}
                  {key === 'letter' && job.letter_count > 0 && <span className="tab-count">{job.letter_count}</span>}
                  {key === 'notes' && (job.notes || nextEvent) && <span className="dot" />}
                </button>
              ))}
            </div>
            </div>

            {tab === 'overview' && (
              <>
                {(m?.verdict || (m?.why_fits?.length ?? 0) > 0 || (m?.gaps?.length ?? 0) > 0) && (
                  <section className="jd-fit">
                    {m?.verdict && <p className="jd-verdict">{m.verdict}</p>}
                    <div className="grid-2 jd-fit-lists">
                      <List title="Why it fits" items={m?.why_fits?.slice(0, 3)} />
                      <List title="Gaps to think about" items={m?.gaps?.slice(0, 3)} />
                    </div>
                  </section>
                )}
                <FitFacts job={job} />
                {job.pay_compare && (
                  <p className={`jd-pay small ${job.pay_compare.where}`}>
                    Pay: {job.pay_compare.where === 'typical' ? 'about typical' : job.pay_compare.where === 'above' ? 'above typical' : 'below typical'} for jobs like yours
                    (most pay ${Math.round(job.pay_compare.low / 1000)}k to ${Math.round(job.pay_compare.high / 1000)}k).
                  </p>
                )}
                <JobBrief brief={job.brief} checks={job.brief_checks} skills={skills} reading={reading} flags={(l?.signals ?? []).filter((s) => s.status === 'bad').map((s) => `${s.label}: ${s.detail}`)} />
                {briefError && <div className="faint small">The AI summary isn’t available right now ({briefError}). Showing the quick version.</div>}

                <details className="more">
                  <summary>
                    Show all the details <Icon name="chevron" size={16} />
                  </summary>
                  <div className="col" style={{ gap: 14, paddingTop: 8 }}>
                    <div className="grid-2">
                      <section className="panel">
                        <div className="row">
                          <h3 style={{ margin: 0 }}>Fit</h3>
                          <span className="spacer" />
                          <span className="big-score fit">{job.match_score ?? '–'}%</span>
                        </div>
                        {m?.rule_only && <div className="info-box small">Scored by keyword rules only (no AI set up).</div>}
                        {m?.toward_goal != null && (
                          <p className="jd-path small">
                            <b>Toward your path: {m.toward_goal}%</b> {m.goal_note}
                          </p>
                        )}
                        <List title="Why it fits" items={m?.why_fits} />
                        <List title="Gaps" items={m?.gaps} />
                        <List title="Blockers" items={m?.blockers} />
                      </section>
                      <section className="panel">
                        <div className="row">
                          <h3 style={{ margin: 0 }}>Trustworthiness</h3>
                          <span className="spacer" />
                          <span className={`big-score ${legitClass(job.legit_score)}`}>{job.legit_score ?? '–'}%</span>
                        </div>
                        {l && (
                          <>
                            <div className="small" style={{ marginTop: 6 }}>
                              <strong className={legitClass(job.legit_score)}>{l.label}</strong>
                              <span className="faint">
                                {' '}
                                · evidence {l.rule_score}
                                {l.ai_score != null ? ` · AI review ${l.ai_score}` : ''}
                                {l.researched_online ? ' · researched online' : ''}
                              </span>
                            </div>
                            <ul className="signals">
                              {l.signals.map((sig, i) => (
                                <li key={i} className={`sig-${sig.status}`} title={sig.detail}>
                                  <span className="sig-pts">{sig.points > 0 ? `+${sig.points}` : sig.points || '±0'}</span>
                                  <span>
                                    {sig.label}
                                    <span className="faint small"> · {sig.detail}</span>
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </>
                        )}
                      </section>
                    </div>
                    {l?.review && (
                      <section className="panel">
                        <h3>What the background check found</h3>
                        {l.review.verdict && (
                          <p>
                            <strong>{l.review.verdict}</strong>
                          </p>
                        )}
                        {l.review.company_summary && <p className="muted">{l.review.company_summary}</p>}
                        <div className="grid-2">
                          <List title="Good signs" items={l.review.positives} />
                          <List title="Concerns" items={l.review.concerns} />
                        </div>
                        <List title="Research notes" items={l.review.research_notes} />
                      </section>
                    )}
                    {l?.review_error && <div className="info-box small">The AI background check isn’t available: {l.review_error}</div>}
                    {l && <div className="faint small">{l.disclaimer}</div>}
                  </div>
                </details>
              </>
            )}

            {tab === 'interview' && <BossBattle job={job} aiReady={aiReady} />}

            {tab === 'resume' && <Forge job={job} aiReady={aiReady} />}

            {tab === 'letter' && <CoverLetterPanel job={job} aiReady={aiReady} onChanged={onLettersChanged} onMarkApplied={() => setStatus('applied')} />}

            {tab === 'posting' && (
              <section className="panel">
                <PostingText text={job.description} />
                <a className="btn sm" href={job.url} target="_blank" rel="noreferrer" style={{ marginTop: 8 }}>
                  View the original on {job.via ?? sourceLabel(job.source)} <Icon name="right" size={15} />
                </a>
              </section>
            )}

            {tab === 'notes' && (
              <section className="panel">
                <JobTimeline key={addDate ?? 'none'} job={job} startAdding={addDate} onChanged={() => (refreshJob(), onChanged())} />
              </section>
            )}
            {tab === 'notes' && (
              <section className="panel">
                <PeopleSection company={job.company} job={job} />
              </section>
            )}
            {tab === 'notes' && (
              <section className="panel">
                <h3>Your notes</h3>
                <textarea rows={6} value={notes} placeholder="Recruiter name, what they asked, anything worth remembering…" onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== (job.notes ?? '') && api.setNotes(job.id, notes).then(onChanged)} />
                <div className="row" style={{ marginTop: 6 }}>
                  <span className="faint small">Saved when you click away. {kept('Stays on this computer.', 'Only you can see it.')}</span>
                  <span className="spacer" />
                  {waiting && <Raven job={job} quietDays={quietDays} compact onSent={() => (refreshJob(), onChanged())} />}
                </div>
              </section>
            )}
          </div>
        )}
        {writeTo && job && <PersonMessage person={writeTo} job={job} onDone={() => (setWriteTo(null), refreshJob())} />}
        {closing && job && (
          <CloseFlow
            job={job}
            onDone={(closed) => {
              setClosing(false)
              if (closed) {
                refreshJob()
                onChanged()
              }
            }}
          />
        )}
      </aside>
    </div>
  )
}

/** Applying, broken into small steps. The optional ones say so; each one finished is a real step forward. */
/** What the screening worked out in code: how fresh it is, the tools it asks for, years, and the other boards it's on. */
function FitFacts({ job }: { job: Detail }) {
  const tools = job.fit?.tools
  const years = job.fit?.years
  const also = [...new Map((job.also_at ?? []).map((a) => [sourceLabel(a.source), a.url])).entries()]
  if (!tools && !(years && years.have != null) && !job.fresh && !also.length) return null
  const have = years?.have != null ? Math.round(years.have * 10) / 10 : null
  return (
    <section className="jd-facts">
      {job.fresh && (
        <p className="jd-fresh">
          <Icon name="clock" size={15} /> {job.age_days === 0 ? 'Posted today.' : `Posted ${job.age_days ?? 'a couple of'} day${job.age_days === 1 ? '' : 's'} ago.`} Early applicants hear back more often.
        </p>
      )}
      {tools && (
        <div className="jd-tools">
          <span className="small">
            You have {tools.have.length} of the {tools.asked.length} tools it asks for{tools.missing.length ? '. The rest are worth a line in your cover letter if you know them.' : '.'}
          </span>
          <span className="tool-chips">
            {tools.asked.map((t) => (
              <span key={t} className={`tool ${tools.have.includes(t) ? 'have' : 'miss'}`}>
                {tools.have.includes(t) && <Icon name="check" size={12} />} {t}
              </span>
            ))}
          </span>
        </div>
      )}
      {years && have != null && years.asks - have >= 1 && (
        <p className="small muted">
          Asks for {years.asks}+ years{years.equivalent ? ' (or equivalent experience)' : ''}; you have {have}.
        </p>
      )}
      {also.length > 0 && (
        <p className="small muted">
          Also posted on{' '}
          {also.map(([label, url], i) => (
            <span key={label}>
              {i > 0 && ', '}
              <a href={url} target="_blank" rel="noreferrer">
                {label}
              </a>
            </span>
          ))}
          .
        </p>
      )}
    </section>
  )
}

function ApplySteps({ job, onTab, onApply }: { job: Detail; onTab: (t: Tab) => void; onApply: () => void }) {
  const steps: { key: string; label: string; hint: string; done: boolean; action: () => void; cta: string }[] = [
    { key: 'read', label: 'Read what they ask for', hint: 'Two minutes: just the must-haves', done: false, action: () => onTab('overview'), cta: 'It’s below' },
    { key: 'resume', label: 'Tailor your resume', hint: 'Optional, and it helps most for great fits', done: job.tailored, action: () => onTab('resume'), cta: 'Open' },
    { key: 'letter', label: 'Draft a cover letter', hint: 'Optional: only if they ask', done: job.letter_count > 0, action: () => onTab('letter'), cta: 'Open' },
    { key: 'apply', label: 'Send the application', hint: 'Their site opens in a new tab', done: false, action: onApply, cta: 'Apply' },
  ]
  return (
    <details className="apply-steps" open={job.user_status === 'saved'}>
      <summary>
        <span>Applying, one small step at a time</span>
        <Icon name="chevron" size={15} />
      </summary>
      <ol>
        {steps.map((s, i) => (
          <li key={s.key} className={s.done ? 'done' : ''}>
            <span className="as-num">{s.done ? <Icon name="check" size={12} /> : i + 1}</span>
            <span className="as-text">
              <b>{s.label}</b>
              <span className="faint small">{s.hint}</span>
            </span>
            {!s.done && s.key !== 'read' &&
              (s.key === 'apply' ? (
                <a className="btn sm primary" href={job.apply_url || job.url} target="_blank" rel="noreferrer" onClick={s.action}>
                  {s.cta} <Icon name="right" size={14} />
                </a>
              ) : (
                <button className="btn sm ghost" onClick={s.action}>
                  {s.cta}
                </button>
              ))}
          </li>
        ))}
      </ol>
    </details>
  )
}

const CLOSED_LABEL: Record<string, string> = {
  rejected: 'they said no',
  no_reply: 'never heard back',
  withdrew: 'you withdrew',
  filled: 'the job was filled or pulled',
  declined: 'you turned down the offer',
  other: 'something else',
}

export function Gauge({ label, value, cls, size = 64 }: { label: string; value: number | null; cls: string; size?: number }) {
  const pct = Math.max(0, Math.min(100, value ?? 0))
  return (
    <div className={`gauge ${cls}`} style={{ width: size, height: size, ['--pct' as string]: `${pct}%` }} title={`${label}: ${value ?? '–'}%`}>
      <div className="gauge-inner">
        <span className="gauge-val">{value ?? '–'}</span>
        <span className="gauge-label">{label}</span>
      </div>
    </div>
  )
}

function List({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null
  return (
    <div className="jd-list">
      <h4>{title}</h4>
      <ul>
        {items.map((it, i) => (
          <li key={i}>{it}</li>
        ))}
      </ul>
    </div>
  )
}

/** Post this job to your Tavern party's chat (only when you click, and only if you're in a party). */
function ShareToParty({ title, company, url }: { title: string; company: string; url: string }) {
  const [state, setState] = useState<'hidden' | 'ready' | 'sent'>('hidden')
  const toast = useToast()
  useEffect(() => {
    api
      .realmStatus()
      .then((st) => (st.connected ? api.realm<{ party: { name: string } | null }>('GET', 'parties/mine') : null))
      .then((r) => r?.party && setState('ready'))
      .catch(() => undefined)
  }, [])
  if (state === 'hidden') return null
  return (
    <button
      className="btn sm ghost"
      disabled={state === 'sent'}
      title="Post this job to your party's chat"
      onClick={async () => {
        const link = url.startsWith('manual:') ? '' : ` ${url}`
        await api.realm('POST', 'parties/mine/chat', { text: `📌 Found this: ${title} at ${company}${link}`.slice(0, 500) })
        setState('sent')
        toast('Shared with your party', `${title} at ${company}`)
      }}
    >
      {state === 'sent' ? 'Shared' : 'Share with party'}
    </button>
  )
}


const SQUIRE_LINE: Record<string, string> = {
  queued: 'Auto-apply will start on this shortly.',
  working: 'Auto-apply is filling in the application…',
  waiting_you: 'Filled in. Check it in the auto-apply browser window and press Submit.',
  needs_you: 'Auto-apply needs you in its browser window.',
  submitted: 'Auto-apply sent this application.',
}

/** "Send the Squire": queue this job for the application helper, and show how it's going. */
function SquireBar({ jobId, applied }: { jobId: number; applied: boolean }) {
  const [target, setTarget] = useState<SquireTarget | null>(null)
  const [app, setApp] = useState<SquireApp | null>(null)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const refresh = () =>
    api
      .squire()
      .then((o) => setApp(o.applications.find((a) => a.job_id === jobId) ?? null))
      .catch(() => undefined)
  useEffect(() => {
    api.squireTarget(jobId).then(setTarget).catch(() => undefined)
    refresh()
  }, [jobId])
  useServerEvents((e) => {
    if (e.type === 'squire') refresh()
  })
  if (!target) return null
  const live = app && SQUIRE_LINE[app.status]
  if (live) {
    return (
      <div className={`jd-squire ${app.status}`}>
        <span>{live}</span>
        {app.message && ['working', 'needs_you'].includes(app.status) && <span className="faint small">{app.message}</span>}
        <span className="spacer" />
        <a className="btn sm ghost" href="#squire">
          Open auto-apply
        </a>
      </div>
    )
  }
  if (applied) return null
  if (target.support === 'none') {
    return (
      <div className="jd-squire none">
        <span>{target.note}</span>
      </div>
    )
  }
  const send = async () => {
    setBusy(true)
    try {
      const a = await api.squireApply(jobId)
      setApp(a)
      sfx.claim(2)
      if (a.status === 'failed') toast('Auto-apply can’t apply here', a.message ?? '')
    } catch (e) {
      toast('Auto-apply', (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="jd-squire ready">
      <span>
        <b>Auto-apply can fill this in for you.</b>{' '}
        <span className="muted small">
          {target.support === 'full' ? 'It fills in the whole form from your details and resume; you check it and press Submit.' : 'It fills each page of this site while you click through.'}
        </span>
      </span>
      <span className="spacer" />
      <button className="btn sm" disabled={busy} onClick={send}>
        <Icon name="wand" size={15} /> {busy ? 'Starting…' : 'Fill it in'}
      </button>
    </div>
  )
}
