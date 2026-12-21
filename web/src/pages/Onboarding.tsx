import { useEffect, useRef, useState } from 'react'
import { PowerIntro } from '../components/Power'
import { api, type Preferences, type Profile } from '../api'
import { ResumeBuilder } from '../builder/ResumeBuilder'
import { FrogSprite } from '../builder/Frog'
import { AIWizard } from '../components/wizard/AIWizard'
import { CharacterSheet } from '../components/CharacterSheet'
import { PreferencesForm } from '../components/PreferencesForm'
import { useServerEvents } from '../events'
import { ScoutSprite } from '../components/Scout'
import { WizardSprite } from '../components/Wizard'
import { isGuest, kept, useMe } from '../host'
import './Onboarding.css'

type Step = 'welcome' | 'ai' | 'resume' | 'analyzing' | 'reveal' | 'prefs'

const LOADING_LINES = [
  'Reading between the lines of your resume…',
  'Rolling for Technical Mastery…',
  'Appraising your equipment and perks…',
  'Consulting the guild about suitable quests…',
  'Polishing your character sheet…',
]

export function Onboarding({ profile, onDone }: { profile: Profile; onDone: () => void }) {
  const guest = isGuest(useMe()) // on a shared JobQuest the AI is the owner's: no AI step
  const [step, setStep] = useState<Step>(() => {
    if (profile.analysis_status === 'running') return 'analyzing'
    if (profile.analysis_status === 'done') return profile.preferences ? 'reveal' : 'reveal'
    return 'welcome'
  })
  const [current, setCurrent] = useState<Profile>(profile)
  const [prefs, setPrefs] = useState<Preferences | null>(null)

  const refresh = async () => {
    const p = await api.profile()
    setCurrent(p)
    return p
  }

  useServerEvents((e) => {
    if (e.type === 'profile') refresh()
  })

  useEffect(() => {
    // Block body on purpose: newer browsers return a Promise from scrollTo, and an effect's
    // return value is treated as its cleanup function. Returning that Promise crashes React.
    window.scrollTo(0, 0)
  }, [step])

  useEffect(() => {
    if (step !== 'analyzing') return
    // Polling backup in case an event is missed.
    const t = setInterval(async () => {
      const p = await refresh()
      if (p.analysis_status !== 'running') clearInterval(t)
    }, 4000)
    return () => clearInterval(t)
  }, [step])

  useEffect(() => {
    if (step === 'analyzing' && current.analysis_status === 'done') setStep('reveal')
  }, [step, current.analysis_status])

  useEffect(() => {
    if (step === 'prefs' && !prefs) {
      if (current.preferences) setPrefs(current.preferences)
      else api.preferenceDefaults().then(setPrefs)
    }
  }, [step, prefs, current.preferences])

  return (
    <div className="onboard">
      <Steps step={step} skipAi={guest} />
      {step === 'welcome' && (
        <section className="onboard-card hero">
          <div className="onboard-party" aria-hidden="true">
            <WizardSprite size={84} mood="happy" />
            <ScoutSprite size={76} mood="happy" />
            <FrogSprite size={68} mood="idle" />
          </div>
          <h1>Welcome, adventurer.</h1>
          <p className="muted" style={{ maxWidth: 560 }}>
            Job hunting is a grind. JobQuest does the grinding for you. It reads your resume, builds your character sheet, then
            quietly scouts the job boards {kept('from your system tray', 'even while this page is closed')}. Each posting gets checked for fit and for
            legitimacy, and you only hear about the good ones.
          </p>
          <p className="muted small" style={{ maxWidth: 560 }}>
            {kept('Everything stays on this computer. Your resume is only sent to an AI provider you choose.', 'Your resume and everything you save are private to your account.')}
          </p>
          <button className="btn primary" onClick={() => setStep(guest ? 'resume' : 'ai')}>Begin your journey</button>
        </section>
      )}

      {step === 'ai' && (
        <section className="onboard-card wide">
          <h2>Choose your oracle</h2>
          <p className="muted">JobQuest uses AI to analyze your resume, judge jobs and write cover letters. Let's set it up.</p>
          <AIWizard mode="onboarding" onDone={() => setStep('resume')} onExit={() => setStep('welcome')} />
        </section>
      )}

      {step === 'resume' && (
        <ResumeUpload
          profile={current}
          onUploaded={() => {
            setCurrent({ ...current, analysis_status: 'running' })
            setStep('analyzing')
          }}
          onBack={() => setStep(guest ? 'welcome' : 'ai')}
        />
      )}

      {step === 'analyzing' && (
        <>
          <Analyzing profile={current} onRetry={() => setStep('resume')} />
          <div className="onboard-power">
            <PowerIntro />
          </div>
        </>
      )}

      {step === 'reveal' && current.analysis && (
        <section className="reveal">
          <div className="reveal-banner">
            <div className="muted small">ALL SET</div>
            <h1>Here’s what JobQuest learned about you</h1>
          </div>
          <CharacterSheet analysis={current.analysis} />
          <div className="row" style={{ justifyContent: 'center', margin: '10px 0 40px' }}>
            <button className="btn ghost" onClick={() => setStep('resume')}>Use a different resume</button>
            <button className="btn primary" onClick={() => setStep('prefs')}>Looks right. Next: what you’re looking for</button>
          </div>
        </section>
      )}

      {step === 'prefs' && (
        <section className="onboard-card wide">
          <h2>What are you looking for?</h2>
          <p className="muted">This steers what JobQuest searches for. You can change it any time.</p>
          {prefs ? (
            <PreferencesForm
              initial={prefs}
              analysis={current.analysis}
              submitLabel="Start finding jobs"
              onSubmit={async (p) => {
                await api.savePreferences(p)
                if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission()
                onDone()
              }}
            />
          ) : (
            <div className="spinner" />
          )}
        </section>
      )}
    </div>
  )
}

