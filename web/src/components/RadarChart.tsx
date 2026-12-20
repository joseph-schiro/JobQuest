import type { Attribute } from '../api'

const ABBR: Record<string, string> = {
  'Technical Mastery': 'TEC',
  'Problem Solving': 'PRB',
  Communication: 'COM',
  Leadership: 'LDR',
  Adaptability: 'ADP',
  'Domain Expertise': 'DOM',
}

/** Hexagonal stat radar, like a fighting-game character select screen. */
export function RadarChart({ attributes, size = 260 }: { attributes: Attribute[]; size?: number }) {
  const n = attributes.length
  const c = size / 2
  const r = size / 2 - 34
  const point = (i: number, v: number) => {
    const angle = (Math.PI * 2 * i) / n - Math.PI / 2
    return [c + Math.cos(angle) * r * v, c + Math.sin(angle) * r * v] as const
  }
  const ring = (v: number) => attributes.map((_, i) => point(i, v).join(',')).join(' ')
  const shape = attributes.map((a, i) => point(i, Math.max(0.04, a.score / 100)).join(',')).join(' ')

  return (
    <svg viewBox={`0 0 ${size} ${size}`} width="100%" style={{ maxWidth: size }} role="img" aria-label="Attribute radar chart">
      <defs>
        <linearGradient id="radarFill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#f5c04a" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#8b5cf6" stopOpacity="0.45" />
        </linearGradient>
      </defs>
      {[0.25, 0.5, 0.75, 1].map((v) => (
        <polygon key={v} points={ring(v)} fill="none" stroke="var(--border)" strokeWidth={v === 1 ? 1.5 : 1} />
      ))}
      {attributes.map((_, i) => {
        const [x, y] = point(i, 1)
        return <line key={i} x1={c} y1={c} x2={x} y2={y} stroke="var(--border)" />
      })}
      <polygon points={shape} fill="url(#radarFill)" stroke="var(--gold)" strokeWidth={2} />
      {attributes.map((a, i) => {
        const [x, y] = point(i, Math.max(0.04, a.score / 100))
        return <circle key={a.name} cx={x} cy={y} r={3.5} fill="#f5c04a" />
      })}
      {attributes.map((a, i) => {
        const [x, y] = point(i, 1.2)
        return (
          <text key={a.name} x={x} y={y} textAnchor="middle" dominantBaseline="middle" fill="var(--text)" fontSize="11" fontWeight="700">
            <tspan x={x} dy="-0.4em">{ABBR[a.name] ?? a.name.slice(0, 3).toUpperCase()}</tspan>
            <tspan x={x} dy="1.2em" fill="#f5c04a">{a.score}</tspan>
          </text>
        )
      })}
    </svg>
  )
}
