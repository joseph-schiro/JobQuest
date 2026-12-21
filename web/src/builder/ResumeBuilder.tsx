import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api, type BuilderData, type BuilderReply, type Contact, type ResumeDraft } from '../api'
import { blip, listen, loadVoices, micLevel, naturalReady, prepareVoices, ringtone, speak, sttSupported, ttsSupported, type Listener } from '../call/speech'
import { Icon } from '../components/Icon'
import { FROG_NAME } from '../game/frog'
import { FrogScene, FrogSprite, type FrogMood } from './Frog'
import { ResumePaper } from './ResumePaper'
import './ResumeBuilder.css'
import { kept } from '../host'

type Start = 'new' | 'update' | 'continue'

const STAGES: { label: string; steps: string[] }[] = [
  { label: 'Basics', steps: ['contact', 'target'] },
  { label: 'Jobs', steps: ['job_title', 'job_dates', 'job_duties', 'job_more', 'job_review', 'job_next', 'still_there', 'left_when', 'new_job', 'freshen'] },
  { label: 'School', steps: ['education'] },
  { label: 'Skills', steps: ['skills'] },
  { label: 'Summary', steps: ['summary'] },
  { label: 'Done', steps: ['done'] },
]
const WRITING: Record<string, string> = {
  job_duties: 'Writing it up…',
  job_more: 'Adding that in…',
  freshen: 'Tidying your bullet points…',
  education: 'Noting it down…',
  skills: 'Writing your summary…',
  summary: 'Rewriting…',
}

