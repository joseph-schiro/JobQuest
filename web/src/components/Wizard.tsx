import { useEffect, useId, useState } from 'react'
import { getChatter, onChatterChange, taskFor, wizardLine, WIZARD_NAME, type Chatter, type WizardMood, type WizardTask } from '../game/wizard'
import './Wizard.css'

/** Mumblewick, drawn in SVG. Moods: idle (bob + blink), casting (orb flares, sparks rise, arm waves),
 *  thinking (eyes up, thought dots), happy (hop + sparkle), oops (puff of smoke). */
export function WizardSprite({ mood = 'idle', size = 96, onClick, title }: { mood?: WizardMood; size?: number; onClick?: () => void; title?: string }) {
  const id = useId().replace(/:/g, '')
  return (
    <svg
      className={`mage-svg mood-${mood} ${onClick ? 'clickable' : ''}`}
      width={size}
      height={size * (140 / 120)}
      viewBox="0 0 120 140"
      role={onClick ? 'button' : 'img'}
      aria-label={title ?? `${WIZARD_NAME} the wizard`}
      onClick={onClick}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => (e.key === 'Enter' || e.key === ' ') && onClick() : undefined}
    >
      <defs>
        <radialGradient id={`orb-${id}`} cx="40%" cy="35%" r="65%">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="45%" stopColor="#8ff3ff" />
          <stop offset="100%" stopColor="#2bb3d6" />
        </radialGradient>
        <radialGradient id={`glow-${id}`}>
          <stop offset="0%" stopColor="#8ff3ff" stopOpacity="0.85" />
          <stop offset="100%" stopColor="#8ff3ff" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`robe-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#4b55d6" />
          <stop offset="100%" stopColor="#2f3592" />
        </linearGradient>
        <linearGradient id={`hat-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#8a62e8" />
          <stop offset="100%" stopColor="#5b3aae" />
        </linearGradient>
      </defs>

      <ellipse className="wz-shadow" cx="60" cy="133" rx="30" ry="4.5" fill="#000" opacity="0.28" />

      <g className="wz-body">
        {/* staff (in his right hand, our left) */}
        <g className="wz-staff">
          <rect x="19.5" y="38" width="5" height="94" rx="2.5" fill="#8a5a35" stroke="#4a2e18" strokeWidth="1.2" />
          <path d="M18 40 q4 -6 8 0" fill="none" stroke="#4a2e18" strokeWidth="2" />
          <circle className="wz-glow" cx="22" cy="30" r="17" fill={`url(#glow-${id})`} />
          <circle className="wz-orb" cx="22" cy="30" r="8" fill={`url(#orb-${id})`} stroke="#1d7f99" strokeWidth="1" />
          <circle cx="19.5" cy="27.5" r="2" fill="#fff" opacity="0.9" />
        </g>

        {/* robe */}
        <path d="M42 74 Q60 68 78 74 L92 126 Q76 131 60 129 Q44 131 28 126 Z" fill={`url(#robe-${id})`} stroke="#1c2066" strokeWidth="1.5" />
        <path d="M60 76 L60 128" stroke="#2a2f86" strokeWidth="1.2" opacity="0.6" />
        <g fill="#f5c04a" opacity="0.9">
          <path d="M40 104 l1.5 3 3 .5 -2.2 2 .6 3 -2.9 -1.5 -2.9 1.5 .6 -3 -2.2 -2 3 -.5z" />
          <path d="M76 112 l1.2 2.4 2.5 .4 -1.8 1.7 .5 2.5 -2.4 -1.3 -2.4 1.3 .5 -2.5 -1.8 -1.7 2.5 -.4z" />
          <circle cx="69" cy="96" r="1.3" />
          <circle cx="47" cy="118" r="1.3" />
          <circle cx="83" cy="100" r="1" />
        </g>
        <rect x="41" y="94" width="38" height="6" rx="3" fill="#f5c04a" stroke="#a87d1e" strokeWidth="1" />
        <rect x="56.5" y="93" width="7" height="8" rx="2" fill="#ffe7a3" stroke="#a87d1e" strokeWidth="1" />
        {/* boots */}
        <ellipse cx="49" cy="129" rx="8" ry="4" fill="#5a3b2a" />
        <ellipse cx="71" cy="129" rx="8" ry="4" fill="#5a3b2a" />

        {/* left sleeve holding the staff */}
        <path d="M45 77 Q32 82 26 90 L32 95 Q40 88 48 86 Z" fill="#3f48c4" stroke="#1c2066" strokeWidth="1.3" />
        <circle cx="24.5" cy="90" r="5" fill="#f2c9a0" stroke="#b07f5c" strokeWidth="1" />
        {/* right arm: waves when casting */}
        <g className="wz-arm">
          <path d="M75 77 Q88 84 90 96 L83 98 Q81 89 72 86 Z" fill="#3f48c4" stroke="#1c2066" strokeWidth="1.3" />
          <circle cx="87" cy="99" r="5" fill="#f2c9a0" stroke="#b07f5c" strokeWidth="1" />
        </g>

        {/* head */}
        <g className="wz-head">
          <circle cx="60" cy="62" r="14" fill="#f2c9a0" stroke="#b07f5c" strokeWidth="1.2" />
          {/* beard */}
          <path className="wz-beard" d="M46 63 Q46 80 54 92 Q58 99 61 106 Q63 98 67 92 Q75 80 74 63 Q68 72 60 71 Q52 72 46 63 Z" fill="#f4f1ff" stroke="#b9b2dc" strokeWidth="1.2" />
          <path d="M53 70 Q57 74 60 71 Q63 74 67 70" fill="none" stroke="#d6d0f0" strokeWidth="2.2" strokeLinecap="round" />
          <circle cx="60" cy="65" r="3.6" fill="#e99a86" />
          {/* eyes behind round spectacles */}
          <g className="wz-eyes">
            <circle className="wz-pupil" cx="54" cy="58.5" r="1.8" fill="#2a2340" />
            <circle className="wz-pupil" cx="66" cy="58.5" r="1.8" fill="#2a2340" />
          </g>
          <g className="wz-lids" fill="#f2c9a0">
            <rect x="50" y="54" width="8" height="9" />
            <rect x="62" y="54" width="8" height="9" />
          </g>
          <circle cx="54" cy="58.5" r="4.8" fill="none" stroke="#2a2340" strokeWidth="1.4" />
          <circle cx="66" cy="58.5" r="4.8" fill="none" stroke="#2a2340" strokeWidth="1.4" />
          <path d="M58.8 58.5 h2.4" stroke="#2a2340" strokeWidth="1.4" />
          <g className="wz-brows" fill="#f4f1ff" stroke="#b9b2dc" strokeWidth="0.8">
            <path d="M49 52.5 q5 -4 9 -0.5 q-4 -1 -9 0.5z" />
            <path d="M62 52 q4 -3.5 9 0.5 q-5 -1.5 -9 -0.5z" />
          </g>
          {/* floppy hat with a patch and a star */}
          <g className="wz-hat">
            <path d="M40 48 Q50 30 56 16 Q60 6 72 7 Q83 8 87 20 Q80 14 73 17 Q69 30 79 48 Z" fill={`url(#hat-${id})`} stroke="#3b2378" strokeWidth="1.4" />
            <ellipse cx="60" cy="49" rx="27" ry="6" fill="#6c47c7" stroke="#3b2378" strokeWidth="1.4" />
            <path d="M43 44 Q60 49 77 44 L78 47.5 Q60 52 42 47.5 Z" fill="#f5c04a" stroke="#a87d1e" strokeWidth="0.8" />
            <rect x="63" y="27" width="8" height="7" rx="1.2" fill="#3fb27f" stroke="#256b4c" strokeWidth="0.8" transform="rotate(12 67 30)" />
            <path d="M64.5 28.5 l5 4 M69.5 28 l-4.5 5" stroke="#256b4c" strokeWidth="0.6" />
            <path className="wz-hatstar" d="M53 33 l1.4 2.8 3 .4 -2.2 2.1 .5 3 -2.7 -1.4 -2.7 1.4 .5 -3 -2.2 -2.1 3 -.4z" fill="#ffe27a" />
          </g>
        </g>
      </g>

      {/* effects */}
      <g className="wz-sparks" fill="#ffe27a">
        <path className="s1" d="M22 18 l1.2 2.6 2.8 .4 -2 2 .5 2.8 -2.5 -1.3 -2.5 1.3 .5 -2.8 -2 -2 2.8 -.4z" />
        <circle className="s2" cx="30" cy="20" r="1.8" fill="#8ff3ff" />
        <path className="s3" d="M14 22 l1 2 2.2 .3 -1.6 1.5 .4 2.2 -2 -1 -2 1 .4 -2.2 -1.6 -1.5 2.2 -.3z" />
        <circle className="s4" cx="26" cy="12" r="1.3" />
      </g>
      <g className="wz-think" fill="#ece8ff">
        <circle cx="88" cy="40" r="2.5" />
        <circle cx="96" cy="31" r="3.5" />
        <circle cx="106" cy="20" r="5" />
      </g>
      <g className="wz-smoke" fill="#b9b4cc">
        <circle cx="48" cy="20" r="7" />
        <circle cx="62" cy="14" r="9" />
        <circle cx="76" cy="20" r="7" />
      </g>
    </svg>
  )
}

