// Voice for the interview call: the browser's own speech synthesis (the dragon talks) and speech
// recognition (you talk back). Both are built into Edge and Chrome; nothing extra to install.
// Recognition in those browsers is done by the browser maker's online service (Microsoft or Google).

export type VoiceOption = { name: string; lang: string; natural: boolean }

const PREFERRED = [/guy/i, /davis/i, /andrew/i, /christopher/i, /eric/i, /brian/i, /roger/i, /steffan/i, /ryan/i, /thomas/i, /david/i, /mark/i, /george/i]

export function ttsSupported() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

export function sttSupported() {
  return typeof window !== 'undefined' && !!(window.SpeechRecognition || window.webkitSpeechRecognition)
}

/** Voices load asynchronously in some browsers; resolve once they're there (or give up after a moment). */
export function loadVoices(): Promise<SpeechSynthesisVoice[]> {
  if (!ttsSupported()) return Promise.resolve([])
  const now = speechSynthesis.getVoices()
  if (now.length) return Promise.resolve(now)
  return new Promise((resolve) => {
    const done = () => resolve(speechSynthesis.getVoices())
    speechSynthesis.addEventListener('voiceschanged', done, { once: true })
    window.setTimeout(done, 1500)
  })
}

export function listVoices(voices: SpeechSynthesisVoice[]): VoiceOption[] {
  return voices
    .filter((v) => v.lang.toLowerCase().startsWith('en'))
    .map((v) => ({ name: v.name, lang: v.lang, natural: /natural|neural|online/i.test(v.name) }))
    .sort((a, b) => Number(b.natural) - Number(a.natural) || a.name.localeCompare(b.name))
}

/** A warm, lowish English voice for the dragon: natural (neural) voices first, then a known male voice. */
export function pickVoice(voices: SpeechSynthesisVoice[], wanted?: string | null): SpeechSynthesisVoice | null {
  if (wanted) {
    const exact = voices.find((v) => v.name === wanted)
    if (exact) return exact
  }
  const english = voices.filter((v) => v.lang.toLowerCase().startsWith('en'))
  const natural = english.filter((v) => /natural|neural|online/i.test(v.name))
  for (const pool of [natural.filter((v) => /en-us/i.test(v.lang)), natural, english.filter((v) => /en-us/i.test(v.lang)), english]) {
    for (const p of PREFERRED) {
      const hit = pool.find((v) => p.test(v.name))
      if (hit) return hit
    }
    if (pool.length && pool === natural) return pool[0]
  }
  return english[0] ?? voices[0] ?? null
}

/** Split into sentences: long utterances get cut off in some browsers, and captions read better per sentence. */
export function sentences(text: string): string[] {
  const parts = text.replace(/\s+/g, ' ').trim().match(/[^.!?]+[.!?]+["')\]]*|[^.!?]+$/g) ?? []
  return parts.map((s) => s.trim()).filter(Boolean)
}

export type SpeakHooks = {
  onSentence?: (sentence: string) => void
  onWord?: (sentence: string, charIndex: number, charLength: number) => void
  onEnd?: () => void
}

/**
 * Speaks text sentence by sentence. Returns a cancel function. Resolves `onEnd` when finished or
 * cancelled. Without speech synthesis it still steps through the sentences at reading speed so the
 * captions and the dragon's mouth keep working.
 */
export function speak(text: string, opts: { voice: SpeechSynthesisVoice | null; rate: number; pitch: number; muted?: boolean }, hooks: SpeakHooks): () => void {
  const queue = sentences(text)
  let cancelled = false
  let timer: number | undefined
  const finish = () => {
    if (!cancelled) hooks.onEnd?.()
  }
  const next = (i: number) => {
    if (cancelled) return
    if (i >= queue.length) return finish()
    const sentence = queue[i]
    hooks.onSentence?.(sentence)
    if (!ttsSupported() || opts.muted) {
      // Silent mode: walk the words at ~3 per second so captions and lip-sync still play.
      const words = [...sentence.matchAll(/\S+/g)]
      let w = 0
      const tick = () => {
        if (cancelled) return
        if (w >= words.length) {
          timer = window.setTimeout(() => next(i + 1), 250)
          return
        }
        hooks.onWord?.(sentence, words[w].index ?? 0, words[w][0].length)
        w++
        timer = window.setTimeout(tick, 330 / opts.rate)
      }
      tick()
      return
    }
    const u = new SpeechSynthesisUtterance(sentence)
    if (opts.voice) u.voice = opts.voice
    u.rate = opts.rate
    u.pitch = opts.pitch
    u.onboundary = (e) => {
      if (e.name === 'word' || e.charLength) hooks.onWord?.(sentence, e.charIndex, e.charLength || 4)
    }
    let done = false
    const after = () => {
      if (done) return
      done = true
      window.clearTimeout(timer)
      next(i + 1)
    }
    u.onend = after
    u.onerror = after
    // Safety net: some voices never fire onend.
    timer = window.setTimeout(after, Math.max(4000, sentence.length * 120 / opts.rate))
    speechSynthesis.speak(u)
  }
  if (ttsSupported()) speechSynthesis.cancel()
  next(0)
  return () => {
    cancelled = true
    window.clearTimeout(timer)
    if (ttsSupported()) speechSynthesis.cancel()
    hooks.onEnd?.()
  }
}

// ---------------------------------------------------------------- listening

export type Listener = { stop: () => void; abort: () => void }

/**
 * Continuous recognition with interim results. Restarts itself when the browser ends a session early,
 * until stopped. `onText(final, interim)` gets everything heard so far.
 */
export function listen(hooks: { onText: (finalText: string, interim: string) => void; onError?: (message: string) => void; onActivity?: () => void }): Listener | null {
  const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!Ctor) return null
  let active = true
  let finalText = ''
  let rec: SpeechRecognition | null = null
  const start = () => {
    if (!active) return
    rec = new Ctor()
    rec.continuous = true
    rec.interimResults = true
    rec.lang = navigator.language?.startsWith('en') ? navigator.language : 'en-US'
    rec.onresult = (e: SpeechRecognitionEvent) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) finalText = `${finalText} ${r[0].transcript}`.replace(/\s+/g, ' ').trim()
        else interim += r[0].transcript
      }
      hooks.onActivity?.()
      hooks.onText(finalText, interim.trim())
    }
    rec.onerror = (e: SpeechRecognitionErrorEvent) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        active = false
        hooks.onError?.('The microphone is blocked. Allow it in the browser (the icon in the address bar), or type your answers.')
      } else if (e.error === 'network') {
        hooks.onError?.("Speech recognition needs an internet connection in this browser. You can type instead.")
      }
    }
    rec.onend = () => {
      if (active) window.setTimeout(start, 150) // browsers end sessions after silence; keep listening
    }
    try {
      rec.start()
    } catch {
      /* already started */
    }
  }
  start()
  return {
    stop: () => {
      active = false
      try {
        rec?.stop()
      } catch {
        /* ignore */
      }
    },
    abort: () => {
      active = false
      try {
        rec?.abort()
      } catch {
        /* ignore */
      }
    },
  }
}

