import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api, type InterviewGrade, type InterviewPrep, type JobDetail } from '../api'
import { confetti } from '../game/fx'
import { blip, listen, listVoices, loadVoices, micLevel, naturalReady, pickVoice, prepareVoices, ringtone, speak, sttSupported, ttsSupported, type Listener, type VoiceOption } from './speech'
import { DragonScene, type DragonMood } from './Dragon'
import './InterviewCall.css'
import { kept } from '../host'
import { Icon } from '../components/Icon'

type Who = 'dragon' | 'you'
type Line = { who: Who; text: string; at: number; kind?: 'question' | 'reaction' | 'answer' | 'followup' | 'chat'; q?: number }
type Result = { index: number; question: string; answer: string; grade: InterviewGrade | null; damage: number; pending?: boolean }
type Phase = 'ringing' | 'connecting' | 'live' | 'ended'
type Turn = 'dragon' | 'you' | 'thinking'
type Step =
  | { kind: 'hello' }
  | { kind: 'question'; slot: number }
  | { kind: 'followup'; slot: number; earlier: string; text: string }
  | { kind: 'your-questions'; round: number }
  | { kind: 'bye' }

const SILENCE_MS = 5000 // how long a pause counts as "finished answering"
const MID_THOUGHT_MS = 8000 // ...when the last words were mid-sentence ("and", "so", "um")
const TRAILING = /\b(and|but|so|because|or|then|like|um+|uh+|er+|the|a|to|of|with)\W*$/i
const FILLERS = ['Mm-hmm.', 'Okay.', 'Got it.', 'Right.', "Mm, let me jot that down.", 'Interesting.', 'Thanks.']
const NEXT = ['Okay, next one.', "Let's switch gears a little.", "Here's another one for you.", 'Next question.', 'Alright.']
const NO_MORE = /^(no|nope|nah|none|not really|i'?m good|i think that'?s (it|all)|that'?s (it|all)|no questions|nothing)\b/i
const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)]
const store = {
  get: (k: string, d: string) => {
    try {
      return localStorage.getItem(k) ?? d
    } catch {
      return d
    }
  },
  set: (k: string, v: string) => {
    try {
      localStorage.setItem(k, v)
    } catch {
      /* private mode */
    }
  },
}

