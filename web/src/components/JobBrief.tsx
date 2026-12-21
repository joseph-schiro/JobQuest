import { formatPay, SENIORITY_LABEL, WORK_MODE, type BriefCheck, type JobBrief as Brief } from '../api'
import { Icon } from './Icon'
import { WizardWorking } from './Wizard'
import './JobBrief.css'

/** The posting boiled down into boxes: pay, where, schedule, level, then requirements and the rest. */
export function JobBrief({
  brief,
  checks,
  skills,
  reading,
  flags = [],
}: {
  brief: Brief
  checks?: { must_have: BriefCheck[]; nice_to_have: BriefCheck[] }
  skills: string[]
  reading?: boolean
  flags?: string[]
}) {
  const pay = formatPay(brief.pay)
  const mode = WORK_MODE[brief.work_mode] ?? WORK_MODE.unclear
  const must = checks?.must_have ?? brief.must_have.map((text) => ({ text, status: 'unknown' as const, skill: null }))
  const nice = checks?.nice_to_have ?? brief.nice_to_have.map((text) => ({ text, status: 'unknown' as const, skill: null }))
  const have = must.filter((c) => c.status === 'have').length
  const known = skills.map((s) => s.toLowerCase())
  const onSheet = (tool: string) => known.some((k) => k === tool.toLowerCase() || k.includes(tool.toLowerCase()) || tool.toLowerCase().includes(k))

  return (
    <div className={`brief ${reading ? 'reading' : ''}`}>
      {brief.summary && <p className="brief-summary">{brief.summary}</p>}
      {flags.length > 0 && (
        <section className="bbox danger">
          <header>
            <span aria-hidden>🚩</span> Watch out
          </header>
          <ul className="brief-list">
            {flags.map((f, i) => (
              <li key={i}>{f}</li>
            ))}
          </ul>
          <div className="faint small" style={{ marginTop: 6 }}>From the legitimacy check. See Fit &amp; legit for the full breakdown.</div>
        </section>
      )}

      <div className="brief-stats">
        <Tile icon="💰" label="Pay" value={pay ?? 'Not listed'} dim={!pay} tone={pay ? 'gold' : undefined} />
        <Tile icon={<Icon name={mode.icon} size={14} />} label="Where" value={mode.label} sub={brief.location} dim={brief.work_mode === 'unclear'} />
        <Tile icon="⏰" label="Schedule" value={brief.schedule || 'Not stated'} dim={!brief.schedule} />
        <Tile
          icon="🎖️"
          label="Level"
          value={SENIORITY_LABEL[brief.seniority] ?? (brief.seniority || 'Not stated')}
          sub={brief.experience}
          dim={!brief.seniority && !brief.experience}
        />
      </div>

      <div className="brief-grid">
        {must.length > 0 && (
          <Box icon="🛡️" title="Must have" wide aside={checks && <span className="req-score" title="Requirements that name a skill on your character sheet">{have}/{must.length} on your sheet</span>}>
            <Checklist items={must} />
          </Box>
        )}
        {nice.length > 0 && (
          <Box icon="✨" title="Nice to have">
            <Checklist items={nice} />
          </Box>
        )}
        {brief.responsibilities.length > 0 && (
          <Box icon="📋" title="What you'd do">
            <ul className="brief-list">
              {brief.responsibilities.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </Box>
        )}
        {brief.tools.length > 0 && (
          <Box icon="🛠️" title="Tools & tech">
            <div className="tool-chips">
              {brief.tools.map((t) => (
                <span key={t} className={`tool ${onSheet(t) ? 'have' : ''}`} title={onSheet(t) ? 'On your character sheet' : undefined}>
                  {onSheet(t) && '✓ '}
                  {t}
                </span>
              ))}
            </div>
          </Box>
        )}
        {brief.education && (
          <Box icon="🎓" title="Education">
            <div>{brief.education}</div>
          </Box>
        )}
        {brief.benefits.length > 0 && (
          <Box icon="🎁" title="Perks">
            <ul className="brief-list">
              {brief.benefits.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          </Box>
        )}
        {brief.extras.length > 0 && (
          <Box icon="⚠️" title="Heads up" tone="warn">
            <ul className="brief-list">
              {brief.extras.map((x, i) => (
                <li key={i}>{x}</li>
              ))}
            </ul>
          </Box>
        )}
      </div>
      {!must.length && !brief.responsibilities.length && !reading && (
        <div className="info-box small">This posting doesn't spell out its requirements in a way JobQuest could pick apart. The full posting tab has everything.</div>
      )}
      <div className="brief-source faint small">
        {reading ? (
          <WizardWorking task="brief" size={40} note="(filling in these boxes from the whole posting)" />
        ) : brief.source === 'ai' ? (
          <>✨ Brief written by AI{brief.model ? ` (${brief.model})` : ''} from the full posting. Check the posting for the fine print.</>
        ) : (
          <>⚡ Quick brief pulled from the posting's own headings.</>
        )}
      </div>
    </div>
  )
}

function Tile({ icon, label, value, sub, dim, tone }: { icon: React.ReactNode; label: string; value: string; sub?: string; dim?: boolean; tone?: 'gold' }) {
  return (
    <div className={`tile ${dim ? 'dim' : ''} ${tone ?? ''}`}>
      <div className="tile-label">
        <span aria-hidden>{icon}</span> {label}
      </div>
      <div className="tile-value">{value}</div>
      {sub && <div className="tile-sub">{sub}</div>}
    </div>
  )
}

function Box({ icon, title, children, wide, aside, tone }: { icon: string; title: string; children: React.ReactNode; wide?: boolean; aside?: React.ReactNode; tone?: 'warn' }) {
  return (
    <section className={`bbox ${wide ? 'wide' : ''} ${tone ?? ''}`}>
      <header>
        <span aria-hidden>{icon}</span> {title}
        {aside && <span className="spacer" />}
        {aside}
      </header>
      {children}
    </section>
  )
}

function Checklist({ items }: { items: BriefCheck[] }) {
  return (
    <ul className="checklist">
      {items.map((c, i) => (
        <li key={i} className={c.status} title={c.status === 'have' ? `On your sheet: ${c.skill}` : c.status === 'gap' ? 'The fit review flagged this as a gap' : undefined}>
          <span className="mark" aria-label={c.status}>{c.status === 'have' ? '✓' : c.status === 'gap' ? '!' : '•'}</span>
          <span>{c.text}</span>
        </li>
      ))}
    </ul>
  )
}

/** The original posting, made readable: headings, bullet lists and paragraphs. */
export function PostingText({ text }: { text: string }) {
  if (!text.trim()) return <p className="muted">The source didn't include a description. Open the posting to read it there.</p>
  // Postings that arrive as one long run-on: give inline ALL-CAPS headings their own line.
  const prepared = text.replace(/([.!?])\s+([A-Z][A-Z &/,'-]{8,60}[A-Z])\s+(?=[A-Z])/g, '$1\n$2\n')
  const blocks: { kind: 'h' | 'p' | 'ul'; lines: string[] }[] = []
  for (const raw of prepared.split('\n')) {
    const line = raw.trim()
    if (!line) continue
    const words = line.split(/\s+/).length
    const heading = words <= 8 && line.length <= 70 && !/[.!?,;]$/.test(line)
    const last = blocks[blocks.length - 1]
    if (heading && !(last?.kind === 'ul' && words >= 3)) blocks.push({ kind: 'h', lines: [line.replace(/:$/, '')] })
    else if (words <= 45 && last && (last.kind === 'h' || last.kind === 'ul')) {
      if (last.kind === 'ul') last.lines.push(line)
      else blocks.push({ kind: 'ul', lines: [line] })
    } else if (line.length > 700) {
      // A wall of text: break it into readable paragraphs of a few sentences.
      const sentences = line.match(/[^.!?]+[.!?]+(\s|$)|[^.!?]+$/g) ?? [line]
      for (let i = 0; i < sentences.length; i += 3) blocks.push({ kind: 'p', lines: [sentences.slice(i, i + 3).join('').trim()] })
    } else blocks.push({ kind: 'p', lines: [line] })
  }
  return (
    <div className="posting">
      {blocks.map((b, i) =>
        b.kind === 'h' ? (
          <h4 key={i}>{b.lines[0]}</h4>
        ) : b.kind === 'ul' && b.lines.length > 1 ? (
          <ul key={i}>
            {b.lines.map((l, j) => (
              <li key={j}>{l.replace(/^[•\-–*·●▪◦]\s*/, '')}</li>
            ))}
          </ul>
        ) : (
          <p key={i}>{b.lines[0]}</p>
        ),
      )}
    </div>
  )
}
