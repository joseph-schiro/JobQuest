import { useEffect, useState } from 'react'
import { api, type DesktopInfo, type TrayPointer } from '../api'
import './WelcomeTour.css'
import { Icon } from './Icon'

type Step = 'tray' | 'bookmark' | 'shortcut' | 'done'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.userAgent)

/** First-launch tour: where JobQuest lives (with an arrow on the real screen), bookmark it, shortcut. */
export function WelcomeTour({ onboarded, onClose }: { onboarded: boolean; onClose: () => void }) {
  const [info, setInfo] = useState<DesktopInfo | null>(null)
  const [step, setStep] = useState<Step>('tray')
  const [pointer, setPointer] = useState<TrayPointer | null>(null)
  const [bookmarked, setBookmarked] = useState(false)
  const [shortcut, setShortcut] = useState<'idle' | 'busy' | 'done'>('idle')
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    api.desktop().then(setInfo).catch(() => setInfo(null))
  }, [])

  // Point at the real tray icon whenever the tray step is on screen.
  useEffect(() => {
    if (step !== 'tray') return
    api.pointToTray().then(setPointer).catch(() => setPointer(null))
  }, [step])

  // The page can't create bookmarks, but it can notice Ctrl+D (the browser still opens its dialog).
  useEffect(() => {
    if (step !== 'bookmark') return
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'd') setBookmarked(true)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [step])

  const steps: Step[] = ['tray', 'bookmark', ...(info?.shortcut.supported && !info.shortcut.exists ? (['shortcut'] as Step[]) : []), 'done']
  const index = steps.indexOf(step)
  const go = (to: Step) => {
    setError(null)
    setStep(to)
  }
  const next = () => go(steps[Math.min(index + 1, steps.length - 1)])
  const back = () => go(steps[Math.max(index - 1, 0)])
  const close = async () => {
    try {
      await api.saveSettings({ tour_done: true })
    } finally {
      onClose()
    }
  }

  const addShortcut = async () => {
    setShortcut('busy')
    setError(null)
    try {
      await api.createShortcut()
      setShortcut('done')
    } catch (e) {
      setError((e as Error).message)
      setShortcut('idle')
    }
  }

  const address = window.location.origin
  const hidden = pointer?.hidden ?? false
  const autohide = pointer?.autohide ?? false
  const edge = pointer?.edge ?? 'bottom'
  const corner = edge === 'top' ? 'top-right' : edge === 'left' ? 'bottom-left' : 'bottom-right'

  return (
    <div className="tour-overlay" role="dialog" aria-modal="true" aria-label="Welcome tour">
      <div className="tour-card">
        <div className="tour-scroll">
          <div className="tour-top">
            <div className="tour-dots" aria-label={`Step ${index + 1} of ${steps.length}`}>
              {steps.map((s, i) => (
                <span key={s} className={i < index ? 'done' : i === index ? 'now' : ''} />
              ))}
            </div>
            {step !== 'done' && (
              <button className="btn sm ghost" onClick={close}>
                Skip tour
              </button>
            )}
          </div>

          {step === 'tray' && (
            <div className="tour-body">
              <h2>JobQuest lives in your system tray</h2>
              <p>
                It keeps scouting for jobs in the background, even after you close this browser tab. Click the <strong>gold shield</strong> in
                your system tray, at the bottom-right of your screen by the clock, to open JobQuest any time.
              </p>
              <MockTaskbar hidden={hidden} />
              {pointer?.shown && (
                <div className="tour-callout">
                  <span className="tour-eyes">
                    <Icon name="eye" size={22} />
                  </span>
                  <div>
                    <strong>Look at the {corner} of your screen:</strong> an arrow is pointing at it right now.
                    <button className="btn sm ghost" onClick={() => api.pointToTray().then(setPointer)}>
                      Show me again
                    </button>
                  </div>
                </div>
              )}
              {(hidden || autohide) && (
                <div className="tour-tip">
                  {autohide && (
                    <p>
                      <strong>Your taskbar auto-hides.</strong> Move your mouse to the {edge} edge of the screen to bring it up.
                    </p>
                  )}
                  {hidden && (
                    <p>
                      <strong>Windows tucks new tray icons behind the ^ button.</strong> To keep the shield always visible, open taskbar
                      settings → <em>Other system tray icons</em> → turn on <strong>JobQuest</strong>.
                    </p>
                  )}
                  {hidden && info?.windows && (
                    <button className="btn sm" onClick={() => api.openTaskbarSettings().catch((e: Error) => setError(e.message))}>
                      Open taskbar settings
                    </button>
                  )}
                </div>
              )}
              {error && <div className="error-box small">{error}</div>}
              <p className="small muted">Right-click the shield for quick actions: scan now, pause scanning, or quit.</p>
            </div>
          )}

          {step === 'bookmark' && (
            <div className="tour-body">
              <h2>
                Bookmark JobQuest <span className="pill-rec">Recommended</span>
              </h2>
              <p>Then JobQuest is one click away in your browser whenever it's running.</p>
              <div className={`keys ${bookmarked ? 'pressed' : ''}`} aria-label={`Press ${isMac ? 'Command' : 'Control'} plus D`}>
                <kbd>{isMac ? '⌘' : 'Ctrl'}</kbd>
                <span>+</span>
                <kbd>D</kbd>
              </div>
              {bookmarked ? (
                <div className="tour-success">✓ Nice! Your browser is asking where to save it. Click Done there and you're set.</div>
              ) : (
                <p className="center muted">Press these keys now.</p>
              )}
              <div className="address">
                <span className="faint small">Your JobQuest address</span>
                <code>{address}</code>
                <button
                  className="btn sm ghost"
                  onClick={() =>
                    navigator.clipboard.writeText(address).then(() => {
                      setCopied(true)
                      setTimeout(() => setCopied(false), 2000)
                    })
                  }
                >
                  {copied ? 'Copied ✓' : 'Copy'}
                </button>
              </div>
            </div>
          )}

          {step === 'shortcut' && (
            <div className="tour-body">
              <h2>Add a desktop shortcut?</h2>
              <p>One double-click on your desktop opens JobQuest, and starts it first if it isn't running.</p>
              <div className="shortcut-preview" aria-hidden>
                <img src="/favicon.svg" alt="" />
                <span>JobQuest</span>
              </div>
              {shortcut === 'done' ? (
                <div className="tour-success">✓ Added to your desktop.</div>
              ) : (
                <div className="center">
                  <button className="btn primary" onClick={addShortcut} disabled={shortcut === 'busy'}>
                    {shortcut === 'busy' ? <span className="spinner" /> : <Icon name="monitor" size={16} />} Add desktop shortcut
                  </button>
                </div>
              )}
              {error && <div className="error-box small">{error}</div>}
            </div>
          )}

          {step === 'done' && (
            <div className="tour-body center">
              <div className="tour-trophy">
                <Icon name="compass" size={44} />
              </div>
              <h2>You're all set</h2>
              <ul className="tour-recap">
                <li>✓ JobQuest lives in your tray: click the gold shield to come back</li>
                <li className={bookmarked ? '' : 'faint'}>{bookmarked ? '✓ Bookmarked' : '○ Bookmark: press Ctrl+D any time'}</li>
                {steps.includes('shortcut') && (
                  <li className={shortcut === 'done' ? '' : 'faint'}>{shortcut === 'done' ? '✓ Desktop shortcut added' : '○ No desktop shortcut'}</li>
                )}
              </ul>
              <p className="small muted">You can replay this tour from Settings.</p>
            </div>
          )}
        </div>

        <div className="tour-actions">
          {index > 0 && step !== 'done' && (
            <button className="btn ghost" onClick={back}>
              ← Back
            </button>
          )}
          <span className="spacer" />
          {step === 'done' ? (
            <button className="btn primary" onClick={close}>
              {onboarded ? 'Back to JobQuest' : 'Start the adventure'}
            </button>
          ) : (
            <button className="btn primary" onClick={next}>
              {step === 'bookmark' && !bookmarked ? 'Skip for now' : 'Next'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

/** A little picture of the taskbar's corner, with the spot to click highlighted. */
function MockTaskbar({ hidden }: { hidden: boolean }) {
  const now = new Date()
  const time = now.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  const date = now.toLocaleDateString()
  return (
    <div className="mock-screen" aria-hidden>
      <div className="mock-taskbar">
        <div className="mock-apps">
          <i />
          <i />
          <i />
          <i />
        </div>
        <div className="mock-tray">
          <span className={`mock-chevron ${hidden ? 'hot' : ''}`}>
            ^
            {hidden && (
              <>
                <b className="mock-step">1</b>
                <span className="mock-flyout">
                  <span className="mock-icon hot">
                    <img src="/favicon.svg" alt="" />
                    <b className="mock-step">2</b>
                  </span>
                  <span className="mock-icon dim">⬤</span>
                  <span className="mock-icon dim">⬤</span>
                </span>
              </>
            )}
          </span>
          {!hidden && (
            <span className="mock-icon hot">
              <img src="/favicon.svg" alt="" />
              <b className="mock-arrow">⬇</b>
            </span>
          )}
          <span className="mock-sys">
            <Icon name="wifi" size={14} />
            <Icon name="volume" size={14} />
          </span>
          <span className="mock-clock">
            {time}
            <br />
            {date}
          </span>
        </div>
      </div>
    </div>
  )
}