/** A practice interview as a video call with the dragon. The boss battle's questions, asked out loud. */
export function InterviewCall({ job, prep, firstName, onClose, onPrep, onAgain }: { job: JobDetail; prep: InterviewPrep; firstName: string; onClose: () => void; onPrep: (p: InterviewPrep) => void; onAgain: () => void }) {
  const boss = prep.boss
  const [phase, setPhase] = useState<Phase>('ringing')
  const [turn, setTurn] = useState<Turn>('dragon')
  const [mood, setMood] = useState<DragonMood>('idle')
  const [lines, setLines] = useState<Line[]>([])
  const [results, setResults] = useState<Result[]>([])
  const [caption, setCaption] = useState<{ who: Who; text: string; word?: [number, number] } | null>(null)
  const [heard, setHeard] = useState({ final: '', interim: '' })
  const [typed, setTyped] = useState('')
  const [micOn, setMicOn] = useState(false)
  const [voiceMode, setVoiceMode] = useState(false)
  const [camOn, setCamOn] = useState(false)
  const [captionsOn, setCaptionsOn] = useState(true)
  const [sideOpen, setSideOpen] = useState(() => window.innerWidth > 1100)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [level, setLevel] = useState(0)
  const [hp, setHp] = useState({ hp: prep.hp, max: prep.hp_max })
  const [elapsed, setElapsed] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)
  const [silenceLeft, setSilenceLeft] = useState<number | null>(null)
  const [coachLive, setCoachLive] = useState(() => store.get('jq-call-coach', '0') === '1')
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([])
  const [voiceName, setVoiceName] = useState(() => store.get('jq-call-voice', ''))
  const [rate, setRate] = useState(() => Number(store.get('jq-call-rate', '0.98')))
  const [count, setCount] = useState(() => Number(store.get('jq-call-count', '5')))
  const [step, setStep] = useState<Step>({ kind: 'hello' })
  const [finished, setFinished] = useState<{ reward?: { xp_gained?: number } } | null>(null)

  const startedAt = useRef(0)
  const cancelSpeech = useRef<(() => void) | null>(null)
  const listener = useRef<Listener | null>(null)
  const micStop = useRef<(() => void) | null>(null)
  const camStream = useRef<MediaStream | null>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const tileRef = useRef<HTMLDivElement>(null)
  const pulse = useRef(0)
  const speaking = useRef(false)
  const sawWords = useRef(false)
  const lastHeard = useRef(0)
  const followUps = useRef(new Set<number>())
  const transcriptEnd = useRef<HTMLDivElement>(null)
  // The call runs as a chain of async steps; anything they read that can change lives in refs.
  const voiceRef = useRef(false)
  const micRef = useRef(false)
  const linesRef = useRef<Line[]>([])
  const resultsRef = useRef<Result[]>([])
  const speechCfg = useRef<{ voice: SpeechSynthesisVoice | null; rate: number }>({ voice: null, rate: 1 })
  const pending = useRef<Promise<void>[]>([])
  const stepRef = useRef<Step>({ kind: 'hello' })
  const ended = useRef(false) // once the call ends, nothing more is said or asked
  const inFlight = useRef<{ q: { index: number; question: string }; full: string } | null>(null) // an answer the dragon is still reacting to
  const [scoring, setScoring] = useState(false)

  // Questions for this call: the boss's set minus "any questions for us?" (the call has its own ending).
  const questions = useMemo(() => {
    const all = prep.questions.map((q, index) => ({ ...q, index })).filter((q) => !/questions? for (us|me)/i.test(q.question))
    const first = all.findIndex((q) => /tell me about yourself|walk me through/i.test(q.question))
    if (first > 0) all.unshift(...all.splice(first, 1))
    return count >= all.length ? all : all.slice(0, Math.max(1, count))
  }, [prep.questions, count])
  const voice = useMemo(() => pickVoice(voices, voiceName), [voices, voiceName])
  const voiceOptions: VoiceOption[] = useMemo(() => listVoices(voices), [voices])
  useEffect(() => {
    speechCfg.current = { voice, rate }
    voiceRef.current = voiceMode
    micRef.current = micOn
    linesRef.current = lines
  })
  const at = () => Math.round((Date.now() - startedAt.current) / 1000)
  const say = (who: Who, text: string, kind?: Line['kind'], q?: number) => setLines((l) => [...l, { who, text, at: at(), kind, q }])

  // ---------- the dragon's mouth: word-timed pulses, or a gentle flap when the voice gives no timing ----------
  useEffect(() => {
    let raf = 0
    const loop = (t: number) => {
      pulse.current *= 0.84
      let m = 0
      if (speaking.current) m = sawWords.current ? Math.min(1, pulse.current + 0.08 * Math.abs(Math.sin(t / 70))) : 0.3 + 0.35 * Math.abs(Math.sin(t / 95))
      tileRef.current?.style.setProperty('--mouth', m.toFixed(3))
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [])

  useEffect(() => {
    loadVoices().then(setVoices)
    prepareVoices()
  }, [])

  // Pause JobQuest's background AI work while the call is on (renewed each minute; it lapses on its own).
  useEffect(() => {
    if (phase === 'ended') {
      void api.interviewCallHold(0).catch(() => undefined)
      return
    }
    void api.interviewCallHold(120).catch(() => undefined)
    const id = window.setInterval(() => void api.interviewCallHold(90).catch(() => undefined), 45000)
    return () => window.clearInterval(id)
  }, [phase])
  useEffect(() => {
    return () => void api.interviewCallHold(0).catch(() => undefined)
  }, [])

  // Ringtone while ringing.
  useEffect(() => {
    if (phase !== 'ringing') return
    return ringtone()
  }, [phase])

  // Call timer.
  useEffect(() => {
    if (phase !== 'live') return
    const id = window.setInterval(() => setElapsed(at()), 1000)
    return () => window.clearInterval(id)
  }, [phase])

  useEffect(() => {
    transcriptEnd.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [lines, sideOpen])

  // Clean everything up when the call screen closes.
  useEffect(() => {
    return () => {
      cancelSpeech.current?.()
      listener.current?.abort()
      micStop.current?.()
      camStream.current?.getTracks().forEach((t) => t.stop())
    }
  }, [])

  // ---------- speaking ----------
  const dragonSays = (text: string, kind: Line['kind'], q?: number, mood: DragonMood = 'talking') =>
      new Promise<void>((resolve) => {
        if (ended.current) return resolve()
        stopListening()
        setTurn('dragon')
        setMood(mood)
        say('dragon', text, kind, q)
        speaking.current = true
        sawWords.current = false
        const { voice, rate } = speechCfg.current
        cancelSpeech.current = speak(text, { voice, rate, pitch: 0.92, muted: !ttsSupported() && !naturalReady(), character: 'dragon' }, {
          onSentence: (s) => setCaption({ who: 'dragon', text: s }),
          onWord: (s, i, len) => {
            sawWords.current = true
            pulse.current = 0.75 + Math.random() * 0.25
            setCaption({ who: 'dragon', text: s, word: [i, len] })
          },
          onEnd: () => {
            speaking.current = false
            cancelSpeech.current = null
            window.setTimeout(() => setCaption((c) => (c?.who === 'dragon' ? null : c)), 600)
            resolve()
          },
        })
      })

  // ---------- listening ----------
  const stopListening = () => {
    listener.current?.abort()
    listener.current = null
    setSilenceLeft(null)
  }

  const yourTurn = () => {
    if (ended.current) return
    setTurn('you')
    setMood('listening')
    setHeard({ final: '', interim: '' })
    setTyped('')
    lastHeard.current = Date.now()
    if (voiceRef.current && micRef.current) {
      listener.current = listen({
        onText: (final, interim) => {
          setHeard({ final, interim })
          setCaption({ who: 'you', text: `${final} ${interim}`.trim() })
        },
        onActivity: () => {
          lastHeard.current = Date.now()
        },
        onError: (m) => {
          setNotice(m)
          micRef.current = false
          setMicOn(false)
        },
      })
    }
  }

  // Auto-finish a spoken answer after a pause (with a visible countdown).
  useEffect(() => {
    if (turn !== 'you' || !voiceMode || !micOn) return
    const id = window.setInterval(() => {
      const words = `${heard.final} ${heard.interim}`.trim().split(/\s+/).filter(Boolean).length
      const quiet = Date.now() - lastHeard.current
      if (words >= 3 && !heard.interim && !typed.trim()) {
        const left = (TRAILING.test(heard.final) ? MID_THOUGHT_MS : SILENCE_MS) - quiet
        setSilenceLeft(left < 2400 ? Math.max(0, left) : null)
        if (left <= 0) submit()
      } else setSilenceLeft(null)
    }, 200)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turn, heard, typed, voiceMode, micOn])

  // ---------- the script ----------
  const runStep = async (s: Step) => {
      if (ended.current) return
      stepRef.current = s
      setStep(s)
      if (s.kind === 'hello') {
        await dragonSays(`Hi ${firstName || 'there'}! Thanks for jumping on the call. I'm ${boss.name}, and I'm hiring for the ${job.title} role at ${job.company}. Can you hear me all right?`, 'chat', undefined, 'asking')
        yourTurn()
      } else if (s.kind === 'question') {
        const q = questions[s.slot]
        await dragonSays(q.question, 'question', q.index, 'asking')
        yourTurn()
      } else if (s.kind === 'followup') {
        await dragonSays(s.text, 'followup', questions[s.slot].index, 'asking')
        yourTurn()
      } else if (s.kind === 'your-questions') {
        await dragonSays(
          s.round === 0 ? "That's everything on my list. Now it's your turn: what questions do you have for me?" : 'Anything else you’d like to ask?',
          'chat',
          undefined,
          'asking',
        )
        yourTurn()
      } else {
        await dragonSays(`Thanks so much, ${firstName || 'friend'}. I really enjoyed this. We'll be in touch soon. Take care!`, 'chat', undefined, 'happy')
        endCall()
      }
  }

  /** Record a result in both the ref (read when the call ends) and state (rendered). */
  const putResult = (r: Result) => {
    resultsRef.current = upsert(resultsRef.current, r)
    setResults(resultsRef.current)
  }

  /** Grade an answer in the background; the conversation doesn't wait for it. */
  const gradeLater = (q: { index: number; question: string }, full: string) => {
    if (full.trim().length < 20) {
      putResult({ index: q.index, question: q.question, answer: full, grade: null, damage: 0 })
      return
    }
    putResult({ index: q.index, question: q.question, answer: full, grade: null, damage: 0, pending: true })
    const job_id = job.id
    const task = api
      .answerInterview(job_id, q.index, full, voiceRef.current)
      .then((r) => {
        setHp({ hp: r.prep.hp, max: r.prep.hp_max })
        onPrep(r.prep)
        putResult({ index: q.index, question: q.question, answer: full, grade: r.grade, damage: r.damage })
        setLines((l) => withCoach(l, q.index, r.grade))
        if (r.defeated_now) {
          confetti()
          setNotice(`🏆 ${boss.name} is defeated! Every question practiced. Finish the call in style.`)
        }
      })
      .catch(() => putResult({ index: q.index, question: q.question, answer: full, grade: null, damage: 0 }))
    pending.current.push(task)
  }

  const submit = async (skip = false) => {
    if (turn !== 'you') return
    const answer = skip ? '' : (typed.trim() || `${heard.final} ${heard.interim}`.trim())
    if (!skip && !answer) {
      setNotice(voiceMode && micOn ? "I didn't catch anything yet. Speak up, or type your answer below." : 'Type your answer first, or press Skip.')
      return
    }
    stopListening()
    setCaption(null)
    setNotice(null)
    if (answer) say('you', answer, 'answer')
    setTurn('thinking')
    const s = step

    if (s.kind === 'hello') {
      await dragonSays(`Wonderful. I've got ${questions.length} question${questions.length === 1 ? '' : 's'} for you, and we'll leave time for yours at the end. Let's dive in.`, 'chat', undefined, 'happy')
      return runStep({ kind: 'question', slot: 0 })
    }
    if (s.kind === 'your-questions') {
      if (!answer || NO_MORE.test(answer) || s.round >= 2) return runStep({ kind: 'bye' })
      setMood('thinking')
      let reply = "Great question. That's one to dig into with the recruiter; I don't have the details in front of me."
      try {
        reply = (await api.interviewCallAsk(job.id, answer)).answer || reply
      } catch {
        /* keep the polite fallback */
      }
      await dragonSays(reply, 'reaction', undefined, 'talking')
      return runStep({ kind: 'your-questions', round: s.round + 1 })
    }
    if (s.kind === 'bye') return

    const slot = s.slot
    const q = questions[slot]
    if (skip) {
      putResult({ index: q.index, question: q.question, answer: s.kind === 'followup' ? s.earlier : '', grade: null, damage: 0 })
      if (s.kind === 'followup') gradeLater(q, s.earlier)
      await dragonSays('No problem, we can come back to that one another time.', 'reaction', q.index)
      return nextAfter(slot)
    }
    const earlier = s.kind === 'followup' ? s.earlier : ''
    const full = earlier ? `${earlier}\n\n(Follow-up) ${answer}` : answer
    const allow = s.kind === 'question' && !followUps.current.has(slot)
    inFlight.current = { q, full } // if they hang up before the dragon reacts, this still gets graded
    // A short "taking notes" beat covers the moment the AI needs to react.
    const filler = dragonSays(pick(FILLERS), 'chat', undefined, 'thinking').then(() => {
      setMood('thinking')
      setTurn('thinking')
    })
    let reaction = 'Thanks, that helps.'
    let follow = ''
    try {
      const r = await api.interviewCallReact(job.id, q.index, answer, earlier, allow)
      reaction = r.reaction || reaction
      follow = allow ? r.follow_up : ''
    } catch (e) {
      const msg = (e as Error).message
      setNotice(/set up an ai/i.test(msg) ? 'No AI is set up, so the dragon can listen but not respond to what you say or grade it. Set one up in Settings.' : `The dragon lost its train of thought (${msg}). Carrying on.`)
    }
    await filler
    if (ended.current) return // the call ended mid-reaction; endCall graded the answer
    inFlight.current = null
    if (follow) {
      // Grade once the follow-up is answered, so both parts count together.
      followUps.current.add(slot)
      await dragonSays(reaction, 'reaction', q.index, 'talking')
      return runStep({ kind: 'followup', slot, earlier: answer, text: follow })
    }
    gradeLater(q, full)
    await dragonSays(reaction, 'reaction', q.index, /great|love|impress|excellent|fantastic|nice/i.test(reaction) ? 'happy' : 'talking')
    return nextAfter(slot)
  }

  const nextAfter = async (slot: number) => {
    if (slot + 1 < questions.length) {
      await dragonSays(pick(NEXT), 'chat', undefined, 'talking')
      return runStep({ kind: 'question', slot: slot + 1 })
    }
    return runStep({ kind: 'your-questions', round: 0 })
  }

  const repeat = async () => {
    if (turn !== 'you') return
    const s = step
    if (s.kind === 'question') await runStep(s)
    else if (s.kind === 'followup') await runStep(s)
  }

  // ---------- call lifecycle ----------
  const answer = async (withVoice: boolean) => {
    setPhase('connecting')
    let talk = withVoice
    if (withVoice) {
      if (!sttSupported()) {
        setNotice("This browser can't transcribe speech. Try Microsoft Edge or Google Chrome, or type your answers.")
        talk = false
      } else {
        const meter = await micLevel(setLevel)
        if (meter) micStop.current = meter.stop
        else {
          setNotice("Couldn't use the microphone (blocked or missing). You can type your answers instead.")
          talk = false
        }
      }
    }
    voiceRef.current = micRef.current = talk
    setVoiceMode(talk)
    setMicOn(talk)
    blip('join')
    startedAt.current = Date.now()
    window.setTimeout(() => {
      setPhase('live')
      void runStep({ kind: 'hello' })
    }, 900)
  }

  const endCall = async () => {
    if (ended.current) return
    ended.current = true
    // An answer the dragon was still reacting to, or one waiting on a follow-up, still counts.
    const s = stepRef.current
    if (inFlight.current) gradeLater(inFlight.current.q, inFlight.current.full)
    else if (s.kind === 'followup') gradeLater(questions[s.slot], s.earlier)
    inFlight.current = null
    cancelSpeech.current?.()
    stopListening()
    micStop.current?.()
    micStop.current = null
    camStream.current?.getTracks().forEach((t) => t.stop())
    camStream.current = null
    setCamOn(false)
    blip('leave')
    setPhase('ended')
    setTurn('dragon')
    setMood('idle')
    // Wait (a while) for answers still being graded, so the summary and the saved call are complete.
    if (pending.current.length) {
      setScoring(true)
      await Promise.race([Promise.allSettled(pending.current), new Promise((r) => window.setTimeout(r, 150000))])
      setScoring(false)
    }
    try {
      const res = await api.interviewCallFinish(job.id, {
        mode: voiceRef.current ? 'voice' : 'text',
        seconds: at(),
        transcript: linesRef.current.map((l) => ({ who: l.who, text: l.text, at: l.at })),
        results: resultsRef.current.map((r) => ({ index: r.index, question: r.question, score: r.grade?.score ?? null })),
      })
      onPrep(res.prep)
      setFinished(res)
    } catch {
      setFinished({})
    }
  }

  const toggleMic = async () => {
    if (!voiceMode) {
      // switching from typing to talking mid-call
      if (!sttSupported()) return setNotice("This browser can't transcribe speech. Try Edge or Chrome.")
      const meter = await micLevel(setLevel)
      if (!meter) return setNotice("Couldn't use the microphone. Check the browser's permission icon.")
      micStop.current = meter.stop
      voiceRef.current = micRef.current = true
      setVoiceMode(true)
      setMicOn(true)
      return
    }
    micRef.current = !micOn
    if (micOn) stopListening()
    setMicOn(!micOn)
  }
  // Resume listening when the mic is unmuted during your turn.
  useEffect(() => {
    if (turn === 'you' && voiceMode && micOn && !listener.current) yourTurn()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [micOn])

  const toggleCam = async () => {
    if (camOn) {
      camStream.current?.getTracks().forEach((t) => t.stop())
      camStream.current = null
      setCamOn(false)
      return
    }
    try {
      camStream.current = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 400 } })
      setCamOn(true)
    } catch {
      setNotice("Couldn't open the camera. It's optional: the dragon can't see you anyway.")
    }
  }
  useEffect(() => {
    if (videoRef.current && camStream.current) videoRef.current.srcObject = camStream.current
  }, [camOn])

  // Keyboard: space/enter ends your answer when you're not typing; Esc closes panels.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.tagName === 'TEXTAREA'
      if (e.key === 'Enter' && typing && !e.shiftKey && turn === 'you') {
        e.preventDefault()
        void submit()
      } else if (e.key === ' ' && !typing && turn === 'you' && phase === 'live') {
        e.preventDefault()
        void submit()
      } else if (e.key === 'Escape') setSettingsOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const progress = step.kind === 'question' || step.kind === 'followup' ? `Question ${step.slot + 1} of ${questions.length}` : step.kind === 'your-questions' ? 'Your questions' : step.kind === 'hello' ? 'Getting started' : 'Wrapping up'
  const hpPct = hp.max ? (hp.hp / hp.max) * 100 : 0

  // ---------- render ----------
  // Rendered at the top of the page (a portal), so no transformed panel underneath can box it in.
  const top = (node: React.ReactNode) => createPortal(node, document.body)

  if (phase === 'ringing') {
    return top(
      <div className="call call-ringing" role="dialog" aria-label="Incoming interview call">
        <div className="ring-card">
          <div className="ring-avatar">
            <span className="ring-wave" />
            <span className="ring-wave two" />
            <div className="ring-face">
              <DragonScene mood="idle" name={boss.name} />
            </div>
          </div>
          <div className="ring-text">
            <div className="ring-label">Incoming video call…</div>
            <div className="ring-name">{boss.name}</div>
            <div className="ring-sub">
              Interview · {job.title} at {job.company}
            </div>
          </div>
          <div className="ring-actions">
            <button className="ring-btn decline" onClick={onClose} aria-label="Decline">
              <span>
                <Icon name="phone" size={26} />
              </span>
              <small>Decline</small>
            </button>
            <button className="ring-btn accept" onClick={() => answer(true)} disabled={!sttSupported()} title={sttSupported() ? 'Talk out loud' : "This browser can't transcribe speech"}>
              <span>
                <Icon name="mic" size={26} />
              </span>
              <small>Answer with mic</small>
            </button>
            <button className="ring-btn type" onClick={() => answer(false)}>
              <span>
                <Icon name="keyboard" size={26} />
              </span>
              <small>Answer by typing</small>
            </button>
          </div>
          <div className="ring-fine">
            Practice call · nothing is recorded. When you talk, your browser turns speech into text using its own speech service ({/edg\//i.test(navigator.userAgent) ? 'Microsoft' : 'Google'}). Prefer not to? Answer by typing.
          </div>
        </div>
      </div>,
    )
  }

  if (phase === 'ended') {
    return top(<CallSummary boss={boss.name} job={job} lines={lines} results={results} seconds={elapsed || at()} hp={hp} finished={finished} scoring={scoring} onAgain={onAgain} onClose={onClose} />)
  }

  return top(
    <div className={`call ${sideOpen ? 'with-side' : ''}`} role="dialog" aria-label={`Interview call with ${boss.name}`}>
      <header className="call-top">
        <span className="call-dot" />
        <strong className="call-title">
          {job.title} · {job.company}
        </strong>
        <span className="call-time">{fmt(elapsed)}</span>
        <span className="call-tag">Practice call · not recorded</span>
        <span className="call-spacer" />
        <span className="call-progress">{progress}</span>
        <div className="call-hp" title={`Boss HP ${hp.hp} / ${hp.max}`}>
          <span>🐉 HP</span>
          <div className="call-hp-bar">
            <div style={{ width: `${hpPct}%` }} />
          </div>
        </div>
      </header>

      <div className="call-body">
        <div className="call-stage">
          <div ref={tileRef} className={`call-tile dragon ${turn === 'dragon' ? 'speaking' : ''} ${phase === 'connecting' ? 'connecting' : ''}`}>
            <DragonScene mood={phase === 'connecting' ? 'idle' : mood} name={boss.name} />
            {phase === 'connecting' && <div className="call-connecting">Connecting…</div>}
            <div className="tile-name">
              {turn === 'dragon' && <span className="tile-speaking" aria-hidden />}
              {boss.name} <span className="tile-role">· Hiring manager</span>
            </div>
            {turn === 'thinking' && <div className="tile-thinking">✍️ taking notes…</div>}
            {captionsOn && caption && (
              <div className={`call-caption ${caption.who}`} aria-live="polite">
                <b>{caption.who === 'dragon' ? boss.name.replace(/^The /, '') : 'You'}:</b> <CaptionText caption={caption} />
              </div>
            )}
          </div>

          <div className={`call-tile self ${turn === 'you' && micOn && level > 0.08 ? 'speaking' : ''}`}>
            {camOn ? (
              <video ref={videoRef} autoPlay muted playsInline className="self-video" />
            ) : (
              <div className="self-avatar">
                <span>{(firstName || 'Y').slice(0, 1).toUpperCase()}</span>
              </div>
            )}
            <div className="tile-name">
              {voiceMode ? (micOn ? <MicMeter level={level} /> : <span className="muted-mark">🔇</span>) : <span>⌨️</span>} {firstName || 'You'}
            </div>
          </div>
        </div>

        {sideOpen && (
          <aside className="call-side" aria-label="Transcript">
            <div className="side-head">
              <strong>Transcript</strong>
              <label className="side-coach">
                <input
                  type="checkbox"
                  checked={coachLive}
                  onChange={(e) => {
                    setCoachLive(e.target.checked)
                    store.set('jq-call-coach', e.target.checked ? '1' : '0')
                  }}
                />{' '}
                Show coaching now
              </label>
            </div>
            <div className="side-lines">
              {lines.map((l, i) => (
                <div key={i} className={`side-line ${l.who} ${l.kind ?? ''}`}>
                  <div className="side-meta">
                    <b>{l.who === 'dragon' ? boss.name : 'You'}</b> <span>{fmt(l.at)}</span>
                  </div>
                  <div>{l.text}</div>
                  {coachLive && (l as Line & { coach?: InterviewGrade }).coach && <CoachNote grade={(l as Line & { coach?: InterviewGrade }).coach!} />}
                </div>
              ))}
              <div ref={transcriptEnd} />
            </div>
          </aside>
        )}
      </div>

      <div className={`call-answer ${turn}`}>
        {notice && (
          <div className="call-notice" role="status">
            {notice}
            <button onClick={() => setNotice(null)} aria-label="Dismiss">
              ✕
            </button>
          </div>
        )}
        {turn === 'you' ? (
          <>
            <AskedNow step={step} questions={questions} boss={boss.name} />
            <div className="answer-status">
              {voiceMode && micOn ? (
                <>
                  <span className="listen-dot" /> Your turn: answer out loud{silenceLeft != null ? <em> · sending in {Math.ceil(silenceLeft / 1000)}…</em> : <em> · or type below</em>}
                </>
              ) : (
                <>⌨️ Your turn: type your answer (Enter to send, Shift+Enter for a new line)</>
              )}
            </div>
            <div className="answer-row">
              <textarea
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                rows={2}
                placeholder={voiceMode && micOn ? (heard.final || heard.interim ? `${heard.final} ${heard.interim}` : 'Listening… (or type here)') : 'Type your answer…'}
                aria-label="Your answer"
              />
              <div className="answer-btns">
                <button className="call-btn primary" onClick={() => submit()}>
                  {voiceMode && micOn && !typed.trim() ? "I'm done" : 'Send'}
                </button>
                <div className="answer-mini">
                  {(step.kind === 'question' || step.kind === 'followup') && (
                    <>
                      <button className="call-btn ghost" onClick={repeat} title="Ask the question again">
                        🔁 Repeat
                      </button>
                      <button className="call-btn ghost" onClick={() => submit(true)} title="Skip this question">
                        ⏭ Skip
                      </button>
                    </>
                  )}
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="answer-status dim">{turn === 'thinking' ? '✍️ The dragon is thinking about your answer…' : phase === 'connecting' ? 'Connecting…' : `🐉 ${boss.name} is speaking…`}</div>
        )}
      </div>

      <footer className="call-controls">
        <CtrlButton on={voiceMode && micOn} onClick={toggleMic} icon={voiceMode && micOn ? '🎙️' : '🔇'} label={voiceMode ? (micOn ? 'Mute' : 'Unmute') : 'Use mic'} />
        <CtrlButton on={camOn} onClick={toggleCam} icon={camOn ? '📷' : '🚫'} label={camOn ? 'Stop video' : 'Start video'} />
        <CtrlButton on={captionsOn} onClick={() => setCaptionsOn(!captionsOn)} icon="CC" label="Captions" />
        <CtrlButton on={sideOpen} onClick={() => setSideOpen(!sideOpen)} icon="📝" label="Transcript" />
        <div className="ctrl-wrap">
          <CtrlButton on={settingsOpen} onClick={() => setSettingsOpen(!settingsOpen)} icon="⚙️" label="Settings" />
          {settingsOpen && (
            <div className="call-settings" role="dialog" aria-label="Call settings">
              {naturalReady() ? (
                <div className="settings-fine">{kept('The dragon speaks with a natural voice made on this computer. Change it in Settings → Voices.', 'The dragon speaks with a natural voice made by JobQuest itself.')}</div>
              ) : (
              <label>
                Dragon's voice
                <select
                  value={voice?.name ?? ''}
                  onChange={(e) => {
                    setVoiceName(e.target.value)
                    store.set('jq-call-voice', e.target.value)
                  }}
                >
                  {voiceOptions.map((v) => (
                    <option key={v.name} value={v.name}>
                      {v.natural ? '★ ' : ''}
                      {v.name.replace(/^Microsoft /, '').replace(/ Online \(Natural\)/, ' (natural)')} · {v.lang}
                    </option>
                  ))}
                </select>
              </label>
              )}
              <label>
                Speaking speed <b>{rate.toFixed(2)}×</b>
                <input
                  type="range"
                  min={0.7}
                  max={1.3}
                  step={0.05}
                  value={rate}
                  onChange={(e) => {
                    setRate(Number(e.target.value))
                    store.set('jq-call-rate', e.target.value)
                  }}
                />
              </label>
              <label>
                Questions per call
                <select
                  value={count}
                  onChange={(e) => {
                    setCount(Number(e.target.value))
                    store.set('jq-call-count', e.target.value)
                  }}
                >
                  <option value={3}>3 (quick)</option>
                  <option value={5}>5 (standard)</option>
                  <option value={99}>All of them</option>
                </select>
              </label>
              {!naturalReady() && <div className="settings-fine">★ = natural-sounding voices. Edge has the best ones built in.</div>}
            </div>
          )}
        </div>
        <button className="call-leave" onClick={endCall}>
          Leave
        </button>
      </footer>
    </div>,
  )
}

function upsert(rs: Result[], r: Result) {
  return [...rs.filter((x) => x.index !== r.index), r].sort((a, b) => a.index - b.index)
}

function withCoach(lines: Line[], q: number, grade: InterviewGrade): Line[] {
  // attach the coaching to the candidate's most recent answer for that question
  const copy = [...lines]
  for (let i = copy.length - 1; i >= 0; i--) {
    if (copy[i].who === 'you' && copy[i].kind === 'answer') {
      copy[i] = { ...copy[i], q, coach: grade } as Line & { coach: InterviewGrade }
      break
    }
  }
  return copy
}

function fmt(s: number) {
  const m = Math.floor(s / 60)
  return `${m}:${String(s % 60).padStart(2, '0')}`
}

function CaptionText({ caption }: { caption: { text: string; word?: [number, number] } }) {
  if (!caption.word) return <span>{caption.text}</span>
  const [i, len] = caption.word
  return (
    <span>
      {caption.text.slice(0, i)}
      <mark>{caption.text.slice(i, i + len)}</mark>
      {caption.text.slice(i + len)}
    </span>
  )
}

function MicMeter({ level }: { level: number }) {
  return (
    <span className="mic-meter" aria-label="Microphone level">
      {[0.15, 0.35, 0.6].map((t, i) => (
        <i key={i} style={{ transform: `scaleY(${level > t ? 1 : 0.3})` }} />
      ))}
    </span>
  )
}

function CtrlButton({ on, onClick, icon, label }: { on: boolean; onClick: () => void; icon: string; label: string }) {
  return (
    <button className={`ctrl ${on ? 'on' : 'off'}`} onClick={onClick} aria-pressed={on} title={label}>
      <span className="ctrl-icon">{icon}</span>
      <span className="ctrl-label">{label}</span>
    </button>
  )
}

function CoachNote({ grade }: { grade: InterviewGrade }) {
  return (
    <div className="coach-note">
      <span className={`coach-score s${Math.floor(grade.score / 25)}`}>{grade.score}</span> {grade.verdict}
    </div>
  )
}

function CallSummary({ boss, job, lines, results, seconds, hp, finished, scoring, onAgain, onClose }: {
  boss: string
  job: JobDetail
  lines: Line[]
  results: Result[]
  seconds: number
  hp: { hp: number; max: number }
  finished: { reward?: { xp_gained?: number } } | null
  scoring: boolean
  onAgain: () => void
  onClose: () => void
}) {
  const graded = results.filter((r) => r.grade)
  const avg = graded.length ? Math.round(graded.reduce((a, r) => a + (r.grade?.score ?? 0), 0) / graded.length) : null
  const [open, setOpen] = useState<number | null>(graded[0]?.index ?? null)
  const download = () => {
    const text = [`Practice interview: ${job.title} at ${job.company}`, `Interviewer: ${boss}`, `Length: ${fmt(seconds)}`, '', ...lines.map((l) => `[${fmt(l.at)}] ${l.who === 'dragon' ? boss : 'You'}: ${l.text}`)].join('\n')
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `Interview practice - ${job.company} - ${job.title}.txt`.replace(/[<>:"/\\|?*]/g, '')
    a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <div className="call call-summary" role="dialog" aria-label="Call summary">
      <div className="sum-card">
        <div className="sum-head">
          <div className="sum-face">
            <DragonScene mood="happy" name={boss} />
          </div>
          <div>
            <div className="sum-label">Call ended · {fmt(seconds)}</div>
            <h2>{avg == null ? 'Thanks for practicing!' : avg >= 80 ? 'That went really well.' : avg >= 65 ? 'Solid interview!' : 'Good practice. Every rep counts.'}</h2>
            <div className="sum-stats">
              {avg != null && (
                <span>
                  Average answer <b>{avg}</b>
                </span>
              )}
              <span>
                Answered <b>{results.filter((r) => r.answer).length}</b> of {results.length || '…'}
              </span>
              <span>
                🐉 HP <b>{hp.hp}</b> / {hp.max}
              </span>
              {finished?.reward?.xp_gained ? (
                <span className="sum-xp">
                  +{finished.reward.xp_gained} XP
                </span>
              ) : null}
            </div>
          </div>
        </div>

        {scoring && (
          <div className="sum-scoring">
            <span className="sum-spinner" /> The dragon is writing up feedback on your answers…
          </div>
        )}
        <div className="sum-list">
          {results.map((r) => (
            <div key={r.index} className={`sum-q ${open === r.index ? 'open' : ''}`}>
              <button className="sum-q-head" onClick={() => setOpen(open === r.index ? null : r.index)}>
                <span className={`coach-score s${r.grade ? Math.floor(r.grade.score / 25) : 'x'}`}>{r.grade ? r.grade.score : r.pending ? '…' : r.answer ? '–' : 'skip'}</span>
                <span className="sum-q-text">{r.question}</span>
                <span aria-hidden>{open === r.index ? '▾' : '▸'}</span>
              </button>
              {open === r.index && (
                <div className="sum-q-body">
                  {r.answer && (
                    <>
                      <h4>What you said</h4>
                      <p className="sum-answer">{r.answer}</p>
                    </>
                  )}
                  {r.grade && (
                    <>
                      <p>{r.grade.verdict}</p>
                      {r.grade.strengths.length > 0 && (
                        <>
                          <h4>What worked</h4>
                          <ul>
                            {r.grade.strengths.map((x, i) => (
                              <li key={i}>{x}</li>
                            ))}
                          </ul>
                        </>
                      )}
                      {r.grade.improve.length > 0 && (
                        <>
                          <h4>Try next time</h4>
                          <ul>
                            {r.grade.improve.map((x, i) => (
                              <li key={i}>{x}</li>
                            ))}
                          </ul>
                        </>
                      )}
                      {r.grade.stronger_answer && (
                        <>
                          <h4>A stronger version (your facts, tightened)</h4>
                          <p className="sum-stronger">{r.grade.stronger_answer}</p>
                        </>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
          {!results.length && <p className="sum-empty">You left before the first question. Call back any time.</p>}
        </div>

        <div className="sum-actions">
          <button className="call-btn ghost" onClick={download}>
            📄 Download transcript
          </button>
          <span className="call-spacer" />
          <button className="call-btn ghost" onClick={onAgain}>
            📞 Call again
          </button>
          <button className="call-btn primary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>
  )
}

/** What the dragon just asked, kept in view while it's your turn (captions fade, and a phone hides the transcript). */
function AskedNow({ step, questions, boss }: { step: Step; questions: { question: string }[]; boss: string }) {
  let tag = ''
  let text = ''
  if (step.kind === 'question') {
    tag = `Question ${step.slot + 1} of ${questions.length}`
    text = questions[step.slot]?.question ?? ''
  } else if (step.kind === 'followup') {
    tag = 'Follow-up'
    text = step.text
  } else if (step.kind === 'your-questions') {
    tag = 'Your turn to ask'
    text = `Anything you'd like to ask ${boss}?`
  }
  if (!text) return null
  return (
    <div className="answer-asked">
      <span className="answer-asked-tag">{tag}</span> {text}
    </div>
  )
}