/** Live microphone level (0..1) for the meter on your tile. Returns a stop function. */
export async function micLevel(onLevel: (level: number) => void): Promise<{ stop: () => void; stream: MediaStream } | null> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    const ctx = new AudioContext()
    const source = ctx.createMediaStreamSource(stream)
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 512
    source.connect(analyser)
    const data = new Uint8Array(analyser.fftSize)
    let raf = 0
    const loop = () => {
      analyser.getByteTimeDomainData(data)
      let sum = 0
      for (const v of data) sum += ((v - 128) / 128) ** 2
      onLevel(Math.min(1, Math.sqrt(sum / data.length) * 4))
      raf = requestAnimationFrame(loop)
    }
    loop()
    return {
      stream,
      stop: () => {
        cancelAnimationFrame(raf)
        stream.getTracks().forEach((t) => t.stop())
        void ctx.close()
      },
    }
  } catch {
    return null
  }
}

// ---------------------------------------------------------------- ringtone

/** A soft two-tone ring, synthesized (no audio files). Returns a stop function. */
export function ringtone(): () => void {
  let ctx: AudioContext | null = null
  try {
    ctx = new AudioContext()
  } catch {
    return () => undefined
  }
  const ac = ctx
  let stopped = false
  const ring = () => {
    if (stopped) return
    const t = ac.currentTime
    for (const [offset, f] of [[0, 660], [0.16, 880], [0.42, 660], [0.58, 880]] as const) {
      const o = ac.createOscillator()
      const g = ac.createGain()
      o.type = 'sine'
      o.frequency.value = f
      g.gain.setValueAtTime(0.0001, t + offset)
      g.gain.exponentialRampToValueAtTime(0.09, t + offset + 0.02)
      g.gain.exponentialRampToValueAtTime(0.0001, t + offset + 0.15)
      o.connect(g).connect(ac.destination)
      o.start(t + offset)
      o.stop(t + offset + 0.17)
    }
  }
  ring()
  const id = window.setInterval(ring, 2200)
  return () => {
    stopped = true
    window.clearInterval(id)
    void ac.close()
  }
}

/** Short "call connected" and "call ended" blips. */
export function blip(kind: 'join' | 'leave') {
  try {
    const ac = new AudioContext()
    const t = ac.currentTime
    const notes = kind === 'join' ? [523, 784] : [784, 523]
    notes.forEach((f, i) => {
      const o = ac.createOscillator()
      const g = ac.createGain()
      o.type = 'sine'
      o.frequency.value = f
      g.gain.setValueAtTime(0.0001, t + i * 0.12)
      g.gain.exponentialRampToValueAtTime(0.08, t + i * 0.12 + 0.02)
      g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.12 + 0.2)
      o.connect(g).connect(ac.destination)
      o.start(t + i * 0.12)
      o.stop(t + i * 0.12 + 0.22)
    })
    window.setTimeout(() => void ac.close(), 800)
  } catch {
    /* no audio */
  }
}