/** Build or update a resume by talking with Mossworth: chat (or a call) on the left, the page taking shape on the right. */
export function ResumeBuilder({ start, onClose, onUsed }: { start: Start; onClose: () => void; onUsed?: () => void }) {
  const [draft, setDraft] = useState<ResumeDraft | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<'chat' | 'paper'>('chat')
  const [call, setCall] = useState(false)
  const [used, setUsed] = useState<string | null>(null)
  const ended = useRef(false)

  useEffect(() => {
    let live = true
    const begin = async () => {
      try {
        if (start === 'continue') {
          const r = await api.builder()
          if (r.draft) return live && setDraft(r.draft)
        }
        const r = await api.builderStart(start === 'update' ? 'update' : 'new')
        if (live) setDraft(r.draft)
      } catch (e) {
        if (live) setError((e as Error).message)
      }
    }
    void begin()
    return () => {
      live = false
      ended.current = true
    }
  }, [start])

  useEffect(() => {
    void api.interviewCallHold(120).catch(() => undefined)
    const id = window.setInterval(() => void api.interviewCallHold(90).catch(() => undefined), 45000)
    return () => {
      window.clearInterval(id)
      void api.interviewCallHold(0).catch(() => undefined)
    }
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !call && (e.target as HTMLElement)?.tagName !== 'TEXTAREA' && (e.target as HTMLElement)?.tagName !== 'INPUT') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, call])

  const send = async (payload: BuilderReply) => {
    if (!draft || busy) return false
    setBusy(true)
    setError(null)
    const said = payload.text?.trim() || payload.choice
    if (said) setDraft({ ...draft, chat: [...draft.chat, { who: 'you', text: said }] })
    try {
      const r = await api.builderReply(payload)
      if (!ended.current) setDraft(r.draft)
      return true
    } catch (e) {
      setError((e as Error).message)
      setDraft(draft)
      return false
    } finally {
      setBusy(false)
    }
  }
  const edit = async (data: BuilderData) => {
    if (!draft) return
    setDraft({ ...draft, data })
    try {
      const r = await api.builderEdit({
        contact: data.contact,
        headline: data.headline,
        summary: data.summary,
        jobs: data.jobs.map(({ title, company, location, start, end, bullets }) => ({ title, company, location, start, end, bullets })),
        education: data.education,
        certifications: data.certifications,
        skills: data.skills,
      })
      setDraft(r.draft)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const restart = async () => {
    if (!window.confirm('Start over? What you have so far will be cleared.')) return
    setCall(false)
    setBusy(true)
    try {
      await api.builderDiscard()
      setDraft((await api.builderStart(draft?.mode ?? 'new')).draft)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const use = async () => {
    setBusy(true)
    try {
      const r = await api.builderUse()
      setUsed(r.filename)
      onUsed?.()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const stage = draft ? Math.max(0, STAGES.findIndex((s) => s.steps.includes(draft.step.name))) : 0
  const focusJob = draft?.step.job

  return createPortal(
    <div className="rb" role="dialog" aria-label={`Resume builder with ${FROG_NAME}`}>
      <header className="rb-top">
        <FrogSprite size={36} mood={busy ? 'writing' : 'idle'} />
        <div className="rb-title">
          <strong>Resume builder</strong>
          <small>with {FROG_NAME}</small>
        </div>
        <ol className="rb-stages" aria-label="Progress">
          {STAGES.map((s, i) => (
            <li key={s.label} className={i < stage ? 'done' : i === stage ? 'now' : ''}>
              {s.label}
            </li>
          ))}
        </ol>
        <span className="spacer" />
        {draft && draft.step.name !== 'done' && (
          <button className={`btn sm ${call ? 'danger' : ''}`} onClick={() => setCall((c) => !c)} title={call ? 'End the call (your progress stays)' : 'Talk it through out loud instead of typing'}>
            <Icon name="phone" size={16} /> {call ? 'Hang up' : `Call ${FROG_NAME}`}
          </button>
        )}
        <button className="btn sm ghost rb-restart" onClick={restart} disabled={!draft || busy}>
          Start over
        </button>
        <button className="icon-btn" onClick={onClose} aria-label="Close (your progress is saved)" title="Close. Your progress is saved.">
          <Icon name="close" size={18} />
        </button>
      </header>

      <div className="rb-tabs seg" role="tablist">
        <button role="tab" aria-selected={tab === 'chat'} className={tab === 'chat' ? 'on' : ''} onClick={() => setTab('chat')}>
          {call ? 'Call' : 'Chat'}
        </button>
        <button role="tab" aria-selected={tab === 'paper'} className={tab === 'paper' ? 'on' : ''} onClick={() => setTab('paper')}>
          Your resume
        </button>
      </div>

      {!draft ? (
        <div className="rb-loading">
          {error ? (
            <div className="error-box">{error}</div>
          ) : (
            <>
              <FrogSprite size={110} mood="writing" />
              <p className="muted pulse">{start === 'update' ? `${FROG_NAME} is reading your resume. This can take a minute…` : `${FROG_NAME} is getting his quill ready…`}</p>
            </>
          )}
        </div>
      ) : (
        <div className={`rb-body show-${tab}`}>
          <section className="rb-chat" aria-label={`Conversation with ${FROG_NAME}`}>
            {call ? (
              <CallView draft={draft} busy={busy} onSend={send} onHangUp={() => setCall(false)} />
            ) : (
              <>
                <Messages draft={draft} busy={busy} />
                {error && <div className="error-box small rb-error">{error}</div>}
                <StepInput draft={draft} busy={busy} onSend={send} onUse={use} used={used} onClose={onClose} />
              </>
            )}
          </section>
          <section className="rb-paper-wrap" aria-label="Your resume so far">
            <div className="rb-paper-tools">
              <span className="faint small">Click any line to change it.</span>
              <span className="spacer" />
              <a className="btn sm ghost" href={api.builderDocxUrl} download>
                <Icon name="download" size={15} /> Word file
              </a>
            </div>
            <ResumePaper data={draft.data} years={draft.years} editable={!busy} focusJob={focusJob} onChange={edit} />
          </section>
        </div>
      )}
    </div>,
    document.body,
  )
}

function Messages({ draft, busy }: { draft: ResumeDraft; busy: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [draft.chat.length, busy])
  return (
    <div className="rb-msgs" aria-live="polite">
      {draft.chat.map((m, i) => {
        const first = m.who === 'frog' && draft.chat[i - 1]?.who !== 'frog'
        return m.who === 'frog' ? (
          <div key={i} className={`rb-msg frog ${first ? 'first' : ''}`}>
            {first ? <FrogSprite size={32} /> : <span className="rb-avatar-gap" />}
            <p>{m.text}</p>
          </div>
        ) : (
          <div key={i} className="rb-msg you">
            <p>{m.text}</p>
          </div>
        )
      })}
      {busy && (
        <div className="rb-msg frog first">
          <FrogSprite size={32} mood="writing" />
          <p className="rb-writing">
            {WRITING[draft.step.name] ?? 'One moment…'}
            <span className="sc-dots">
              <i />
              <i />
              <i />
            </span>
          </p>
        </div>
      )}
      <div ref={end} />
    </div>
  )
}

/** The answer box for the current question: a form, a text box, buttons, the skills list, or the finish line. */
function StepInput({
  draft,
  busy,
  onSend,
  onUse,
  used,
  onClose,
  voiceText,
  listening,
  silenceLeft,
}: {
  draft: ResumeDraft
  busy: boolean
  onSend: (p: BuilderReply) => Promise<boolean>
  onUse?: () => void
  used?: string | null
  onClose?: () => void
  voiceText?: string
  listening?: boolean
  silenceLeft?: number | null
}) {
  const input = draft.input
  const [typed, setTyped] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)
  const stepKey = `${draft.step.name}-${draft.step.job ?? ''}-${draft.chat.length}`
  useEffect(() => {
    setTyped('')
    if (input.kind === 'text' || input.kind === 'summary') box.current?.focus()
  }, [stepKey, input.kind])

  if (input.kind === 'contact') return <ContactForm contact={draft.data.contact} busy={busy} onSend={(contact) => onSend({ contact })} />
  if (input.kind === 'skills') return <SkillsPicker skills={draft.data.skills} ideas={draft.data.skill_ideas} busy={busy} onSend={(skills) => onSend({ skills })} />
  if (input.kind === 'done') {
    return (
      <div className="rb-input rb-done">
        {used ? (
          <>
            <p>
              <strong>Done!</strong> “{used}” is now your resume. JobQuest is reading it, and the search will follow it.
            </p>
            <button className="btn primary" onClick={onClose}>
              Close
            </button>
          </>
        ) : (
          <>
            <p className="muted small">Your resume is saved here. Download it as a Word file, or make it your JobQuest resume.</p>
            <div className="row">
              <button className="btn primary" onClick={onUse} disabled={busy}>
                Use as my resume
              </button>
              <a className="btn" href={api.builderDocxUrl} download>
                <Icon name="download" size={16} /> Download Word file
              </a>
            </div>
          </>
        )}
      </div>
    )
  }
  const value = typed || voiceText || ''
  const sendText = async () => {
    const text = value.trim()
    if (!text || busy) return
    if (await onSend({ text })) setTyped('')
  }
  const choices = input.choices ?? []
  return (
    <div className="rb-input">
      {input.kind === 'summary' && draft.data.summary && (
        <div className="rb-summary-card">
          {draft.data.headline && <strong>{draft.data.headline}</strong>}
          <p>{draft.data.summary}</p>
        </div>
      )}
      {input.kind === 'choices' ? (
        <div className="rb-choices">
          {choices.map((c) => (
            <button key={c} className={`btn ${c === choices[0] ? 'primary' : ''}`} disabled={busy} onClick={() => onSend({ choice: c })}>
              {c}
            </button>
          ))}
        </div>
      ) : (
        <>
          {listening && (
            <div className="rb-listening small">
              <span className="listen-dot" /> Listening{silenceLeft != null ? <em> · sending in {Math.ceil(silenceLeft / 1000)}…</em> : <em> · or type</em>}
            </div>
          )}
          <div className="rb-text">
            <textarea
              ref={box}
              rows={input.long ? 4 : 2}
              value={value}
              placeholder={input.placeholder ?? 'Your answer…'}
              onChange={(e) => setTyped(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void sendText()
                }
              }}
              disabled={busy}
              aria-label="Your answer"
            />
            <button className="btn primary" onClick={sendText} disabled={busy || !value.trim()}>
              Send
            </button>
          </div>
          <div className="rb-choices small-row">
            {choices.map((c) => (
              <button key={c} className="btn sm" disabled={busy} onClick={() => onSend(value.trim() ? { choice: c, text: value.trim() } : { choice: c })}>
                {c}
              </button>
            ))}
            {input.kind === 'summary' && draft.data.summary && (
              <button className="btn sm primary" disabled={busy} onClick={() => onSend({ choice: 'Looks good' })}>
                Looks good
              </button>
            )}
            {input.kind === 'summary' && !draft.data.summary && (
              <button className="btn sm" disabled={busy} onClick={() => onSend({ choice: 'Skip' })}>
                Skip the summary
              </button>
            )}
            {input.skip && (
              <button className="btn sm ghost" disabled={busy} onClick={() => onSend({ choice: input.skip })}>
                {input.skip}
              </button>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function ContactForm({ contact, busy, onSend }: { contact: Contact; busy: boolean; onSend: (c: Contact) => void }) {
  const [c, setC] = useState<Contact>(contact)
  const field = (key: 'name' | 'email' | 'phone' | 'location', label: string, placeholder: string, type = 'text') => (
    <label className="field">
      {label}
      <input type={type} value={c[key]} placeholder={placeholder} onChange={(e) => setC({ ...c, [key]: e.target.value })} autoComplete={key === 'location' ? 'address-level2' : key} />
    </label>
  )
  return (
    <form
      className="rb-input rb-contact"
      onSubmit={(e) => {
        e.preventDefault()
        if (c.name.trim()) onSend(c)
      }}
    >
      <div className="grid-2">
        {field('name', 'Your name', 'First and last name')}
        {field('location', 'Where you live', 'City, ST')}
        {field('email', 'Email', 'you@example.com', 'email')}
        {field('phone', 'Phone', '555-555-0100', 'tel')}
      </div>
      <div className="row">
        <span className="faint small">{kept('This stays on your computer.', 'This stays private to your account.')} It only goes on the resume.</span>
        <span className="spacer" />
        <button className="btn primary" disabled={busy || !c.name.trim()}>
          That’s me
        </button>
      </div>
    </form>
  )
}

function SkillsPicker({ skills, ideas, busy, onSend }: { skills: string[]; ideas: string[]; busy: boolean; onSend: (s: string[]) => void }) {
  const all = useMemo(() => [...skills, ...ideas.filter((i) => !skills.includes(i))], [skills, ideas])
  const [picked, setPicked] = useState<string[]>(skills)
  const [extra, setExtra] = useState<string[]>([])
  const [typed, setTyped] = useState('')
  const toggle = (s: string) => setPicked((p) => (p.includes(s) ? p.filter((x) => x !== s) : [...p, s]))
  const add = () => {
    const items = typed.split(/\s*[,;·]\s*/).map((x) => x.trim()).filter(Boolean)
    setExtra((e) => [...e, ...items.filter((i) => !all.includes(i) && !e.includes(i))])
    setPicked((p) => [...p, ...items.filter((i) => !p.includes(i))])
    setTyped('')
  }
  return (
    <div className="rb-input rb-skills">
      <div className="rb-chips">
        {[...all, ...extra].map((s) => (
          <button key={s} className={`chip toggle ${picked.includes(s) ? 'on' : ''}`} onClick={() => toggle(s)} aria-pressed={picked.includes(s)}>
            {picked.includes(s) && <Icon name="check" size={13} />} {s}
          </button>
        ))}
        {all.length + extra.length === 0 && <span className="faint small">No skills yet. Add a few below.</span>}
      </div>
      {ideas.length > 0 && <p className="faint small">Unticked ones are guesses from what you told me. Tick them only if they’re true.</p>}
      <div className="rb-text">
        <input
          type="text"
          value={typed}
          placeholder="Add a skill, e.g. Microsoft Word, forklift, Spanish"
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              add()
            }
          }}
        />
        <button className="btn" onClick={add} disabled={!typed.trim()}>
          Add
        </button>
      </div>
      <div className="row">
        <span className="spacer" />
        <button className="btn primary" disabled={busy} onClick={() => onSend(picked)}>
          Done with skills
        </button>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- the call

const SILENCE_MS = 5000
const MID_THOUGHT_MS = 8000
const TRAILING = /\b(and|but|so|because|or|then|like|um+|uh+|er+|the|a|to|of|with)\W*$/i
const YES = /^\s*(yes|yeah|yep|yup|sure|correct|right|i do|i did|uh huh|still)\b/i
const NO = /^\s*(no|nope|nah|not really|i don'?t|i didn'?t|that'?s all|that'?s it|none)\b/i
const GOOD = /\b(good|great|perfect|love it|sounds good|looks good|fine|nice|that works|yes)\b/i

/** Which button a spoken answer means, if any. */
function spokenChoice(text: string, choices: string[]): string | null {
  if (!choices.length) return null
  if (YES.test(text)) return choices.find((c) => /^(yes|i still)/i.test(c)) ?? choices[0]
  if (NO.test(text)) return choices.find((c) => /^no/i.test(c)) ?? choices[1] ?? null
  const words = text.toLowerCase()
  return choices.find((c) => words.includes(c.toLowerCase().split(/[ ,]/)[0])) ?? null
}

function frogVoice(voices: SpeechSynthesisVoice[]): SpeechSynthesisVoice | null {
  const english = voices.filter((v) => v.lang.toLowerCase().startsWith('en'))
  const natural = english.filter((v) => /natural|neural|online/i.test(v.name))
  for (const pool of [natural.filter((v) => /en-gb/i.test(v.lang)), natural, english.filter((v) => /en-gb/i.test(v.lang)), english]) {
    const hit = pool.find((v) => /ryan|thomas|oliver|george|william|guy|davis|andrew/i.test(v.name))
    if (hit) return hit
  }
  return natural[0] ?? english[0] ?? null
}

/** Talk it through with Mossworth: he says each question out loud, listens, and the same answers fill in the page. */
function CallView({ draft, busy, onSend, onHangUp: onHangUpRef }: { draft: ResumeDraft; busy: boolean; onSend: (p: BuilderReply) => Promise<boolean>; onHangUp: () => void }) {
  const [phase, setPhase] = useState<'ringing' | 'live'>('ringing')
  const [mic, setMicState] = useState(false)
  const micOn = useRef(false)
  const setMic = (on: boolean | ((m: boolean) => boolean)) => {
    const next = typeof on === 'function' ? on(micOn.current) : on
    micOn.current = next
    setMicState(next)
  }
  const [level, setLevel] = useState(0)
  const [mood, setMood] = useState<FrogMood>('idle')
  const [caption, setCaption] = useState<{ text: string; word?: [number, number] } | null>(null)
  const [speaking, setSpeaking] = useState(false)
  const [heard, setHeard] = useState({ final: '', interim: '' })
  const [silenceLeft, setSilenceLeft] = useState<number | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([])
  const voice = useMemo(() => frogVoice(voices), [voices])
  const tile = useRef<HTMLDivElement>(null)
  const pulse = useRef(0)
  const talking = useRef(false)
  const sawWords = useRef(false)
  const cancelSpeech = useRef<(() => void) | null>(null)
  const listener = useRef<Listener | null>(null)
  const micStop = useRef<(() => void) | null>(null)
  const lastHeard = useRef(0)
  const spoken = useRef(0) // how many chat lines have been said out loud (or skipped)
  const queue = useRef<Promise<void>>(Promise.resolve())

  useEffect(() => {
    loadVoices().then(setVoices)
    prepareVoices()
  }, [])
  // The frog's mouth: word-timed pulses, or a gentle flap when the voice gives no timing.
  useEffect(() => {
    let raf = 0
    const loop = (t: number) => {
      pulse.current *= 0.84
      let m = 0
      if (talking.current) m = sawWords.current ? Math.min(1, pulse.current + 0.08 * Math.abs(Math.sin(t / 70))) : 0.3 + 0.35 * Math.abs(Math.sin(t / 95))
      tile.current?.style.setProperty('--mouth', m.toFixed(3))
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [])
  useEffect(() => {
    if (phase !== 'ringing') return
    return ringtone()
  }, [phase])
  useEffect(() => {
    return () => {
      cancelSpeech.current?.()
      listener.current?.abort()
      micStop.current?.()
      if (phaseNow.current === 'live') blip('leave')
    }
  }, [])
  const phaseNow = useRef(phase)
  phaseNow.current = phase

  const stopListening = () => {
    listener.current?.abort()
    listener.current = null
    setSilenceLeft(null)
  }
  const say = (text: string) =>
    new Promise<void>((resolve) => {
      stopListening()
      setSpeaking(true)
      setMood('talking')
      talking.current = true
      sawWords.current = false
      cancelSpeech.current = speak(text, { voice, rate: 0.96, pitch: 1.02, muted: !ttsSupported() && !naturalReady(), character: 'frog' }, {
        onSentence: (s) => setCaption({ text: s }),
        onWord: (s, i, len) => {
          sawWords.current = true
          pulse.current = 0.75 + Math.random() * 0.25
          setCaption({ text: s, word: [i, len] })
        },
        onEnd: () => {
          talking.current = false
          cancelSpeech.current = null
          setSpeaking(false)
          setMood('listening')
          window.setTimeout(() => setCaption(null), 700)
          resolve()
        },
      })
    })

  const kindNow = useRef(draft.input.kind)
  kindNow.current = draft.input.kind
  const startListening = () => {
    if (!micOn.current || listener.current || !['text', 'choices', 'summary'].includes(kindNow.current)) return
    setHeard({ final: '', interim: '' })
    lastHeard.current = Date.now()
    listener.current = listen({
      onText: (final, interim) => setHeard({ final, interim }),
      onActivity: () => {
        lastHeard.current = Date.now()
      },
      onError: (m) => {
        setNotice(m)
        setMic(false)
      },
    })
  }

  // Say every new line from Mossworth, in order; then listen.
  useEffect(() => {
    if (phase !== 'live') return
    const lines = draft.chat.slice(spoken.current)
    spoken.current = draft.chat.length
    const fresh = lines.filter((l) => l.who === 'frog').map((l) => l.text)
    if (!fresh.length) return
    queue.current = queue.current.then(async () => {
      for (const line of fresh) await say(line)
      if (draft.input.kind === 'contact' || draft.input.kind === 'skills') await say('I’ve put it on the screen for you.')
      startListening()
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft.chat.length, phase])

  // While writing, Mossworth scribbles.
  useEffect(() => {
    if (busy) {
      stopListening()
      setMood('writing')
    } else if (!speaking && phase === 'live') setMood('listening')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy])

  const submitHeard = async () => {
    const text = `${heard.final} ${heard.interim}`.trim()
    if (!text) return
    stopListening()
    const kind = draft.input.kind
    const choices = draft.input.choices ?? []
    if (kind === 'choices') {
      const choice = spokenChoice(text, choices)
      if (!choice) {
        await say('Sorry, I didn’t quite catch that. You can tap an answer too.')
        return startListening()
      }
      return onSend({ choice })
    }
    if (kind === 'summary' && draft.data.summary && GOOD.test(text) && text.split(/\s+/).length <= 6) return onSend({ choice: 'Looks good' })
    if (kind === 'text' && draft.input.skip && NO.test(text) && text.split(/\s+/).length <= 4) return onSend({ choice: draft.input.skip })
    if (kind === 'text' && choices.includes('I still work here') && /\bstill\b/i.test(text)) return onSend({ choice: 'I still work here', text })
    return onSend({ text })
  }

  // A pause ends the answer (with a visible countdown), like a real call.
  useEffect(() => {
    if (phase !== 'live' || !mic || !listener.current) return
    const id = window.setInterval(() => {
      const words = `${heard.final} ${heard.interim}`.trim().split(/\s+/).filter(Boolean).length
      const quiet = Date.now() - lastHeard.current
      const needed = draft.input.kind === 'choices' ? 1 : 2
      if (words >= needed && !heard.interim) {
        const left = (TRAILING.test(heard.final) ? MID_THOUGHT_MS : draft.input.kind === 'choices' ? 1600 : SILENCE_MS) - quiet
        setSilenceLeft(left < 2400 ? Math.max(0, left) : null)
        if (left <= 0) void submitHeard()
      } else setSilenceLeft(null)
    }, 200)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [heard, mic, phase, draft.input.kind])

  const answer = async (withMic: boolean) => {
    let talk = withMic
    if (withMic) {
      if (!sttSupported()) {
        setNotice('This browser can’t turn speech into text. Try Microsoft Edge or Google Chrome, or type your answers.')
        talk = false
      } else {
        const meter = await micLevel(setLevel)
        if (meter) micStop.current = meter.stop
        else {
          setNotice('Couldn’t use the microphone (blocked or missing). You can type instead.')
          talk = false
        }
      }
    }
    setMic(talk)
    blip('join')
    // Say the question he's waiting on (the last run of his lines), not the whole chat so far.
    let from = draft.chat.length
    while (from > 0 && draft.chat[from - 1].who === 'frog') from--
    spoken.current = Math.max(from, draft.chat.length - 2)
    window.setTimeout(() => setPhase('live'), 600)
  }
  useEffect(() => {
    if (phase === 'live' && mic && !speaking && !busy && !listener.current) startListening()
    if (!mic) stopListening()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mic])
  const toggleMic = async () => {
    if (mic) return setMic(false)
    if (!micStop.current) {
      const meter = await micLevel(setLevel)
      if (!meter) return setNotice('Couldn’t use the microphone. Check the browser’s permission icon in the address bar.')
      micStop.current = meter.stop
    }
    setMic(true)
  }

  if (phase === 'ringing') {
    return (
      <div className="rb-ring">
        <div className="ring-avatar-sm">
          <span className="ring-wave" />
          <FrogSprite size={110} mood="idle" />
        </div>
        <div className="rb-ring-text">
          <small>Calling…</small>
          <strong>{FROG_NAME}</strong>
          <span className="muted small">He’ll ask the questions out loud and write while you talk.</span>
        </div>
        <div className="row" style={{ justifyContent: 'center' }}>
          <button className="btn primary" onClick={() => answer(true)} disabled={!sttSupported()} title={sttSupported() ? 'Talk out loud' : 'This browser can’t transcribe speech'}>
            <Icon name="mic" size={16} /> Talk with my mic
          </button>
          <button className="btn" onClick={() => answer(false)}>
            Listen and type
          </button>
          <button className="btn ghost" onClick={onHangUpRef}>
            Not now
          </button>
        </div>
        <p className="faint small rb-ring-fine">
          Nothing is recorded. When you talk, your browser turns speech into text with its own speech service ({/edg\//i.test(navigator.userAgent) ? 'Microsoft' : 'Google'}).
        </p>
      </div>
    )
  }

  const voiceText = `${heard.final} ${heard.interim}`.trim()
  return (
    <div className="rb-call">
      <div ref={tile} className={`rb-tile ${speaking ? 'speaking' : ''}`}>
        <FrogScene mood={busy ? 'writing' : mood} />
        <div className="rb-tile-name">
          {speaking && <span className="tile-speaking" aria-hidden />} {FROG_NAME} <span className="muted">· resume scribe</span>
        </div>
        {busy && <div className="rb-tile-note">✍️ writing…</div>}
        {caption && (
          <div className="rb-caption" aria-live="polite">
            {caption.word ? (
              <span>
                {caption.text.slice(0, caption.word[0])}
                <mark>{caption.text.slice(caption.word[0], caption.word[0] + caption.word[1])}</mark>
                {caption.text.slice(caption.word[0] + caption.word[1])}
              </span>
            ) : (
              caption.text
            )}
          </div>
        )}
        <div className={`rb-self ${mic && level > 0.08 ? 'speaking' : ''}`}>
          <span>You</span>
          {mic ? (
            <span className="mic-meter" aria-label="Microphone level">
              {[0.15, 0.35, 0.6].map((t, i) => (
                <i key={i} style={{ transform: `scaleY(${level > t ? 1 : 0.3})` }} />
              ))}
            </span>
          ) : (
            <span className="muted">⌨️</span>
          )}
        </div>
      </div>
      {notice && (
        <div className="info-box small rb-notice">
          {notice}
          <button className="linkish" onClick={() => setNotice(null)}>
            OK
          </button>
        </div>
      )}
      <div className="rb-asked">{[...draft.chat].reverse().find((m) => m.who === 'frog')?.text}</div>
      <StepInput draft={draft} busy={busy} onSend={onSend} voiceText={voiceText} listening={!!listener.current && mic} silenceLeft={silenceLeft} />
      <div className="rb-call-controls">
        <button className={`btn sm ${mic ? '' : 'ghost'}`} onClick={() => void toggleMic()} aria-pressed={mic} disabled={!sttSupported()}>
          <Icon name="mic" size={15} /> {mic ? 'Mute' : micStop.current ? 'Unmute' : 'Talk instead of typing'}
        </button>
        {mic && voiceText && (
          <button className="btn sm primary" onClick={() => void submitHeard()} disabled={busy}>
            I’m done
          </button>
        )}
      </div>
    </div>
  )
}