function useChatter(): Chatter {
  const [c, setC] = useState(getChatter())
  useEffect(() => {
    return onChatterChange(setC)
  }, [])
  return c
}

/** The wizard with a speech bubble. `line` wins; otherwise clicking him tells a quip (in "some"/"lots" chatter). */
export function Wizard({
  mood = 'idle',
  line,
  size = 84,
  align = 'left',
  compact,
}: {
  mood?: WizardMood
  line?: string | null
  size?: number
  align?: 'left' | 'right'
  compact?: boolean
}) {
  const chatter = useChatter()
  const [quip, setQuip] = useState<string | null>(null)
  const [bounce, setBounce] = useState(false)
  useEffect(() => {
    if (!quip) return
    const t = window.setTimeout(() => setQuip(null), 7000)
    return () => window.clearTimeout(t)
  }, [quip])
  const poke = () => {
    setBounce(true)
    window.setTimeout(() => setBounce(false), 700)
    if (chatter !== 'quiet') setQuip(wizardLine.quip())
  }
  const text = chatter === 'quiet' ? null : (line ?? quip)
  return (
    <div className={`mage ${align} ${compact ? 'compact' : ''}`}>
      <WizardSprite mood={bounce ? 'happy' : mood} size={size} onClick={poke} title={`${WIZARD_NAME} the wizard (click me)`} />
      {text && (
        <div className="mage-bubble" role="status" aria-live="polite">
          <span className="mage-name">{WIZARD_NAME}</span>
          {text}
        </div>
      )}
    </div>
  )
}

