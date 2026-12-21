import { fitWord, formatPay, formatSalary, SENIORITY_LABEL, timeAgo, WORK_MODE, type JobCard as Job } from '../api'
import { Icon } from './Icon'
import './Jobs.css'

const SOURCE_LABEL: Record<string, string> = {
  remotive: 'Remotive', remoteok: 'Remote OK', himalayas: 'Himalayas', jobicy: 'Jobicy', arbeitnow: 'Arbeitnow',
  greenhouse: 'Greenhouse', lever: 'Lever', ashby: 'Ashby', usajobs: 'USAJOBS', adzuna: 'Adzuna', jooble: 'Jooble',
  indeed: 'Indeed', linkedin: 'LinkedIn', dice: 'Dice', clearancejobs: 'ClearanceJobs', weworkremotely: 'We Work Remotely',
  workable: 'Workable', recruitee: 'Recruitee', smartrecruiters: 'SmartRecruiters', google_jobs: 'Google Jobs', builtin: 'Built In', workday: 'Workday',
  manual: 'Added by you',
}

export const sourceLabel = (s: string) => SOURCE_LABEL[s] ?? s
/** Where a job really came from: "LinkedIn (through Google Jobs)" rather than just "Google Jobs". */
export const boardLabel = (job: { source: string; via?: string | null }) => (job.via ? `${job.via} (through Google Jobs)` : sourceLabel(job.source))

export function legitClass(score: number | null): string {
  if (score == null) return 'legit-unknown'
  return score >= 80 ? 'legit-good' : score >= 50 ? 'legit-warn' : 'legit-bad'
}

/** A job at a glance: how well it fits, what it is, and one line of facts. Everything else is one click away. */
export function JobCard({ job, onOpen, compact }: { job: Job; onOpen: () => void; compact?: boolean }) {
  const g = job.glance
  const pay = formatPay(g?.pay) ?? formatSalary(job)
  const mode = WORK_MODE[g?.work_mode ?? (job.remote ? 'remote' : 'unclear')] ?? WORK_MODE.unclear
  const place = job.location && g?.work_mode !== 'remote' ? job.location.split(',')[0] : ''
  const fit = job.match_score ?? 0
  return (
    <button className={`loot rarity-${job.rarity} ${job.seen ? '' : 'unseen'} ${compact ? 'compact' : ''}`} onClick={onOpen}>
      <div className="loot-top">
        <span className={`fit-chip ${fit >= 85 ? 'great' : fit >= 70 ? 'good' : 'meh'}`}>
          {compact ? (
            `${fit}% fit`
          ) : (
            <>
              <b>{fit}%</b> {fitWord(job.match_score)}
            </>
          )}
        </span>
        {!job.seen && <span className="new-tag">New</span>}
        {job.fresh && !compact && (
          <span className="fresh-chip" title="Early applicants hear back more often">
            <Icon name="clock" size={13} /> {job.age_days === 0 ? 'Posted today' : `Posted ${job.age_days ?? 'a few'} day${job.age_days === 1 ? '' : 's'} ago`}
          </span>
        )}
        {(job.legit_score ?? 100) < 60 && <span className="warn-chip">Check carefully</span>}
        {job.ghost && (
          <span className={`ghost-chip ${job.ghost.level}`} title={job.ghost.reasons.join('\n')}>
            {job.ghost.level === 'likely' ? 'Likely a ghost job' : 'Maybe a ghost job'}
          </span>
        )}
        {(job.toward_goal ?? 0) >= 60 && !compact && <span className="path-chip">On your path</span>}
        {(job.knows?.length ?? 0) > 0 && (
          <span className="knows-chip" title={`You know ${job.knows!.join(', ')} here. Asking for a referral is the best first step.`}>
            <Icon name="users" size={13} /> You know {job.knows!.length === 1 ? job.knows![0].split(' ')[0] : `${job.knows!.length} people`} here
          </span>
        )}
        <span className="spacer" />
        {!compact && <span className="faint small">{timeAgo(job.ready_at ?? job.found_at)}</span>}
      </div>
      <div className="loot-title">{job.title}</div>
      <div className="loot-company">{job.company}</div>
      <div className="loot-facts">
        <span className={pay ? '' : 'dim'}>
          <Icon name="coin" size={15} /> {pay ?? 'Pay not listed'}
        </span>
        <span>
          <Icon name={mode.icon} size={15} /> {place ? `${mode.label}, ${place}` : mode.label}
        </span>
        {g?.seniority && SENIORITY_LABEL[g.seniority] && (
          <span>
            <Icon name="star" size={15} /> {SENIORITY_LABEL[g.seniority]}
          </span>
        )}
      </div>
      {!compact && job.rule_reason ? (
        <p className="loot-verdict skipped">Screened out: {job.rule_reason}</p>
      ) : !compact && job.skip_reason ? (
        <p className="loot-verdict skipped">Skipped by Bramble: {job.skip_reason}</p>
      ) : (
        !compact && job.verdict && <p className="loot-verdict">{job.verdict}</p>
      )}
      {!compact && (
        <div className="loot-foot faint small">
          From {boardLabel(job)}
          {job.also_at?.length
            ? `, also on ${[...new Set(job.also_at.map((a) => sourceLabel(a.source)))].slice(0, 3).join(', ')}`
            : job.duplicate_count > 0
              ? `, also on ${job.duplicate_count} other site${job.duplicate_count === 1 ? '' : 's'}`
              : ''}
          {job.letter_count > 0 ? '. Cover letter drafted.' : ''}
        </div>
      )}
    </button>
  )
}
