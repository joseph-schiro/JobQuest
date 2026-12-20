import { useEffect, useRef, useState } from 'react'
import { api, type VoiceStatus } from '../api'
import { sayLine, type Character } from '../call/speech'
import { Icon } from './Icon'
import './Voices.css'

/** Settings → Voices: natural voices made on this computer, one per character, each with a preview. */
export function VoiceSettings() {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [playing, setPlaying] = useState<string | null>(null)
  const stop = useRef<(() => void) | null>(null)

  const load = () => api.voice().then(setStatus)
  useEffect(() => {
    load()
    return () => stop.current?.()
  }, [])
  // While the model downloads and loads, check back every few seconds.
  const loading = status?.state === 'loading'
  useEffect(() => {
    if (!loading) return
    const t = window.setInterval(load, 2500)
    return () => window.clearInterval(t)
  }, [loading])
  if (!status) return null
  if (status.state === 'missing') return null

  const play = (character: Character, voice: string) => {
    stop.current?.()
    const key = `${character}:${voice}`
    if (playing === key) return setPlaying(null)
    setPlaying(key)
    stop.current = sayLine('', character, voice, () => setPlaying((p) => (p === key ? null : p)))
  }
  const choose = async (character: string, voice: string) => {
    await api.saveSettings({ voices: { [character]: voice } })
    load()
  }
  const natural = status.engine !== 'browser'

  return (
    <section className="panel col voice-settings">
      <h3>Voices</h3>
      <p className="muted small" style={{ margin: 0 }}>
        The characters speak with natural voices made right here on your computer: nothing is sent anywhere, and no graphics card is needed.
      </p>
      <label className="check">
        <input type="checkbox" checked={natural} onChange={(e) => api.saveSettings({ voice_engine: e.target.checked ? 'auto' : 'browser' }).then(load)} />
        <span>
          Use natural voices
          <small>Off: the browser’s built-in voices (they sound more robotic outside Microsoft Edge).</small>
        </span>
      </label>
      {natural && (
        <>
          <div className="faint small">
            {status.state === 'ready'
              ? 'Ready.'
              : status.state === 'loading'
                ? status.downloaded
                  ? 'Getting the voices ready…'
                  : 'Downloading the voices (about 200 MB, once)…'
                : status.state === 'error'
                  ? `The voices couldn’t load (${status.error}). The browser’s voices are used instead.`
                  : status.downloaded
                    ? 'They load when a character first speaks.'
                    : 'The voices download (about 200 MB, once) the first time a character speaks, or now:'}
            {status.state === 'idle' && !status.downloaded && (
              <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => api.prepareVoice().then(setStatus)}>
                <Icon name="download" size={14} /> Download now
              </button>
            )}
            {status.state === 'error' && (
              <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => api.prepareVoice().then(setStatus)}>
                Try again
              </button>
            )}
          </div>
          <ul className="voice-list">
            {Object.entries(status.characters).map(([key, c]) => (
              <li key={key}>
                <span className="voice-who">{c.label}</span>
                <select value={c.voice} onChange={(e) => choose(key, e.target.value)} aria-label={`Voice for ${c.label}`}>
                  {c.choices.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
                <button className="btn sm ghost" onClick={() => play(key as Character, c.voice)} disabled={status.state === 'loading'}>
                  <Icon name={playing === `${key}:${c.voice}` ? 'pause' : 'play'} size={14} /> {playing === `${key}:${c.voice}` ? 'Stop' : 'Hear it'}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