/** The sidebar corner: Mumblewick shows what the AI is busy with (the scanner reports plain sentences). */
export function WizardDock({ current, paused, version }: { current: string | null; paused: boolean; version: string }) {
  const chatter = useChatter()
  const task = taskFor(current)
  const [line, setLine] = useState<string>('')
  useEffect(() => {
    setLine(current ? wizardLine.working(task) : '')
  }, [task, current ? 'busy' : 'idle'])  // eslint-disable-line react-hooks/exhaustive-deps
  const mood: WizardMood = current ? (task === 'scan' ? 'thinking' : 'casting') : 'idle'
  return (
    <div className="side-wizard">
      <WizardSprite mood={mood} size={46} title={`${WIZARD_NAME}: ${current ?? (paused ? 'resting' : 'watching quietly')}`} />
      <div className="side-wizard-text">
        {current ? (
          <>
            {chatter !== 'quiet' && <div className="side-wizard-line">{line}</div>}
            <div className="faint small pulse">{current}</div>
          </>
        ) : (
          <div className="faint small">{paused ? '⏸️ Scanning paused' : `${WIZARD_NAME} is watching quietly`}</div>
        )}
        <div className="faint small" style={{ marginTop: 4 }}>
          v{version}
        </div>
      </div>
    </div>
  )
}

/** The wizard mid-spell with one line for the task, chosen once (so it doesn't flicker on re-render). */
export function WizardWorking({ task, size = 48, note }: { task: WizardTask; size?: number; note?: string | null }) {
  const [line] = useState(() => wizardLine.working(task))
  return <Wizard mood="casting" compact size={size} line={note ? `${line} ${note}` : line} />
}
