import { useEffect, useRef, useState } from 'react'
import { api, type InterviewPrep, type JobDetail } from '../api'
import { burst, confetti, floatText, RARITY_COLORS } from '../game/fx'
import { sfx } from '../game/sfx'
import { WizardWorking } from './Wizard'
import { DragonScene } from '../call/Dragon'
import { InterviewCall } from '../call/InterviewCall'
import './BossBattle.css'
import { Icon } from './Icon'

const KIND: Record<string, string> = { behavioral: 'Behavioral', technical: 'Technical', role: 'Role', company: 'Company', curveball: 'Curveball' }

/** Interview prep as a boss fight: the panel's HP drops as practice answers land. */
export function BossBattle({ job, aiReady }: { job: JobDetail; aiReady: boolean }) {
  const [prep, setPrep] = useState<InterviewPrep | null | undefined>(undefined)
  const [summoning, setSummoning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [hit, setHit] = useState(false)
  const [call, setCall] = useState<{ key: number; firstName: string } | null>(null)
  const bossRef = useRef<HTMLDivElement>(null)

  const startCall = async () => {
    let firstName = ''
    try {
      const p = await api.profile()
      const name = p.analysis?.sheet.name && p.analysis.sheet.name !== 'Adventurer' ? p.analysis.sheet.name : p.contact?.name
      firstName = (name || '').split(' ')[0]
    } catch {
      /* the dragon says "there" */
    }
    setCall({ key: Date.now(), firstName })
  }

  useEffect(() => {
    api.interview(job.id).then((r) => setPrep(r.prep)).catch(() => setPrep(null))
  }, [job.id])

  const summon = async () => {
    setSummoning(true)
    setError(null)
    try {
      const r = await api.makeInterview(job.id)
      setPrep(r.prep)
      sfx.reveal('Epic')
    } catch (e) {
      setError((e as Error).message)
      sfx.error()
    } finally {
      setSummoning(false)
    }
  }

  const onGraded = (next: InterviewPrep, damage: number, defeated: boolean) => {
    setPrep(next)
    const r = bossRef.current?.getBoundingClientRect()
    if (damage > 0 && r) {
      setHit(true)
      setTimeout(() => setHit(false), 450)
      floatText(`-${damage} HP`, r.left + r.width / 2, r.top + 20, 'bad')
      burst(r.left + r.width / 2, r.top + r.height / 2, RARITY_COLORS.bad, 18 + Math.round(damage / 5))
      sfx.apply()
    }
    if (defeated) {
      setTimeout(() => {
        confetti()
        sfx.levelUp()
      }, 400)
    }
  }

  if (prep === undefined) return <div className="spinner" />
  if (!prep)
    return (
      <section className="panel boss-intro">
        <div className="boss-emoji portrait idle">
          <DragonScene mood="idle" portrait />
        </div>
        <h3>Prepare for the interview</h3>
        <p className="muted">
          Summon this job's interview boss: {aiReady ? 'the AI predicts the questions this employer is likely to ask, built from the posting and your resume.' : 'a classic set of interview questions with tips.'} Practice answers
          {aiReady ? ' and get honest, kind feedback. Each good answer deals damage.' : '.'} Beat the boss before the real thing.
        </p>
        {error && <div className="error-box small">{error}</div>}
        <button className="btn primary" onClick={summon} disabled={summoning}>
          {summoning && <span className="spinner" />} {summoning ? 'The boss approaches…' : 'Summon the boss'}
        </button>
        {summoning && aiReady && <WizardWorking task="boss" />}
      </section>
    )

  const pct = (prep.hp / prep.hp_max) * 100
  const answered = Object.keys(prep.answers).length
  return (
    <div className="col" style={{ gap: 12 }}>
      <section className={`panel boss ${prep.defeated ? 'defeated' : ''}`}>
        <div ref={bossRef} className={`boss-emoji portrait ${hit ? 'hit' : ''}`}>
          <DragonScene mood={prep.defeated ? 'happy' : hit ? 'asking' : 'idle'} name={prep.boss.name} portrait />
        </div>
        <div style={{ flex: '1 1 200px', minWidth: 0 }}>
          <div className="boss-name">{prep.boss.name}</div>
          {prep.boss.taunt && !prep.defeated && <div className="boss-taunt">“{prep.boss.taunt}”</div>}
          {prep.defeated && <div className="boss-taunt gold">Defeated! You've rehearsed every question. Walk in confident.</div>}
          <div className="hp-row">
            <span className="hp-label">HP</span>
            <div className="hp-bar">
              <div style={{ width: `${pct}%` }} />
            </div>
            <span className="hp-num">
              {prep.hp}/{prep.hp_max}
            </span>
          </div>
          <div className="faint small">
            {answered}/{prep.questions.length} questions practiced{!aiReady && ' · set up an AI to get feedback and deal damage'}
          </div>
        </div>
        <button className="btn sm ghost" onClick={summon} disabled={summoning} title="New set of questions (the boss returns at full health)">
          {summoning ? <span className="spinner" /> : <Icon name="dice" size={16} />} New questions
        </button>
      </section>
      <section className="panel call-invite">
        <div className="call-invite-tile" aria-hidden>
          <DragonScene mood="idle" name={prep.boss.name} />
          <span className="call-invite-live">Live</span>
        </div>
        <div className="call-invite-text">
          <h3>Take the interview call</h3>
          <p className="muted small" style={{ margin: 0 }}>
            {prep.boss.name} calls you for a mock video interview: questions out loud, captions, a transcript, and real follow-ups. Answer by talking (great
            practice for the real thing) or by typing. Every answer still damages the boss.
          </p>
          {prep.calls && prep.calls.length > 0 && <LastCall call={prep.calls[prep.calls.length - 1]} />}
        </div>
        <button className="btn primary call-invite-btn" onClick={startCall}>
          <Icon name="phone" size={18} /> Start the call
        </button>
      </section>
      {call && (
        <InterviewCall
          key={call.key}
          job={job}
          prep={prep}
          firstName={call.firstName}
          onPrep={(p) => setPrep(p)}
          onClose={() => setCall(null)}
          onAgain={() => setCall({ ...call, key: Date.now() })}
        />
      )}
      {prep.questions.map((q, i) => (
        <QuestionCard key={`${prep.id}-${i}`} jobId={job.id} index={i} q={q} result={prep.answers[String(i)]} aiReady={aiReady} onGraded={onGraded} />
      ))}
    </div>
  )
}

function QuestionCard({
  jobId,
  index,
  q,
  result,
  aiReady,
  onGraded,
}: {
  jobId: number
  index: number
  q: InterviewPrep['questions'][number]
  result: InterviewPrep['answers'][string] | undefined
  aiReady: boolean
  onGraded: (p: InterviewPrep, damage: number, defeated: boolean) => void
}) {
  const [open, setOpen] = useState(false)
  const [answer, setAnswer] = useState(result?.answer ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const grade = result?.last ?? result?.grade
  const best = result?.grade.score

  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.answerInterview(jobId, index, answer)
      onGraded(r.prep, r.damage, r.defeated_now)
    } catch (e) {
      setError((e as Error).message)
      sfx.error()
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={`panel qcard ${best != null ? (best >= 70 ? 'strong' : 'tried') : ''}`}>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <span className="qnum">{index + 1}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="qtext">{q.question}</div>
          <div className="row small" style={{ gap: 8, marginTop: 4 }}>
            <span className="chip small">{KIND[q.kind] ?? q.kind}</span>
            {best != null && <span className={`chip small ${best >= 70 ? 'good' : ''}`}>Best: {best}</span>}
          </div>
        </div>
        <button className="btn sm" onClick={() => setOpen(!open)}>
          {open ? 'Close' : best != null ? 'Practice again' : 'Practice'}
        </button>
      </div>
      {open && (
        <div className="col" style={{ gap: 10, marginTop: 12 }}>
          {q.why && <div className="small"><strong>What they're checking:</strong> <span className="muted">{q.why}</span></div>}
          {q.tip && <div className="small"><strong>Tip:</strong> <span className="muted">{q.tip}</span></div>}
          {q.outline && (
            <details className="small">
              <summary>Show an outline from your resume</summary>
              <p className="muted" style={{ marginTop: 6, whiteSpace: 'pre-wrap' }}>{q.outline}</p>
            </details>
          )}
          <textarea rows={5} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Answer like you would out loud. A few sentences: what happened, what you did, how it turned out." />
          {error && <div className="error-box small">{error}</div>}
          {aiReady ? (
            <button className="btn primary" style={{ alignSelf: 'flex-start' }} disabled={busy || answer.trim().length < 20} onClick={submit}>
              {busy && <span className="spinner" />} {busy ? 'The boss is judging…' : 'Strike!'}
            </button>
          ) : (
            <div className="faint small">Practice out loud with this one. Set up an AI in Settings to get scored feedback.</div>
          )}
          {grade && (
            <div className="grade">
              <div className="row">
                <span className={`grade-score ${grade.score >= 85 ? 'great' : grade.score >= 70 ? 'good' : grade.score >= 50 ? 'ok' : 'low'}`}>{grade.score}</span>
                <strong style={{ flex: 1 }}>{grade.verdict}</strong>
              </div>
              {grade.strengths.length > 0 && (
                <>
                  <div className="grade-head">What worked</div>
                  <ul className="brief-list small good">
                    {grade.strengths.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </>
              )}
              {grade.improve.length > 0 && (
                <>
                  <div className="grade-head">To make it stronger</div>
                  <ul className="brief-list small warn">
                    {grade.improve.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </>
              )}
              {grade.stronger_answer && (
                <details className="small">
                  <summary>A stronger version of your answer</summary>
                  <p style={{ marginTop: 6, whiteSpace: 'pre-wrap' }}>{grade.stronger_answer}</p>
                </details>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  )
}


function LastCall({ call }: { call: NonNullable<InterviewPrep['calls']>[number] }) {
  const scores = call.results.map((r) => r.score).filter((x): x is number => x != null)
  const avg = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : null
  const mins = Math.max(1, Math.round(call.seconds / 60))
  return (
    <div className="faint small" style={{ marginTop: 6 }}>
      Last call: {new Date(call.at).toLocaleDateString()} · {mins} min · {call.mode === 'voice' ? 'spoken' : 'typed'}
      {avg != null ? ` · average answer ${avg}` : ''}
    </div>
  )
}