function Steps({ step, skipAi = false }: { step: Step; skipAi?: boolean }) {
  const all: [Step, string][] = [['welcome', 'Welcome'], ['ai', 'Your AI'], ['resume', 'Resume'], ['analyzing', 'Reading'], ['reveal', 'About you'], ['prefs', 'Preferences']]
  const shown = all.filter(([s]) => !(skipAi && s === 'ai'))
  const order = shown.map(([s]) => s)
  const labels = shown.map(([, l]) => l)
  const idx = order.indexOf(step)
  return (
    <ol className="steps">
      {labels.map((l, i) => (
        <li key={l} className={i < idx ? 'done' : i === idx ? 'now' : ''}>
          {l}
        </li>
      ))}
    </ol>
  )
}

function ResumeUpload({ profile, onUploaded, onBack }: { profile: Profile; onUploaded: () => void; onBack: () => void }) {
  const [drag, setDrag] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [building, setBuilding] = useState<'new' | 'continue' | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const upload = async (file: File | undefined) => {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      await api.uploadResume(file)
      onUploaded()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="onboard-card">
      <h2>Present your credentials</h2>
      <p className="muted">Upload your resume (PDF, DOCX or TXT). The more detail it has, the sharper your character sheet.</p>
      <div
        className={`dropzone ${drag ? 'drag' : ''}`}
        onDragOver={(e) => (e.preventDefault(), setDrag(true))}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          upload(e.dataTransfer.files[0])
        }}
        onClick={() => input.current?.click()}
        role="button"
        tabIndex={0}
      >
        {busy ? <span className="spinner" /> : <div style={{ fontSize: '2.4rem' }}>📜</div>}
        <div><strong>Drop your resume here</strong> or click to browse</div>
        {profile.resume_filename && <div className="faint small">Current: {profile.resume_filename}</div>}
        <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" hidden onChange={(e) => upload(e.target.files?.[0])} />
      </div>
      {error && <div className="error-box" style={{ marginTop: 12 }}>{error}</div>}
      <div className="build-offer">
        <FrogSprite size={58} />
        <div>
          <strong>No resume, or an old one?</strong>
          <p className="muted small">Mossworth the frog asks a few easy questions and writes one with you. You can talk or type.</p>
        </div>
        <button className="btn" onClick={() => setBuilding('continue')}>
          Build one with Mossworth
        </button>
      </div>
      <div className="row" style={{ marginTop: 18 }}>
        <button className="btn ghost" onClick={onBack}>← Back</button>
      </div>
      {building && <ResumeBuilder start={building} onClose={() => setBuilding(null)} onUsed={onUploaded} />}
    </section>
  )
}

function Analyzing({ profile, onRetry }: { profile: Profile; onRetry: () => void }) {
  const [line, setLine] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setLine((l) => (l + 1) % LOADING_LINES.length), 3500)
    return () => clearInterval(t)
  }, [])

  if (profile.analysis_status === 'error') {
    return (
      <section className="onboard-card">
        <h2>The ritual fizzled</h2>
        <div className="error-box">{profile.analysis_error}</div>
        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn primary" onClick={() => api.reanalyze().catch(() => onRetry())}>Try again</button>
          <button className="btn ghost" onClick={onRetry}>Upload a different file</button>
        </div>
      </section>
    )
  }
  return (
    <section className="onboard-card hero">
      <WizardSprite mood="casting" size={120} />
      <h2>{profile.analysis_progress ?? 'Analyzing…'}</h2>
      <p className="muted pulse">{LOADING_LINES[line]}</p>
      <p className="faint small">With a local model this can take a few minutes. Grab a drink; you've earned it.</p>
    </section>
  )
}
