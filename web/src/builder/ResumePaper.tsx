import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { BuilderData, BuilderJob } from '../api'

/** One line of the page you can click and change. Commits when you leave it (or press Enter on one-liners). */
function Line({
  value,
  placeholder,
  onCommit,
  className = '',
  multiline = false,
  disabled = false,
  label,
}: {
  value: string
  placeholder: string
  onCommit: (v: string) => void
  className?: string
  multiline?: boolean
  disabled?: boolean
  label?: string
}) {
  const [v, setV] = useState(value)
  const area = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    setV(value)
  }, [value])
  useLayoutEffect(() => {
    const el = area.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [v])
  const commit = () => {
    if (v.trim() !== value.trim()) onCommit(v.trim())
  }
  const common = {
    className: `rp-field ${className}`,
    value: v,
    placeholder,
    disabled,
    'aria-label': label ?? placeholder,
    onBlur: commit,
  }
  return multiline ? (
    <textarea {...common} ref={area} rows={1} onChange={(e) => setV(e.target.value)} />
  ) : (
    <input
      {...common}
      size={Math.max(4, (v || placeholder).length)}
      onChange={(e) => setV(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
      }}
    />
  )
}

/** The resume as it's being written: a real-looking page, every line editable, held-back lines shown with why. */
export function ResumePaper({ data, years, editable, focusJob, onChange }: { data: BuilderData; years: number | null; editable: boolean; focusJob?: number; onChange: (d: BuilderData) => void }) {
  const c = data.contact
  const set = (patch: Partial<BuilderData>) => onChange({ ...data, ...patch })
  const setJob = (i: number, patch: Partial<BuilderJob>) => set({ jobs: data.jobs.map((j, k) => (k === i ? { ...j, ...patch } : j)) })
  const focusRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    focusRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [focusJob, data.jobs.length])
  const off = !editable

  return (
    <article className="rp-paper" aria-label="Your resume">
      <Line className="rp-name" value={c.name} placeholder="Your name" disabled={off} onCommit={(name) => set({ contact: { ...c, name } })} />
      <div className="rp-contact">
        <Line value={c.location} placeholder="City, ST" disabled={off} onCommit={(location) => set({ contact: { ...c, location } })} />
        <span>·</span>
        <Line value={c.phone} placeholder="Phone" disabled={off} onCommit={(phone) => set({ contact: { ...c, phone } })} />
        <span>·</span>
        <Line value={c.email} placeholder="Email" disabled={off} onCommit={(email) => set({ contact: { ...c, email } })} />
      </div>
      {(data.headline || editable) && <Line className="rp-headline" value={data.headline} placeholder="A one-line headline (optional)" disabled={off} onCommit={(headline) => set({ headline })} />}

      <h4>Summary</h4>
      <Line multiline value={data.summary} placeholder="A short summary. Mossworth writes one near the end, or type your own." disabled={off} onCommit={(summary) => set({ summary })} />

      <h4>Skills</h4>
      <Line
        multiline
        value={data.skills.join(' · ')}
        placeholder="Skills show up here (separate them with ·)"
        disabled={off}
        onCommit={(v) => set({ skills: v.split(/\s*[·,|]\s*/).filter(Boolean) })}
      />

      <h4>
        Experience{years ? <span className="rp-years"> · {years} years</span> : null}
      </h4>
      {data.jobs.length === 0 && <p className="rp-empty">Your jobs appear here as you tell Mossworth about them.</p>}
      {data.jobs.map((j, i) => (
        <div key={i} className={`rp-job ${focusJob === i ? 'focus' : ''}`} ref={focusJob === i ? focusRef : undefined}>
          <div className="rp-role">
            <Line className="rp-title" value={j.title} placeholder="Job title" disabled={off} onCommit={(title) => setJob(i, { title })} />
            <span className="rp-sep">—</span>
            <Line value={j.company} placeholder="Employer" disabled={off} onCommit={(company) => setJob(i, { company })} />
            {(j.location || editable) && <span className="rp-sep">,</span>}
            {(j.location || editable) && <Line className="rp-place" value={j.location} placeholder="City, ST" disabled={off} onCommit={(location) => setJob(i, { location })} />}
            <span className="rp-dates">
              <Line value={j.start} placeholder="Start" disabled={off} onCommit={(start) => setJob(i, { start })} />
              <span>–</span>
              <Line value={j.end} placeholder="End" disabled={off} onCommit={(end) => setJob(i, { end })} />
            </span>
          </div>
          <ul>
            {j.bullets.map((b, k) => (
              <li key={k} className={b.on ? '' : 'off'}>
                <Line
                  multiline
                  value={b.text}
                  placeholder="What you did"
                  disabled={off}
                  onCommit={(text) => setJob(i, { bullets: text ? j.bullets.map((x, n) => (n === k ? { ...x, text, flag: '' } : x)) : j.bullets.filter((_, n) => n !== k) })}
                />
                {editable && (
                  <button
                    type="button"
                    className="rp-toggle"
                    onClick={() => setJob(i, { bullets: j.bullets.map((x, n) => (n === k ? { ...x, on: !x.on } : x)) })}
                    title={b.on ? 'Leave this line off the resume' : 'Put this line on the resume'}
                    aria-label={b.on ? 'Leave this line out' : 'Use this line'}
                  >
                    {b.on ? '✓' : '+'}
                  </button>
                )}
                {!b.on && b.flag && <small className="rp-flag">Held back: {b.flag}. Fix it or switch it on if it’s true.</small>}
              </li>
            ))}
          </ul>
          {editable && (
            <button type="button" className="rp-add" onClick={() => setJob(i, { bullets: [...j.bullets, { text: 'Something else you did', on: true, flag: '' }] })}>
              + Add a line
            </button>
          )}
        </div>
      ))}

      <h4>Education</h4>
      {data.education.length === 0 && <p className="rp-empty">School, courses and training go here.</p>}
      {data.education.map((e, i) => (
        <div key={i} className="rp-school">
          <Line value={e.degree} placeholder="Diploma, degree or course" disabled={off} onCommit={(degree) => set({ education: data.education.map((x, k) => (k === i ? { ...x, degree } : x)) })} />
          <span className="rp-sep">,</span>
          <Line value={e.school} placeholder="School" disabled={off} onCommit={(school) => set({ education: data.education.map((x, k) => (k === i ? { ...x, school } : x)) })} />
          <span className="rp-dates">
            <Line value={e.year} placeholder="Year" disabled={off} onCommit={(year) => set({ education: data.education.map((x, k) => (k === i ? { ...x, year } : x)) })} />
          </span>
        </div>
      ))}

      {(data.certifications.length > 0 || editable) && (
        <>
          <h4>Certifications</h4>
          <Line
            multiline
            value={data.certifications.join('\n')}
            placeholder="Licenses and certificates, one per line"
            disabled={off}
            onCommit={(v) => set({ certifications: v.split('\n').map((x) => x.trim()).filter(Boolean) })}
          />
        </>
      )}
    </article>
  )
}
