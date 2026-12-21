// The game-feel layer: particle bursts, floating "+XP", quest/achievement banners and the level-up
// celebration. Mounted once; anything can call burst()/floatText()/confetti().
import { useEffect, useRef, useState } from 'react'
import { Icon } from '../components/Icon'
import type { Reward } from '../api'
import { useServerEvents } from '../events'
import { sfx } from './sfx'
import { unlockedAt } from './themes'
import { isCalm } from './calm'
import './fx.css'

type Particle = { x: number; y: number; vx: number; vy: number; life: number; max: number; color: string; size: number; spin: number; rot: number; shape: 'dot' | 'square' | 'star' }
type Floater = { id: number; text: string; x: number; y: number; cls: string }
/** Milestones that deserve a stamp on the page (reward kinds from services/game.py). */
const STAMPS: Record<string, string> = { job_applied: 'Applied!', status_interviewing: 'Interview!', status_offer: 'Offer!' }

type Banner = { id: number; icon: string; title: string; body: string; kind: 'quest' | 'achievement' }

const particles: Particle[] = []
let floaterSink: ((f: Floater) => void) | null = null
let wake: (() => void) | null = null
let nextId = 1

export const RARITY_COLORS: Record<string, string[]> = {
  Common: ['#a39c89', '#d3c4a6'],
  Uncommon: ['#3a7434', '#7fc06b', '#dcead0'],
  Rare: ['#2b6a9b', '#7db9e6', '#dce8f2'],
  Epic: ['#86508a', '#cf9bda', '#eeddeb'],
  Legendary: ['#e8b13a', '#f2c04e', '#f8e6b8', '#b4432a'],
  gold: ['#e8b13a', '#f2c04e', '#f8e6b8'],
  bad: ['#b4432a', '#f07a5c'],
}

/** A burst of particles from a point (screen coordinates). */
export function burst(x: number, y: number, colors: string[] = RARITY_COLORS.gold, count = 26, power = 1) {
  if (isCalm()) return
  for (let i = 0; i < count; i++) {
    const a = Math.random() * Math.PI * 2
    const speed = (2 + Math.random() * 5) * power
    particles.push({
      x, y, vx: Math.cos(a) * speed, vy: Math.sin(a) * speed - 2 * power, life: 0, max: 40 + Math.random() * 30,
      color: colors[i % colors.length], size: 2 + Math.random() * 4, spin: (Math.random() - 0.5) * 0.3, rot: 0,
      shape: i % 5 === 0 ? 'star' : i % 2 ? 'square' : 'dot',
    })
  }
  wake?.()
}

/** Confetti from the top of the screen. */
export function confetti(colors: string[] = [...RARITY_COLORS.Legendary, ...RARITY_COLORS.Uncommon, '#2b6a9b'], count = 140) {
  if (isCalm()) return
  const w = window.innerWidth
  for (let i = 0; i < count; i++) {
    particles.push({
      x: Math.random() * w, y: -20 - Math.random() * 200, vx: (Math.random() - 0.5) * 3, vy: 2 + Math.random() * 3,
      life: 0, max: 160 + Math.random() * 80, color: colors[i % colors.length], size: 4 + Math.random() * 5,
      spin: (Math.random() - 0.5) * 0.4, rot: Math.random() * 6, shape: 'square',
    })
  }
  wake?.()
}

/** Floating text (e.g. "+20 XP") that drifts up and fades. Defaults to just above your level chip. */
export function floatText(text: string, x?: number, y?: number, cls = 'xp') {
  const box = document.querySelector('.sidebar .me-chip')?.getBoundingClientRect()
  const anchor = box && box.width > 0 ? box : null // the sidebar is hidden on phones
  floaterSink?.({
    id: nextId++, text, cls,
    x: x ?? (anchor ? anchor.left + anchor.width / 2 : window.innerWidth / 2),
    y: y ?? (anchor ? anchor.top - 14 : 80),
  })
}

function drawStar(c: CanvasRenderingContext2D, r: number) {
  c.beginPath()
  for (let i = 0; i < 10; i++) {
    const rad = i % 2 ? r / 2.4 : r
    const a = (i * Math.PI) / 5
    c.lineTo(Math.cos(a) * rad, Math.sin(a) * rad)
  }
  c.closePath()
  c.fill()
}

