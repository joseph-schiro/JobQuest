import { useEffect, useMemo, useState } from 'react'
import { api, type JobCard as Job } from '../api'
import { AddJobButton } from '../components/AddJob'
import { Icon } from '../components/Icon'
import { JobCard } from '../components/JobCard'
import { ScoutButton } from '../components/Scout'
import { SCOUT_NAME } from '../game/scout'

type View = 'feed' | 'rejected' | 'hidden'
type Sort = 'fit' | 'new' | 'legit'

/** Matches: every job that passed the checks, as a list you can search and sort. */
export function Loot({ feed, onOpenJob, version }: { feed: Job[]; onOpenJob: (id: number) => void; version: number }) {
  const [view, setView] = useState<View>('feed')
  const [other, setOther] = useState<Job[]>([])
  const [sort, setSort] = useState<Sort>('fit')
  const [remoteOnly, setRemoteOnly] = useState(false)
  const [payOnly, setPayOnly] = useState(false)
  const [query, setQuery] = useState('')

  useEffect(() => {
    if (view !== 'feed') api.jobs(view).then(setOther)
  }, [view, version])

  const jobs = useMemo(() => {
    let list = view === 'feed' ? feed : other
    if (remoteOnly) list = list.filter((j) => j.remote || j.glance?.work_mode === 'remote')
    if (payOnly) list = list.filter((j) => j.glance?.pay?.min || j.glance?.pay?.max || j.salary_min || j.salary_max)
    if (query.trim()) {
      const q = query.toLowerCase()
      list = list.filter((j) => `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q))
    }
    const sorted = [...list]
    if (sort === 'fit') sorted.sort((a, b) => (b.match_score ?? 0) - (a.match_score ?? 0))
    if (sort === 'legit') sorted.sort((a, b) => (b.legit_score ?? 0) - (a.legit_score ?? 0))
    if (sort === 'new') sorted.sort((a, b) => (b.ready_at ?? b.found_at).localeCompare(a.ready_at ?? a.found_at))
    return sorted
  }, [view, feed, other, remoteOnly, payOnly, query, sort])

  return (
    <div className="matches">
      <header className="page-head">
        <div>
          <h1>Matches</h1>
          <p>Every job that passed the fit and legitimacy checks.</p>
        </div>
        <div className="row">
          <ScoutButton className="btn ghost" />
          <AddJobButton className="btn" onAdded={onOpenJob} />
        </div>
      </header>

      <div className="filter-bar">
        <label className="search-box">
          <Icon name="search" size={17} />
          <input type="text" placeholder="Search title, company or place" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort">
          <option value="fit">Best fit first</option>
          <option value="new">Newest first</option>
          <option value="legit">Most trustworthy first</option>
        </select>
        <button className={`chip toggle ${remoteOnly ? 'on' : ''}`} onClick={() => setRemoteOnly(!remoteOnly)} aria-pressed={remoteOnly}>
          Remote only
        </button>
        <button className={`chip toggle ${payOnly ? 'on' : ''}`} onClick={() => setPayOnly(!payOnly)} aria-pressed={payOnly}>
          Pay listed
        </button>
        <span className="spacer" />
        <div className="seg" role="tablist" aria-label="Which jobs">
          {(['feed', 'rejected', 'hidden'] as View[]).map((v) => (
            <button key={v} role="tab" aria-selected={view === v} className={view === v ? 'on' : ''} onClick={() => setView(v)}>
              {v === 'feed' ? `Matches (${feed.length})` : v === 'rejected' ? 'Screened out' : 'Hidden'}
            </button>
          ))}
        </div>
      </div>

      {view === 'rejected' && (
        <div className="info-box small">
          These fell below your fit or legitimacy bar, or {SCOUT_NAME} skipped them because of something you told him (each card says why). You can lower the bar in
          Settings, or ask {SCOUT_NAME} to forget a rule.
        </div>
      )}
      {jobs.length === 0 ? (
        <div className="panel empty-note muted">{query || remoteOnly || payOnly ? 'No jobs match those filters.' : 'Nothing here yet.'}</div>
      ) : (
        <div className="loot-grid">
          {jobs.map((j) => (
            <JobCard key={j.id} job={j} onOpen={() => onOpenJob(j.id)} />
          ))}
        </div>
      )}
    </div>
  )
}
