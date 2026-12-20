// Calm mode: no particles, confetti or sound, and minimal animation. Remembered per browser.
const KEY = 'jq-calm'
let calm = read()

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

export function isCalm(): boolean {
  return calm || (typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
}

export function setCalm(value: boolean) {
  calm = value
  try {
    localStorage.setItem(KEY, value ? '1' : '0')
  } catch {
    /* private mode */
  }
  applyCalm()
}

export function applyCalm() {
  document.documentElement.classList.toggle('calm', calm)
}
