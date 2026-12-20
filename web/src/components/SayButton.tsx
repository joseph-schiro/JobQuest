import { useEffect, useRef, useState } from 'react'
import { sayLine, type Character } from '../call/speech'
import { Icon } from './Icon'
import './Voices.css'

/** "Hear it": a character reads one line aloud in their own voice. */
export function SayButton({ text, character, label = 'Hear it' }: { text: string; character: Character; label?: string }) {
  const [on, setOn] = useState(false)
  const stop = useRef<(() => void) | null>(null)
  useEffect(() => {
    return () => stop.current?.()
  }, [])
  return (
    <button
      type="button"
      className={`say-btn ${on ? 'on' : ''}`}
      aria-label={on ? 'Stop' : label}
      onClick={() => {
        if (on) {
          stop.current?.()
          setOn(false)
          return
        }
        setOn(true)
        stop.current = sayLine(text, character, undefined, () => setOn(false))
      }}
    >
      <Icon name={on ? 'pause' : 'play'} size={12} /> {on ? 'Stop' : label}
    </button>
  )
}