export function GameFX() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [floaters, setFloaters] = useState<Floater[]>([])
  const [banners, setBanners] = useState<Banner[]>([])
  const [stamp, setStamp] = useState<{ id: number; text: string; kind: string } | null>(null)
  const [levelUp, setLevelUp] = useState<{ level: number; title: string } | null>(null)

  useEffect(() => {
    floaterSink = (f) => {
      setFloaters((all) => [...all.slice(-6), f])
      setTimeout(() => setFloaters((all) => all.filter((x) => x.id !== f.id)), 1600)
    }
    const el = canvas.current!
    const c = el.getContext('2d')!
    let raf = 0
    let running = false
    const resize = () => {
      el.width = window.innerWidth * devicePixelRatio
      el.height = window.innerHeight * devicePixelRatio
      c.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
    }
    resize()
    window.addEventListener('resize', resize)
    const tick = () => {
      c.clearRect(0, 0, el.width, el.height)
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i]
        p.life++
        p.vy += p.shape === 'square' && p.max > 120 ? 0.03 : 0.18
        p.vx *= 0.985
        p.x += p.vx
        p.y += p.vy
        p.rot += p.spin
        const alpha = Math.max(0, 1 - p.life / p.max)
        if (alpha <= 0 || p.y > window.innerHeight + 40) {
          particles.splice(i, 1)
          continue
        }
        c.save()
        c.globalAlpha = alpha
        c.fillStyle = p.color
        c.translate(p.x, p.y)
        c.rotate(p.rot)
        if (p.shape === 'star') drawStar(c, p.size * 1.4)
        else if (p.shape === 'square') c.fillRect(-p.size / 2, -p.size / 3, p.size, p.size * 0.66)
        else {
          c.beginPath()
          c.arc(0, 0, p.size / 2, 0, Math.PI * 2)
          c.fill()
        }
        c.restore()
      }
      if (particles.length) raf = requestAnimationFrame(tick)
      else running = false
    }
    wake = () => {
      if (!running) {
        running = true
        raf = requestAnimationFrame(tick)
      }
    }
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
      floaterSink = null
      wake = null
    }
  }, [])

  useServerEvents((e) => {
    if (e.type !== 'xp') return
    const r = e.data as unknown as Reward & { kind: string }
    // The big steps get an ink stamp: you did the hard part.
    const stampText = STAMPS[r.kind]
    if (stampText && r.xp_gained > 0 && !isCalm()) { // once per job: moving a card back and forth doesn't stamp again
      const id = nextId++
      setStamp({ id, text: stampText, kind: r.kind })
      setTimeout(() => setStamp((s) => (s?.id === id ? null : s)), 1500)
    }
    // After a rejection or a closed application: acknowledge it quietly. No confetti, no pop-up over the kind words.
    const gentle = r.kind === 'rejection_logged' || r.kind === 'loop_closed'
    if (r.xp_gained > 0) {
      floatText(`+${r.xp_gained} XP`)
      if (!r.level_up && !r.quests?.length && !r.achievements?.length) sfx.xp()
    }
    const add: Banner[] = []
    r.quests?.forEach((q) => add.push({ id: nextId++, icon: '📜', title: 'Quest complete!', body: q, kind: 'quest' }))
    r.achievements?.forEach((a) => add.push({ id: nextId++, icon: a.icon, title: 'Achievement unlocked', body: a.title, kind: 'achievement' }))
    if (add.length) {
      if (gentle) sfx.xp()
      else if (r.achievements?.length) {
        sfx.achievement()
        confetti(undefined, 70)
      } else sfx.cheer()
      setBanners((b) => [...b, ...add].slice(-3))
      add.forEach((b) => setTimeout(() => setBanners((all) => all.filter((x) => x.id !== b.id)), 4200))
    }
    if (r.level_up && gentle) {
      const banner: Banner = { id: nextId++, icon: '⭐', title: `Level ${r.level_up.level}`, body: r.level_up.title, kind: 'quest' }
      setBanners((all) => [...all, banner].slice(-3))
      setTimeout(() => setBanners((all) => all.filter((x) => x.id !== banner.id)), 4200)
    } else if (r.level_up) {
      setLevelUp(r.level_up)
      sfx.levelUp()
      confetti()
    }
  })

  return (
    <>
      <canvas ref={canvas} className="fx-canvas" aria-hidden />
      <div className="fx-floaters" aria-hidden>
        {floaters.map((f) => (
          <span key={f.id} className={`fx-float ${f.cls}`} style={{ left: f.x, top: f.y }}>
            {f.text}
          </span>
        ))}
      </div>
      <div className="fx-banners" aria-live="polite">
        {banners.map((b) => (
          <div key={b.id} className={`fx-banner ${b.kind}`}>
            <span className={`fx-banner-icon ${b.kind}`}>
              <Icon name={b.kind === 'achievement' ? 'trophy' : b.title.startsWith('Level') ? 'star' : 'scroll'} size={22} />
            </span>
            <div>
              <div className="fx-banner-title">{b.title}</div>
              <div className="fx-banner-body">{b.body}</div>
            </div>
          </div>
        ))}
      </div>
      {stamp && (
        <div className={`fx-stamp ${stamp.kind}`} key={stamp.id} aria-hidden>
          <span>{stamp.text}</span>
        </div>
      )}
      {levelUp && (
        <div className="levelup" role="dialog" aria-label="Level up" onClick={() => setLevelUp(null)}>
          <div className="levelup-card" onClick={(e) => e.stopPropagation()}>
            <div className="levelup-rays" aria-hidden />
            <div className="levelup-kicker">Level up</div>
            <div className="levelup-num">{levelUp.level}</div>
            <div className="levelup-title">You are now a <strong>{levelUp.title}</strong></div>
            {unlockedAt(levelUp.level).map((t) => (
              <div key={t.key} className="levelup-unlock">New look unlocked: <strong>{t.name}</strong> (in Settings)</div>
            ))}
            <p className="muted small">Every small step counted. Keep going at your own pace.</p>
            <button className="btn primary" autoFocus onClick={() => setLevelUp(null)}>
              Onward
            </button>
          </div>
        </div>
      )}
    </>
  )
}
