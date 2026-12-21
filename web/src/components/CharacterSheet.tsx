import type { Analysis, GameSummary, Skill } from '../api'
import { Icon, type IconName } from './Icon'
import { RadarChart } from './RadarChart'
import './CharacterSheet.css'

const PERK_ICON: Record<string, IconName> = { certification: 'trophy', clearance: 'lock', education: 'scroll', language: 'globe', trait: 'star' }
const DEMAND_LABEL: Record<string, string> = { high: '🔥 High demand', medium: '◆ Steady demand', low: '· Low demand' }

function powerTier(avg: number): { tier: string; label: string } {
  if (avg >= 85) return { tier: 'S', label: 'Exceptional' }
  if (avg >= 72) return { tier: 'A', label: 'Formidable' }
  if (avg >= 60) return { tier: 'B', label: 'Seasoned' }
  if (avg >= 45) return { tier: 'C', label: 'Capable' }
  return { tier: 'D', label: 'Rising' }
}

function groupSkills(skills: Skill[]): [string, Skill[]][] {
  const groups = new Map<string, Skill[]>()
  for (const s of skills) {
    const key = s.category || 'General'
    groups.set(key, [...(groups.get(key) ?? []), s])
  }
  return [...groups.entries()].sort((a, b) => b[1].length - a[1].length)
}

export function CharacterSheet({ analysis, game }: { analysis: Analysis; game?: GameSummary | null }) {
  const { sheet, research } = analysis
  const avg = Math.round(sheet.attributes.reduce((t, a) => t + a.score, 0) / Math.max(1, sheet.attributes.length))
  const power = powerTier(avg)
  const xpPct = game ? ((game.xp - game.level_floor) / Math.max(1, game.level_ceiling - game.level_floor)) * 100 : 0

  return (
    <article className="sheet">
      <header className="sheet-head">
        <div className="sigil" aria-hidden>
          <span>{sheet.name.trim().charAt(0) || '?'}</span>
        </div>
        <div className="sheet-id">
          <div className="sheet-name">{sheet.name}</div>
          <div className="sheet-class">{sheet.character_class}</div>
          <div className="muted">{sheet.headline}</div>
        </div>
      </header>

      <div className="sheet-meta">
        <Stat
          label="Experience"
          value={`${sheet.relevant_years ?? sheet.years_experience} yrs`}
          sub={sheet.relevant_years != null && sheet.relevant_years !== sheet.years_experience ? `in the field · ${sheet.years_experience} total` : undefined}
        />
        <Stat label="Rank" value={sheet.seniority} />
        {sheet.clearance && <Stat label="Clearance" value={sheet.clearance} />}
        {sheet.location && <Stat label="Home base" value={sheet.location} />}
      </div>

      <p className="sheet-class-desc">{sheet.class_description}</p>

      {sheet.skills.length > 0 && (
        <div className="top-skills">
          <h4>Top skills</h4>
          <div className="tool-chips">
            {[...sheet.skills]
              .sort((a, b) => b.level - a.level)
              .slice(0, 10)
              .map((s) => (
                <span key={s.name} className="tool">
                  {s.name}
                </span>
              ))}
          </div>
        </div>
      )}

      <details className="more">
        <summary>
          Show your full profile <Icon name="chevron" size={16} />
        </summary>
        <div className="sheet-full">
      <section className="panel">
        <h3>What the AI noticed</h3>
        <p>{sheet.summary}</p>
        <div className="faint small">
          Read by {analysis.provider === 'claude' ? 'Claude' : 'Ollama'} · {analysis.model}
          {game && ` · Level ${game.level} (${Math.round(xpPct)}% of the way to the next)`} · overall {power.label.toLowerCase()} ({power.tier}, average {avg})
        </div>
      </section>

      <section className="sheet-grid">
        <div className="panel">
          <h3>Attributes</h3>
          <div className="radar-wrap">
            <RadarChart attributes={sheet.attributes} />
          </div>
          <ul className="attr-list">
            {sheet.attributes.map((a) => (
              <li key={a.name}>
                <div className="row small">
                  <strong>{a.name}</strong>
                  <span className="spacer" />
                  <span className="gold">{a.score}</span>
                </div>
                <div className="bar">
                  <div style={{ width: `${a.score}%` }} />
                </div>
                {a.blurb && <div className="faint small">{a.blurb}</div>}
              </li>
            ))}
          </ul>
        </div>

        <div className="panel">
          <h3>Skills</h3>
          {groupSkills(sheet.skills).map(([category, skills]) => (
            <div key={category} className="skill-group">
              <div className="skill-cat">{category}</div>
              {skills.map((s) => (
                <div className="skill" key={s.name} title={s.evidence}>
                  <span className="skill-name">{s.name}</span>
                  <span className="pips" aria-label={`Level ${s.level} of 10`}>
                    {Array.from({ length: 10 }, (_, i) => (
                      <i key={i} className={i < s.level ? 'on' : ''} />
                    ))}
                  </span>
                  <span className="faint small skill-yrs">{s.years ? `${s.years}y` : ''}</span>
                </div>
              ))}
            </div>
          ))}
        </div>
      </section>

      {sheet.perks.length > 0 && (
        <section className="panel">
          <h3>Perks &amp; Equipment</h3>
          <div className="perks">
            {sheet.perks.map((p) => (
              <div className="perk" key={p.name} title={p.description}>
                <span className="perk-icon">
                  <Icon name={PERK_ICON[p.kind] ?? 'star'} size={18} />
                </span>
                <div>
                  <div className="perk-name">{p.name}</div>
                  {p.description && <div className="faint small">{p.description}</div>}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="sheet-grid">
        <div className="panel">
          <h3>What you’re strong at</h3>
          <ul className="bullets">
            {sheet.strengths.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
        <div className="panel">
          <h3>Ways to grow</h3>
          <ul className="bullets">
            {sheet.growth_quests.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      </section>

      {research.roles.length > 0 && (
        <section className="panel">
          <h3>Roles that suit you</h3>
          <div className="roles">
            {research.roles.map((r) => (
              <div className="role" key={r.title}>
                <div className="role-head">
                  <strong>{r.title}</strong>
                  <span className="gold" style={{ fontWeight: 800 }}>{r.fit}%</span>
                </div>
                <div className="bar gold">
                  <div style={{ width: `${r.fit}%` }} />
                </div>
                <div className="row small muted" style={{ marginTop: 6 }}>
                  {r.salary_range && <span>{r.salary_range}</span>}
                  <span>{DEMAND_LABEL[r.demand] ?? r.demand}</span>
                  {r.remote_friendly && <span>Remote-friendly</span>}
                  {r.seniority && <span>{r.seniority}</span>}
                </div>
                <div className="small" style={{ marginTop: 6 }}>{r.why}</div>
              </div>
            ))}
          </div>
          {research.market_notes && (
            <div className="info-box small" style={{ marginTop: 14 }}>
              <strong>Market intel:</strong> {research.market_notes}
            </div>
          )}
        </section>
      )}

        </div>
      </details>
    </article>
  )
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="stat">
      <div className="faint small">{label}</div>
      <div className="stat-val">{value}</div>
      {sub && <div className="faint small">{sub}</div>}
    </div>
  )
}
