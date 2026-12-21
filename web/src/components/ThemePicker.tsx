import { api } from '../api'
import { sfx } from '../game/sfx'
import { applyTheme, THEMES, type Theme } from '../game/themes'
import { Icon } from './Icon'

/** JobQuest's own look (Day, Night, or Auto) up front; the other looks one click away (some palettes unlock with levels). */
export function ThemePicker({ current, level, onChanged }: { current: string; level: number; onChanged: () => void }) {
  const pick = (t: Theme) => {
    applyTheme(t.key)
    sfx.click()
    api.saveSettings({ theme: t.key }).then(onChanged)
  }
  const cards = (kind: Theme['kind']) =>
    THEMES.filter((t) => t.kind === kind).map((t) => {
      const locked = level < t.level
      return (
        <button key={t.key} className={`theme-card ${current === t.key ? 'on' : ''}`} disabled={locked} onClick={() => pick(t)}>
          <span className="theme-preview" style={{ background: t.swatch[0] }}>
            <span className="theme-preview-card" style={{ background: t.swatch[1], fontFamily: t.font, color: isDark(t.swatch[1]) ? '#e9ecf1' : '#1d2530' }}>
              Aa
            </span>
            <span className="theme-preview-btn" style={{ background: t.swatch[2] }} />
          </span>
          <strong>{t.name}</strong>
          <small>{t.blurb}</small>
          {locked && <span className="theme-lock">Level {t.level}</span>}
          {current === t.key && <span className="theme-lock on">In use</span>}
        </button>
      )
    })
  const other = THEMES.some((t) => t.kind !== 'field' && t.key === current)
  return (
    <div className="col" style={{ gap: 10 }}>
      <div className="theme-grid">{cards('field')}</div>
      <details className="more" open={other}>
        <summary>
          More looks <Icon name="chevron" size={16} />
        </summary>
        <div className="col" style={{ gap: 10, paddingTop: 6 }}>
          <div className="faint small">Plain looks, from JobQuest 0.8 to 0.13.</div>
          <div className="theme-grid">{cards('calm')}</div>
          <div className="faint small" style={{ marginTop: 6 }}>Playful table styles, free for everyone.</div>
          <div className="theme-grid">{cards('style')}</div>
          <div className="faint small" style={{ marginTop: 6 }}>
            Classic palettes: recolors of the original look. More unlock as you level up.
          </div>
          <div className="theme-grid">{cards('palette')}</div>
        </div>
      </details>
    </div>
  )
}

/** Is a #rrggbb color dark (so the preview's sample text should be light)? */
function isDark(hex: string) {
  const n = parseInt(hex.replace('#', ''), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255]
  return r * 0.299 + g * 0.587 + b * 0.114 < 140
}
