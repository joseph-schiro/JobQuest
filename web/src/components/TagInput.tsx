import { useState } from 'react'
import { Icon, type IconName } from './Icon'

/** Chips with an input; Enter or comma adds. Optional suggestions shown as toggleable chips. */
export function TagInput({
  value,
  onChange,
  placeholder,
  suggestions = [],
}: {
  value: string[]
  onChange: (v: string[]) => void
  placeholder?: string
  suggestions?: string[]
}) {
  const [draft, setDraft] = useState('')
  const add = (raw: string) => {
    const items = raw.split(',').map((s) => s.trim()).filter(Boolean)
    const next = [...value]
    for (const item of items) if (!next.some((v) => v.toLowerCase() === item.toLowerCase())) next.push(item)
    onChange(next)
    setDraft('')
  }
  const remaining = suggestions.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()))

  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="row" style={{ gap: 6 }}>
        {value.map((v) => (
          <span className="chip" key={v}>
            {v}
            <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))}>
              ×
            </button>
          </span>
        ))}
      </div>
      <input
        type="text"
        value={draft}
        placeholder={placeholder ?? 'Type and press Enter'}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if ((e.key === 'Enter' || e.key === ',') && draft.trim()) {
            e.preventDefault()
            add(draft)
          } else if (e.key === 'Backspace' && !draft && value.length) {
            onChange(value.slice(0, -1))
          }
        }}
        onBlur={() => draft.trim() && add(draft)}
      />
      {remaining.length > 0 && (
        <div className="row" style={{ gap: 6 }}>
          <span className="faint small">Suggestions:</span>
          {remaining.map((s) => (
            <span className="chip toggle" key={s} onClick={() => onChange([...value, s])}>
              + {s}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export function ToggleChips({
  options,
  value,
  onChange,
}: {
  options: { value: string; label: string; icon?: IconName }[]
  value: string[]
  onChange: (v: string[]) => void
}) {
  return (
    <div className="row" style={{ gap: 8 }}>
      {options.map((o) => {
        const on = value.includes(o.value)
        return (
          <span
            key={o.value}
            className={`chip toggle ${on ? 'on' : ''}`}
            role="checkbox"
            aria-checked={on}
            tabIndex={0}
            onClick={() => onChange(on ? value.filter((v) => v !== o.value) : [...value, o.value])}
            onKeyDown={(e) => e.key === ' ' && (e.preventDefault(), onChange(on ? value.filter((v) => v !== o.value) : [...value, o.value]))}
          >
            {o.icon && <Icon name={o.icon} size={14} />}
            {o.label}
          </span>
        )
      })}
    </div>
  )
}
