// Themes. "Calm" looks are the default: quiet, airy, easy on the eyes, with "auto" following the computer's
// light or dark setting. "Table styles" are full playful looks anyone can pick; "classic palettes" recolor the
// original Midnight look and unlock as you level up. See calm-theme.css, styles.css and themes.css.
import './themes.css'
import './styles.css'
import './calm-theme.css'

export type Theme = {
  key: string
  name: string
  level: number
  kind: 'calm' | 'style' | 'palette'
  swatch: [string, string, string]
  blurb: string
  font?: string // preview font for the picker card
}

export const DEFAULT_THEME = 'auto'

export const THEMES: Theme[] = [
  { key: 'auto', name: 'Auto', level: 1, kind: 'calm', swatch: ['#f5f6f8', '#ffffff', '#2e7d6f'], blurb: 'Calm, light or dark to match your computer.', font: "'Inter Variable'" },
  { key: 'calm', name: 'Calm Day', level: 1, kind: 'calm', swatch: ['#f5f6f8', '#ffffff', '#2e7d6f'], blurb: 'Soft and light. Easy on the eyes.', font: "'Inter Variable'" },
  { key: 'calm-night', name: 'Calm Night', level: 1, kind: 'calm', swatch: ['#13161b', '#1e232a', '#5fb5a3'], blurb: 'Soft and dark, for evenings.', font: "'Inter Variable'" },
  { key: 'tabletop', name: 'Tabletop', level: 1, kind: 'style', swatch: ['#1c4a37', '#fff4dc', '#ffcf4a'], blurb: 'Green felt, walnut and chunky cards.', font: "'Lilita One'" },
  { key: 'cozy', name: 'Cozy Storybook', level: 1, kind: 'style', swatch: ['#f6efe1', '#7fae66', '#a8721a'], blurb: 'Warm parchment for gentle days.', font: "'Fraunces Variable'" },
  { key: 'bouncy', name: 'Bright & Bouncy', level: 1, kind: 'style', swatch: ['#ffffff', '#7c4dff', '#58cc02'], blurb: 'Bright, bold and springy.', font: "'Baloo 2 Variable'" },
  { key: 'arcane', name: 'Arcane Glass', level: 1, kind: 'style', swatch: ['#07070d', '#7a5cff', '#f2c766'], blurb: 'Sleek night glass, thin gold.', font: "'Inter Variable'" },
  { key: 'midnight', name: 'Midnight Keep', level: 1, kind: 'palette', swatch: ['#0e0b1a', '#8b5cf6', '#f5c04a'], blurb: 'The original JobQuest look.', font: "'Cinzel'" },
  { key: 'emerald', name: 'Emerald Grove', level: 3, kind: 'palette', swatch: ['#08140f', '#34d399', '#f5c04a'], blurb: 'Calm greens for steady days.', font: "'Cinzel'" },
  { key: 'crimson', name: 'Crimson Keep', level: 5, kind: 'palette', swatch: ['#160a0e', '#f43f5e', '#f5c04a'], blurb: 'For the bold.', font: "'Cinzel'" },
  { key: 'frost', name: 'Frost Peak', level: 8, kind: 'palette', swatch: ['#0a1018', '#38bdf8', '#f5c04a'], blurb: 'Cool, clear and focused.', font: "'Cinzel'" },
  { key: 'golden', name: 'Golden Age', level: 12, kind: 'palette', swatch: ['#141008', '#f59e0b', '#fde047'], blurb: 'You have earned the shine.', font: "'Cinzel'" },
]

const CACHE = 'jq-theme'
const darkQuery = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null
let following = false // "auto" is in force and listening for the computer's light/dark switch

function paint(key: string) {
  if (key === 'midnight') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = key
}

function followSystem() {
  paint(darkQuery?.matches ? 'calm-night' : 'calm')
}

export function applyTheme(key: string | undefined) {
  const theme = THEMES.find((t) => t.key === key) ?? THEMES.find((t) => t.key === DEFAULT_THEME)!
  if (theme.key === 'auto') {
    followSystem()
    if (!following && darkQuery) {
      darkQuery.addEventListener('change', () => following && followSystem())
    }
    following = true
  } else {
    following = false
    paint(theme.key)
  }
  try {
    localStorage.setItem(CACHE, theme.key) // so the next launch paints in the right theme before settings load
  } catch {
    /* private mode */
  }
}

/** Apply the last-used theme immediately at startup (avoids a flash of the wrong colors). */
export function applyCachedTheme() {
  let key: string | null = null
  try {
    key = localStorage.getItem(CACHE)
  } catch {
    /* private mode */
  }
  applyTheme(key ?? DEFAULT_THEME)
}

/** Themes newly available at exactly this level (for the level-up announcement). */
export function unlockedAt(level: number): Theme[] {
  return THEMES.filter((t) => t.level === level && t.level > 1)
}
