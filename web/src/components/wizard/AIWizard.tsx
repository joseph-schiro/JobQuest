import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  type LLMTest,
  type ModelAdvice,
  type ModelOption,
  type OllamaStatus,
  type OllamaTask,
  type SettingsResponse,
} from '../../api'
import { useServerEvents } from '../../events'
import { HardwareCard, InstallConsent, InstallStages, ModelCard, TaskProgress } from './parts'
import './wizard.css'
import { Icon } from '../Icon'

type Step = 'loading' | 'summary' | 'welcome' | 'ollama' | 'models' | 'download' | 'test' | 'claude'
type Mode = 'onboarding' | 'settings'
type PullItem = { model: string; use_for: 'main' | 'background' }

const TRAIL: { step: Step; label: string }[] = [
  { step: 'welcome', label: 'Your computer' },
  { step: 'ollama', label: 'Ollama' },
  { step: 'models', label: 'Model' },
  { step: 'download', label: 'Download' },
  { step: 'test', label: 'Test' },
]
const CLAUDE_MODELS = [
  { value: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5 (recommended: fast, great value)' },
  { value: 'claude-opus-5-5', label: 'Claude Opus 5.5 (most capable, pricier)' },
  { value: 'claude-haiku-5-5', label: 'Claude Haiku 5.5 (cheapest)' },
]

const allOptions = (a: ModelAdvice): ModelOption[] => [
  ...(a.recommended ? [a.recommended] : []),
  ...a.lighter,
  ...a.bigger,
  ...a.installed,
  ...a.more,
]

/** Guided AI setup: detects the PC, installs/starts Ollama (with permission), picks and downloads a model, tests it. */
export function AIWizard({ mode, onDone, onExit }: { mode: Mode; onDone: () => void; onExit?: () => void }) {
  const [step, setStep] = useState<Step>('loading')
  const [cfg, setCfg] = useState<SettingsResponse | null>(null)
  const [status, setStatus] = useState<OllamaStatus | null>(null)
  const [advice, setAdvice] = useState<ModelAdvice | null>(null)
  const [main, setMain] = useState<string | null>(null)
  const [background, setBackground] = useState('')
  const [express, setExpress] = useState(false)
  const [confirmUpdate, setConfirmUpdate] = useState(false)
  const [tests, setTests] = useState<{ main?: LLMTest; background?: LLMTest } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const autoStarted = useRef(false)

  const load = useCallback(async () => {
    const [c, st, adv] = await Promise.all([api.settings(), api.ollamaStatus(), api.ollamaModels()])
    setCfg(c)
    setStatus(st)
    setAdvice(adv)
    return { c, st, adv }
  }, [])

  useEffect(() => {
    load()
      .then(({ c, st, adv }) => {
        setMain(adv.current.model || adv.recommended?.tag || null)
        setBackground(adv.current.background_model)
        if (st.tasks.pull.status === 'running') setStep('download')
        else if (st.tasks.install.status === 'running') setStep('ollama')
        else {
          const off = c.settings.llm_provider === 'none'
          const configured = off || (c.settings.llm_provider === 'claude' ? c.secrets.claude_api_key : Boolean(c.settings.ollama_model))
          setStep(mode === 'settings' && configured ? 'summary' : 'welcome')
        }
      })
      .catch((e: Error) => setError(e.message))
  }, [load, mode])

  const applyChoice = useCallback(async (mainTag: string, bgTag: string, adv: ModelAdvice) => {
    setBusy(true)
    setError(null)
    try {
      const find = (tag: string) => allOptions(adv).find((o) => o.tag === tag)
      const items: PullItem[] = []
      if (find(mainTag)?.installed) await api.saveSettings({ llm_provider: 'ollama', ollama_model: mainTag })
      else items.push({ model: mainTag, use_for: 'main' })
      if (!bgTag || bgTag === mainTag) await api.saveSettings({ ollama_background_model: '' })
      else if (find(bgTag)?.installed) await api.saveSettings({ ollama_background_model: bgTag })
      else items.push({ model: bgTag, use_for: 'background' })
      if (items.length) {
        const tasks = await api.ollamaPull(items)
        setStatus((st) => (st ? { ...st, tasks } : st))
        setStep('download')
      } else {
        setStep('test')
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }, [])

  const continueWithOllama = useCallback(
    async (expressMode: boolean) => {
      const { adv } = await load()
      if (expressMode && adv.recommended) {
        setMain(adv.recommended.tag)
        setBackground('')
        await applyChoice(adv.recommended.tag, '', adv)
      } else {
        setStep('models')
      }
    },
    [load, applyChoice],
  )

  const chooseOllama = async (expressMode: boolean) => {
    setExpress(expressMode)
    setError(null)
    const st = await api.ollamaStatus()
    setStatus(st)
    if (st.running) await continueWithOllama(expressMode)
    else setStep('ollama')
  }

  // Live progress for installs and downloads.
  useServerEvents((e) => {
    if (e.type !== 'ollama_task') return
    const task = e.data as unknown as OllamaTask
    setStatus((st) => (st ? { ...st, tasks: { ...st.tasks, [task.kind]: task } } : st))
    if (task.status !== 'done') return
    if (task.kind === 'install') {
      setConfirmUpdate(false)
      if (step === 'ollama') continueWithOllama(express)
      else load()
    }
    if (task.kind === 'pull' && step === 'download') load().then(() => setStep('test'))
  })

  // Installed but not running: start it without making the user hunt for the Start menu.
  useEffect(() => {
    if (step !== 'ollama' || !status || status.running || !status.installed || autoStarted.current) return
    if (status.tasks.install.status === 'running') return
    autoStarted.current = true
    setBusy(true)
    api
      .ollamaStart()
      .then((st) => {
        setStatus(st)
        return continueWithOllama(express)
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false))
  }, [step, status, express, continueWithOllama])

  // Test whatever was just set up.
  useEffect(() => {
    if (step !== 'test') return
    let cancelled = false
    setTests(null)
    const run = async () => {
      const mainResult = await api.testLLM('interactive')
      if (cancelled) return
      setTests({ main: mainResult })
      const c = await api.settings()
      const bg = c.settings.ollama_background_model
      if (mainResult.ok && c.settings.llm_provider === 'ollama' && bg && bg !== c.settings.ollama_model) {
        const bgResult = await api.testLLM('background')
        if (!cancelled) setTests({ main: mainResult, background: bgResult })
      }
    }
    run().catch((e: Error) => {
      if (!cancelled) setError(e.message)
    })
    return () => {
      cancelled = true
    }
  }, [step])

  const startInstall = async () => {
    setError(null)
    try {
      const tasks = await api.ollamaInstall()
      setStatus((st) => (st ? { ...st, tasks } : st))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const finish = () => {
    onDone()
    if (mode === 'settings') load().then(() => setStep('summary'))
  }

  const chooseNone = async () => {
    setBusy(true)
    try {
      await api.saveSettings({ llm_provider: 'none' })
      if (mode === 'onboarding') onDone()
      else {
        await load()
        setStep('summary')
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (step === 'loading' || !status || !advice || !cfg) {
    return error ? <div className="error-box">{error}</div> : <Checking />
  }

  const options = allOptions(advice)
  const nameOf = (tag: string) => options.find((o) => o.tag === tag)?.name ?? tag
  const install = status.tasks.install
  const pull = status.tasks.pull
  const updatePanel = status.update_available && status.can_install && (
    <UpdateOffer
      status={status}
      task={install}
      confirming={confirmUpdate}
      onAsk={() => setConfirmUpdate(true)}
      onConfirm={startInstall}
      onCancel={() => setConfirmUpdate(false)}
    />
  )

  return (
    <div className="wizard">
      {step !== 'summary' && step !== 'claude' && <Trail step={step} />}

      {step === 'summary' && (
        <div className="col">
          <div className="panel tight col">
            <div className="row">
              <span className="faint small">Using</span>
              <strong>
                {cfg.settings.llm_provider === 'none'
                  ? 'No AI: JobQuest’s own rules'
                  : cfg.settings.llm_provider === 'claude'
                    ? `Claude · ${cfg.settings.claude_model}`
                    : `${nameOf(cfg.settings.ollama_model)} on Ollama`}
              </strong>
              {cfg.settings.llm_provider === 'ollama' && <span className="faint small">({cfg.settings.ollama_model})</span>}
            </div>
            {cfg.settings.llm_provider === 'ollama' && (
              <div className="small muted">
                Background job scanning:{' '}
                {cfg.settings.ollama_background_model ? `${nameOf(cfg.settings.ollama_background_model)} (lighter)` : 'same model'}
              </div>
            )}
            <div className="row">
              {cfg.settings.llm_provider === 'ollama' && (
                <button className="btn" onClick={() => setStep('models')}>
                  Change model
                </button>
              )}
              <button className="btn" onClick={() => setStep('welcome')}>
                {cfg.settings.llm_provider === 'none' ? 'Set up an AI' : 'Run the setup wizard'}
              </button>
              {cfg.settings.llm_provider !== 'none' && (
                <>
                  <button className="btn ghost" onClick={() => setStep('test')}>
                    Test it
                  </button>
                  <button className="btn ghost" disabled={busy} onClick={chooseNone}>
                    Turn AI off
                  </button>
                </>
              )}
            </div>
          </div>
          {cfg.settings.llm_provider === 'ollama' && updatePanel}
        </div>
      )}

      {step === 'welcome' && (
        <div className="col">
          <HardwareCard advice={advice} />
          <div className="engine-grid">
            <div className={`panel engine ${advice.summary.level !== 'limited' ? 'suggested' : ''}`}>
              <div className="engine-title">
                <Icon name="monitor" size={20} /> On this computer
              </div>
              {advice.summary.level !== 'limited' && <span className="pill good">Recommended for your PC</span>}
              <p className="small muted">
                Free and private: the AI runs on your own hardware through Ollama, a free app.{' '}
                {status.running ? 'Ollama is ready.' : status.installed ? 'Ollama is installed.' : "JobQuest can install it for you (it'll ask first)."}
              </p>
              <button className="btn primary" disabled={busy} onClick={() => chooseOllama(true)}>
                Set it up for me
              </button>
              <button className="btn ghost sm" disabled={busy} onClick={() => chooseOllama(false)}>
                Let me choose the model
              </button>
            </div>
            <div className={`panel engine ${advice.summary.level === 'limited' ? 'suggested' : ''}`}>
              <div className="engine-title">
                <Icon name="cloud" size={20} /> Claude (online)
              </div>
              {advice.summary.level === 'limited' && <span className="pill good">Recommended for your PC</span>}
              <p className="small muted">
                Faster and sharper, and it researches companies on the live web. Needs an Anthropic API key; usage is billed to your
                Anthropic account.
              </p>
              <button className="btn" onClick={() => setStep('claude')}>
                Use Claude
              </button>
            </div>
          </div>
          {!(mode === 'settings' && cfg.settings.llm_provider === 'none') && (
            <div className="panel engine-off">
              <div className="engine-title">
                <Icon name="ban" size={18} /> No AI for now
              </div>
              <p className="small muted">
                JobQuest still finds, screens and ranks jobs with its own rules, reads employer emails, gives you interview questions and fills in
                applications. Cover letters, the Forge and feedback on practice answers need an AI. You can add one here any time.
              </p>
              <button className="btn ghost" disabled={busy} onClick={chooseNone}>
                Continue without AI
              </button>
            </div>
          )}
          {(mode === 'settings' || onExit) && (
            <div className="wizard-actions">
              <button className="btn ghost" onClick={() => (mode === 'settings' ? setStep('summary') : onExit?.())}>
                ← Back
              </button>
            </div>
          )}
        </div>
      )}

      {step === 'ollama' && (
        <div className="col">
          {install.status === 'running' || install.status === 'error' ? (
            <div className="panel col">
              <h3>{install.status === 'error' ? 'The install hit a snag' : 'Installing Ollama'}</h3>
              <InstallStages task={install} />
              {install.status === 'running' && <TaskProgress task={install} />}
              {install.status === 'running' && install.stage === 'download' && (
                <div className="row">
                  <button className="btn ghost sm" onClick={() => api.ollamaCancelInstall()}>
                    Cancel
                  </button>
                </div>
              )}
              {install.status === 'error' && (
                <>
                  <div className="error-box">{install.error}</div>
                  <div className="row">
                    <button className="btn primary" onClick={startInstall}>
                      Try again
                    </button>
                    <a className="btn ghost" href={status.download_page} target="_blank" rel="noreferrer">
                      Install it myself ↗
                    </a>
                  </div>
                </>
              )}
            </div>
          ) : !status.installed ? (
            status.can_install ? (
              <InstallConsent status={status} update={false} onConfirm={startInstall} onCancel={() => setStep('welcome')} />
            ) : (
              <div className="panel col">
                <h3>Install Ollama</h3>
                <p className="muted">
                  Download Ollama from its website, install it, then come back here.{' '}
                  <a href={status.download_page} target="_blank" rel="noreferrer">
                    ollama.com/download ↗
                  </a>
                </p>
                <div className="row">
                  <button className="btn primary" onClick={() => chooseOllama(express)}>
                    Check again
                  </button>
                </div>
              </div>
            )
          ) : (
            <div className="panel col">
              <h3>Starting Ollama</h3>
              {busy ? (
                <div className="row">
                  <span className="spinner" /> Ollama is installed; starting it now…
                </div>
              ) : (
                <>
                  <p className="muted">Ollama is installed but isn't running. Open it from the Start menu, then check again.</p>
                  <div className="row">
                    <button className="btn primary" onClick={() => chooseOllama(express)}>
                      Check again
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
          <div className="wizard-actions">
            <button className="btn ghost" onClick={() => setStep('welcome')}>
              ← Back
            </button>
          </div>
        </div>
      )}

      {step === 'models' && (
        <ModelStep
          advice={advice}
          main={main}
          background={background}
          setMain={setMain}
          setBackground={setBackground}
          busy={busy}
          updatePanel={updatePanel}
          onBack={() => setStep(mode === 'settings' ? 'summary' : 'welcome')}
          onApply={() => main && applyChoice(main, background, advice)}
        />
      )}

      {step === 'download' && (
        <div className="panel col">
          <h3>Downloading {pull.model ? nameOf(pull.model) : 'your model'}</h3>
          {pull.items > 1 && (
            <div className="faint small">
              Download {pull.item} of {pull.items}
              {pull.use_for === 'background' ? ' (the lighter background model)' : ''}
            </div>
          )}
          {pull.status === 'running' && <TaskProgress task={pull} />}
          {pull.status === 'running' && (
            <>
              <p className="muted small" style={{ margin: 0 }}>
                You can keep using your PC. Closing this window won't stop the download; JobQuest switches to the new model when it's
                done.
              </p>
              <div className="row">
                <button className="btn ghost sm" onClick={() => api.ollamaCancelPull()}>
                  Cancel download
                </button>
              </div>
            </>
          )}
          {pull.status === 'error' && (
            <>
              <div className="error-box">{pull.error}</div>
              {pull.hint === 'update_ollama' && updatePanel}
              <div className="row">
                <button className="btn" onClick={() => main && applyChoice(main, background, advice)} disabled={install.status === 'running'}>
                  Try the download again
                </button>
                <button className="btn ghost" onClick={() => setStep('models')}>
                  ← Pick another model
                </button>
              </div>
            </>
          )}
          {pull.status === 'cancelled' && (
            <div className="row">
              <span className="muted">Download cancelled. Starting it again picks up where it stopped.</span>
              <button className="btn" onClick={() => setStep('models')}>
                ← Back to models
              </button>
            </div>
          )}
        </div>
      )}

      {step === 'test' && (
        <div className="panel col">
          <h3>Testing your AI</h3>
          {!tests?.main ? (
            <div className="row">
              <span className="spinner" /> Waking up the model… The very first start can take a minute.
            </div>
          ) : (
            <TestResult result={tests.main} label={tests.background ? 'Main model' : undefined} />
          )}
          {tests?.background && <TestResult result={tests.background} label="Background scanning model" />}
          <div className="wizard-actions">
            <button className="btn ghost" onClick={() => setStep(cfg.settings.llm_provider === 'claude' ? 'claude' : 'models')}>
              ← Change
            </button>
            <span className="spacer" />
            {tests?.main?.ok && (
              <button className="btn primary" onClick={finish}>
                {mode === 'onboarding' ? 'Continue' : 'Done'}
              </button>
            )}
          </div>
        </div>
      )}

      {step === 'claude' && (
        <ClaudeSetup
          hasKey={cfg.secrets.claude_api_key}
          model={cfg.settings.claude_model}
          web={cfg.settings.claude_web_research}
          onBack={() => setStep(mode === 'settings' ? 'summary' : 'welcome')}
          onReady={() => load().then(() => setStep('test'))}
        />
      )}

      {error && <div className="error-box">{error}</div>}
    </div>
  )
}

function Checking() {
  return (
    <div className="panel row">
      <span className="spinner" /> Checking your computer and Ollama…
    </div>
  )
}

function Trail({ step }: { step: Step }) {
  const index = TRAIL.findIndex((t) => t.step === step)
  return (
    <ol className="wizard-trail">
      {TRAIL.map((t, i) => (
        <li key={t.step} className={i < index ? 'done' : i === index ? 'now' : ''}>
          {t.label}
        </li>
      ))}
    </ol>
  )
}

function UpdateOffer({
  status,
  task,
  confirming,
  onAsk,
  onConfirm,
  onCancel,
}: {
  status: OllamaStatus
  task: OllamaTask
  confirming: boolean
  onAsk: () => void
  onConfirm: () => void
  onCancel: () => void
}) {
  if (task.status === 'running') {
    return (
      <div className="panel col">
        <h3>Updating Ollama</h3>
        <InstallStages task={task} />
        <TaskProgress task={task} />
      </div>
    )
  }
  if (confirming) return <InstallConsent status={status} update onConfirm={onConfirm} onCancel={onCancel} />
  return (
    <div className="info-box row small">
      <span>
        Ollama {status.latest_version} is available (you have {status.version}). Newer models can need it.
        {task.status === 'error' && <span style={{ color: 'var(--bad)' }}> Last attempt failed: {task.error}</span>}
      </span>
      <span className="spacer" />
      <button className="btn sm" onClick={onAsk}>
        Update Ollama
      </button>
    </div>
  )
}

function ModelStep({
  advice,
  main,
  background,
  setMain,
  setBackground,
  busy,
  updatePanel,
  onBack,
  onApply,
}: {
  advice: ModelAdvice
  main: string | null
  background: string
  setMain: (tag: string) => void
  setBackground: (tag: string) => void
  busy: boolean
  updatePanel: React.ReactNode
  onBack: () => void
  onApply: () => void
}) {
  const options = allOptions(advice)
  const chosen = options.find((o) => o.tag === main)
  const bgOption = options.find((o) => o.tag === background)
  const lightChoices = options
    .filter((o) => o.fit !== 'too_big' && chosen && o.tag !== chosen.tag && o.memory_gb < chosen.memory_gb)
    .sort((a, b) => Number(b.installed) - Number(a.installed) || b.quality - a.quality)
  const download = (chosen && !chosen.installed ? chosen.download_gb : 0) + (bgOption && !bgOption.installed ? bgOption.download_gb : 0)
  const free = advice.hardware.disk_free_gb
  const noRoom = free != null && download > 0 && download + 1 > free
  const card = (o: ModelOption, recommended = false) => (
    <ModelCard key={o.tag} option={o} recommended={recommended} selected={o.tag === main} onSelect={() => setMain(o.tag)} />
  )
  const getMain = Boolean(chosen && !chosen.installed)
  const getBackground = Boolean(bgOption && !bgOption.installed)
  const size = `${download.toFixed(1)} GB`
  const label = !chosen
    ? 'Pick a model'
    : getMain && getBackground
      ? `Download ${chosen.name} + ${bgOption!.name} (${size})`
      : getMain
        ? `Download & use ${chosen.name} (${size})`
        : getBackground
          ? `Use ${chosen.name} + download ${bgOption!.name} (${size})`
          : `Use ${chosen.name}`

  return (
    <div className="col">
      <p className="muted" style={{ margin: 0 }}>
        {advice.summary.text}
      </p>
      {updatePanel}
      {advice.recommended && (
        <Section title="Recommended for your PC" hint="The best quality that runs fully on your hardware.">
          {card(advice.recommended, true)}
        </Section>
      )}
      {advice.lighter.length > 0 && (
        <Section title="Lighter: easier on your PC while you work or game" hint="Less memory and less heat. Quality drops a bit.">
          {advice.lighter.map((o) => card(o))}
        </Section>
      )}
      {advice.bigger.length > 0 && (
        <Section title="Bigger: smarter, but slower on your PC" hint="Too big for your graphics card alone, so part of it runs on the processor.">
          {advice.bigger.map((o) => card(o))}
        </Section>
      )}
      {advice.installed.length > 0 && <Section title="Already on your PC">{advice.installed.map((o) => card(o))}</Section>}
      {advice.more.length > 0 && (
        <details className="more-models">
          <summary>More models ({advice.more.length})</summary>
          <div className="model-grid">{advice.more.map((o) => card(o))}</div>
        </details>
      )}

      {chosen && lightChoices.length > 0 && (
        <div className="panel tight col">
          <label className="check">
            <input
              type="checkbox"
              checked={Boolean(background)}
              onChange={(e) => setBackground(e.target.checked ? lightChoices[0].tag : '')}
            />
            Use a lighter model for background job scanning
          </label>
          <p className="small muted" style={{ margin: 0 }}>
            JobQuest screens new jobs every hour. A lighter model keeps your PC responsive while it does; {chosen.name} still analyzes your
            resume and writes your cover letters.
          </p>
          {background && (
            <select value={background} onChange={(e) => setBackground(e.target.value)} aria-label="Background model">
              {lightChoices.map((o) => (
                <option key={o.tag} value={o.tag}>
                  {o.name} · ≈{o.memory_gb} GB in use · {o.installed ? 'on your PC' : `${o.download_gb} GB download`}
                </option>
              ))}
            </select>
          )}
        </div>
      )}

      {noRoom && (
        <div className="error-box small">
          Not enough free disk space: this needs {download.toFixed(1)} GB and you have {free} GB. Pick a smaller model or free some space.
        </div>
      )}
      <div className="wizard-actions">
        <button className="btn ghost" onClick={onBack}>
          ← Back
        </button>
        <span className="spacer" />
        <button className="btn primary" disabled={!chosen || busy || noRoom} onClick={onApply}>
          {busy ? <span className="spinner" /> : null} {label}
        </button>
      </div>
    </div>
  )
}

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="model-section">
      <div className="section-title">{title}</div>
      {hint && <div className="faint small">{hint}</div>}
      <div className="model-grid">{children}</div>
    </section>
  )
}

const SPEED_NOTE: Record<string, string> = {
  fast: "That's quick: a cover letter takes under a minute.",
  fine: 'Good enough: a cover letter takes a minute or two.',
  slow: 'Slow: a cover letter may take several minutes. A lighter model would be snappier.',
}

function TestResult({ result, label }: { result: LLMTest; label?: string }) {
  return (
    <div className={result.ok ? 'test-ok' : 'error-box'}>
      {label && <div className="faint small">{label}</div>}
      <div>
        <Icon name={result.ok ? 'check' : 'close'} size={16} className={`lead ${result.ok ? 'good' : ''}`} />
        {result.message}
      </div>
      {result.ok && result.speed && <div className="small muted">{SPEED_NOTE[result.speed]}</div>}
      {result.ok && result.reply && <div className="small faint">It said: “{result.reply}”</div>}
    </div>
  )
}

function ClaudeSetup({
  hasKey,
  model,
  web,
  onBack,
  onReady,
}: {
  hasKey: boolean
  model: string
  web: boolean
  onBack: () => void
  onReady: () => void
}) {
  const [key, setKey] = useState('')
  const [chosen, setChosen] = useState(model)
  const [research, setResearch] = useState(web)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      if (key.trim()) await api.saveSecret('claude_api_key', key.trim())
      else if (!hasKey) throw new Error('Paste your Anthropic API key first.')
      await api.saveSettings({ llm_provider: 'claude', claude_model: chosen, claude_web_research: research })
      onReady()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel col">
      <h3>Use Claude</h3>
      <label className="field">
        Anthropic API key {hasKey && <span className="hint">A key is saved in Windows Credential Manager. Paste a new one to replace it.</span>}
        <input type="password" value={key} placeholder={hasKey ? '••••••••••••' : 'sk-ant-…'} onChange={(e) => setKey(e.target.value)} autoComplete="off" />
        <span className="hint">
          Get one at{' '}
          <a href="https://console.anthropic.com/settings/keys" target="_blank" rel="noreferrer">
            console.anthropic.com
          </a>
          . It's stored in your operating system's keychain, never in JobQuest's database.
        </span>
      </label>
      <label className="field">
        Model
        <select value={chosen} onChange={(e) => setChosen(e.target.value)}>
          {CLAUDE_MODELS.map((m) => (
            <option key={m.value} value={m.value}>
              {m.label}
            </option>
          ))}
        </select>
      </label>
      <label className="check">
        <input type="checkbox" checked={research} onChange={(e) => setResearch(e.target.checked)} /> Let Claude research companies and salaries
        on the web (recommended)
      </label>
      {error && <div className="error-box small">{error}</div>}
      <div className="wizard-actions">
        <button className="btn ghost" onClick={onBack}>
          ← Back
        </button>
        <span className="spacer" />
        <button className="btn primary" onClick={save} disabled={busy}>
          {busy ? <span className="spinner" /> : null} Save and test
        </button>
      </div>
    </div>
  )
}
