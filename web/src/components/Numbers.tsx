import { useEffect, useState } from 'react'
import { api, type Numbers as Data, type NumbersRow } from '../api'
import './Numbers.css'

/** "Your numbers": what's getting replies, from your own applications. About the market, not about you. */
export function Numbers({ version }: { version: number }) {
  const [data, setData] = useState<Data | null>(null)
  useEffect(() => {
    api.numbers().then(setData).catch(() => undefined)
  }, [version])
  if (!data) return null
  return (
    <div className="numbers">
      <div className="num-tiles">
        <Tile label="Applications sent" value={String(data.applied)} />
        <Tile label="Got a reply" value={data.replies.rate == null ? '–' : `${data.replies.rate}%`} sub={data.applied ? `${data.replies.count} of ${data.replies.sent}` : undefined} />
        <Tile label="Led to an interview" value={data.interviews.rate == null ? '–' : `${data.interviews.rate}%`} sub={data.applied ? `${data.interviews.count} of ${data.interviews.sent}` : undefined} />
        <Tile label="Typical wait for a reply" value={data.median_days_to_reply == null ? '–' : data.median_days_to_reply === 0 ? 'Same day' : `${data.median_days_to_reply} day${data.median_days_to_reply === 1 ? '' : 's'}`} />
      </div>
      <p className="faint small num-note">{data.note}</p>
      {data.applied > 0 && (
        <div className="num-groups">
          <Breakdown title="Where the job came from" rows={data.by_source} />
          <Breakdown title="How well it fit" rows={data.by_fit} />
          {data.tailoring && (
            <Breakdown
              title="Tailored resume or not"
              rows={[
                { label: 'Tailored in the Forge', ...data.tailoring.tailored, interviews: 0 },
                { label: 'Sent as is', ...data.tailoring.plain, interviews: 0 },
              ]}
              hideInterviews
            />
          )}
        </div>
      )}
      {data.applied > 0 && (
        <p className="faint small">
          Still waiting on {data.waiting} · {data.rejections} said no · {data.no_reply} never replied · {data.offers} offer{data.offers === 1 ? '' : 's'}
        </p>
      )}
    </div>
  )
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="num-tile">
      <span className="num-label">{label}</span>
      <strong className="num-value">{value}</strong>
      {sub && <span className="num-sub">{sub}</span>}
    </div>
  )
}

function Breakdown({ title, rows, hideInterviews }: { title: string; rows: NumbersRow[]; hideInterviews?: boolean }) {
  return (
    <section className="num-group">
      <h4>{title}</h4>
      <ul>
        {rows.map((r) => (
          <li key={r.label} title={`${r.label}: ${r.count} of ${r.sent} got a reply${hideInterviews ? '' : `, ${r.interviews} interview${r.interviews === 1 ? '' : 's'}`}`}>
            <span className="num-row-label">{r.label}</span>
            <span className="num-meter" aria-hidden="true">
              <span className="num-fill" style={{ width: `${r.rate ?? 0}%` }} />
            </span>
            <span className="num-row-value">
              {r.count} of {r.sent} replied
              {!hideInterviews && r.interviews > 0 && ` · ${r.interviews} interview${r.interviews === 1 ? '' : 's'}`}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
