// Tiny synthesized sound effects (Web Audio, no files). Off with one click; the choice is remembered.

type Note = { f: number; t: number; d: number; type?: OscillatorType; v?: number; slide?: number }

let ctx: AudioContext | null = null
let muted = readMuted()
const subscribers = new Set<(m: boolean) => void>()

function readMuted(): boolean {
  try {
    return localStorage.getItem('jq-muted') === '1'
  } catch {
    return false
  }
}

export function isMuted() {
  return muted
}

export function setMuted(value: boolean) {
  muted = value
  try {
    localStorage.setItem('jq-muted', value ? '1' : '0')
  } catch {
    /* private mode */
  }
  subscribers.forEach((s) => s(value))
}

export function onMutedChange(fn: (m: boolean) => void) {
  subscribers.add(fn)
  return () => {
    subscribers.delete(fn)
  }
}

function audio(): AudioContext | null {
  if (muted || document.documentElement.classList.contains('calm')) return null
  try {
    ctx ??= new AudioContext()
    if (ctx.state === 'suspended') void ctx.resume()
    return ctx
  } catch {
    return null
  }
}

function play(notes: Note[], volume = 0.12) {
  const ac = audio()
  if (!ac) return
  const now = ac.currentTime
  const master = ac.createGain()
  master.gain.value = volume
  master.connect(ac.destination)
  for (const n of notes) {
    const osc = ac.createOscillator()
    const gain = ac.createGain()
    osc.type = n.type ?? 'square'
    osc.frequency.setValueAtTime(n.f, now + n.t)
    if (n.slide) osc.frequency.exponentialRampToValueAtTime(n.slide, now + n.t + n.d)
    const v = n.v ?? 1
    gain.gain.setValueAtTime(0.0001, now + n.t)
    gain.gain.exponentialRampToValueAtTime(v, now + n.t + 0.012)
    gain.gain.exponentialRampToValueAtTime(0.0001, now + n.t + n.d)
    osc.connect(gain).connect(master)
    osc.start(now + n.t)
    osc.stop(now + n.t + n.d + 0.02)
  }
}

function noise(duration: number, from: number, to: number, volume = 0.08) {
  const ac = audio()
  if (!ac) return
  const buffer = ac.createBuffer(1, Math.floor(ac.sampleRate * duration), ac.sampleRate)
  const data = buffer.getChannelData(0)
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length)
  const src = ac.createBufferSource()
  src.buffer = buffer
  const filter = ac.createBiquadFilter()
  filter.type = 'bandpass'
  filter.frequency.setValueAtTime(from, ac.currentTime)
  filter.frequency.exponentialRampToValueAtTime(to, ac.currentTime + duration)
  const gain = ac.createGain()
  gain.gain.value = volume
  src.connect(filter).connect(gain).connect(ac.destination)
  src.start()
}

const C5 = 523.25, E5 = 659.25, G5 = 783.99, C6 = 1046.5, A4 = 440, D5 = 587.33, B5 = 987.77

export const sfx = {
  click: () => play([{ f: 880, t: 0, d: 0.04, type: 'triangle' }], 0.06),
  flip: () => noise(0.18, 600, 2400, 0.05),
  pass: () => {
    noise(0.22, 1800, 300, 0.06)
    play([{ f: 300, t: 0, d: 0.16, type: 'triangle', slide: 160 }], 0.06)
  },
  claim: (combo = 1) => {
    const lift = Math.pow(1.06, Math.min(combo, 12))
    play([
      { f: 988 * lift, t: 0, d: 0.08, type: 'square', v: 0.7 },
      { f: 1319 * lift, t: 0.07, d: 0.22, type: 'square', v: 0.6 },
    ], 0.07)
  },
  apply: () =>
    play([
      { f: G5, t: 0, d: 0.1 },
      { f: C6, t: 0.09, d: 0.1 },
      { f: E5 * 2, t: 0.18, d: 0.3, type: 'triangle' },
    ], 0.08),
  reveal: (rarity: string) => {
    if (rarity === 'Legendary') {
      play([C5, E5, G5, C6, E5 * 2, G5 * 2].map((f, i) => ({ f, t: i * 0.07, d: 0.35, type: 'triangle' as const })), 0.1)
      noise(0.6, 3000, 8000, 0.03)
    } else if (rarity === 'Epic') {
      play([A4, D5, G5 * 1.0, B5].map((f, i) => ({ f, t: i * 0.06, d: 0.25, type: 'triangle' as const })), 0.08)
    } else if (rarity === 'Rare') {
      play([{ f: G5, t: 0, d: 0.12, type: 'triangle' }, { f: C6, t: 0.08, d: 0.2, type: 'triangle' }], 0.07)
    } else {
      play([{ f: 660, t: 0, d: 0.08, type: 'triangle' }], 0.05)
    }
  },
  levelUp: () =>
    play(
      [C5, E5, G5, C6, G5, C6, E5 * 2].map((f, i) => ({ f, t: i * 0.09, d: i === 6 ? 0.6 : 0.14, type: 'square' as const, v: 0.6 })),
      0.08,
    ),
  achievement: () =>
    play([{ f: E5, t: 0, d: 0.15, type: 'triangle' }, { f: B5, t: 0.1, d: 0.15, type: 'triangle' }, { f: E5 * 2, t: 0.2, d: 0.4, type: 'triangle' }], 0.09),
  xp: () => play([{ f: 1200, t: 0, d: 0.05, type: 'triangle' }, { f: 1600, t: 0.04, d: 0.08, type: 'triangle' }], 0.04),
  error: () => play([{ f: 220, t: 0, d: 0.12, type: 'sawtooth' }, { f: 180, t: 0.1, d: 0.18, type: 'sawtooth' }], 0.05),
  cheer: () => play([D5, G5, B5].map((f, i) => ({ f, t: i * 0.05, d: 0.18, type: 'triangle' as const })), 0.07),
}
