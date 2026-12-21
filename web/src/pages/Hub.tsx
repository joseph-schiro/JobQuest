import { useState } from 'react'
import type { Page } from '../App'
import { api, timeAgo, type Energy, type GameSummary, type JobCard as Job, type Status } from '../api'
import { BoardsOffer } from '../components/BoardsOffer'
import { isGuest, useMe } from '../host'
import { ComingUp } from '../components/ComingUp'
import { DailyChest } from '../components/DailyChest'
import { Medal } from '../components/Medal'
import { Icon } from '../components/Icon'
import { PowerIntro } from '../components/Power'
import { ScoutSprite } from '../components/Scout'
import { WizardSprite } from '../components/Wizard'
import { useToast } from '../components/Toasts'
import { sfx } from '../game/sfx'
import './Hub.css'

/** Home: one clear next step, today's small goals, and everything else folded under "More". */
export function Hub({
  status,
  game,
  feed,
  onOpenJob,
  onGo,
  refreshGame,
  setGame,
  firstName,
  version,
}: {
  status: Status
  game: GameSummary | null
  feed: Job[]
  onOpenJob: (id: number) => void
  onGo: (page: Page) => void
  refreshGame: () => void
  setGame: (g: GameSummary) => void
  firstName?: string
  version: number
}) {
  const toast = useToast()
  const me = useMe()
  const [chestShowing, setChestShowing] = useState(false) // keep the chest up while its result shows
  const sc = status.scanner
  const waiting = feed.filter((j) => j.user_status == null)
  const best = waiting.reduce<Job | null>((b, j) => ((j.match_score ?? 0) > (b?.match_score ?? -1) ? j : b), null)
  const saved = feed.filter((j) => j.user_status === 'saved')
  const topSaved = saved.reduce<Job | null>((b, j) => ((j.match_score ?? 0) > (b?.match_score ?? -1) ? j : b), null)
  const low = game?.energy === 'low'

  const energy = async (level: Energy) => {
    sfx.click()
    setGame(await api.setEnergy(level))
    toast(ENERGY_REPLY[level].title, ENERGY_REPLY[level].body)
  }
  const scan = async () => {
    try {
      await api.scan()
      toast('Searching now', 'JobQuest is checking the job boards.')
    } catch (e) {
      toast('Search failed', (e as Error).message)
    }
  }

  const subtitle = waiting.length
    ? `${waiting.length} new job${waiting.length === 1 ? ' is' : 's are'} ready for you.`
    : feed.length
      ? 'You’re all caught up. JobQuest keeps watching while you rest.'
      : 'JobQuest is looking for jobs that fit you.'

  return (
    <div className="home">
      <header className="page-head">
        <div>
          <h1>{greeting(firstName)}</h1>
          <p>{subtitle}</p>
        </div>
      </header>

      <div className="home-grid">
      <div className="home-main">
        <PowerIntro />

        {game?.plans.today && !game.rested_today && (
          <div className="plan-banner">
            <Icon name="spark" size={16} />
            <span>
              Last night you picked a first step: <b>{game.plans.today}</b>
            </span>
          </div>
        )}

        {/* The one thing to do next, with whoever is doing it */}
        <section className="quest-card">
          <span className="quest-art" aria-hidden="true">
            {waiting.length || (!feed.length && status.llm_configured) ? (
              <ScoutSprite mood={waiting.length ? 'happy' : sc.scanning ? 'sniffing' : 'idle'} size={84} />
            ) : (
              <WizardSprite mood={topSaved ? 'happy' : 'idle'} size={84} />
            )}
          </span>
          <div className="next-text">
            <span className="quest-kicker">
              {waiting.length
                ? 'Bramble found something'
                : topSaved?.fresh
                  ? `Posted ${topSaved.age_days === 0 ? 'today' : topSaved.age_days === 1 ? 'yesterday' : `${topSaved.age_days ?? 'a few'} days ago`}: early applicants hear back more often`
                  : topSaved
                    ? 'Today’s quest'
                    : feed.length
                      ? 'All caught up'
                      : 'On the trail'}
            </span>
            {!waiting.length && topSaved ? (
              <>
                <h2>One small step: {topSaved.title}</h2>
                <p>
                  {low
                    ? `At ${topSaved.company}. Just open it and read the first few lines. That’s all today needs.`
                    : `At ${topSaved.company}. Start tiny: open it and read only the requirements. Two minutes, then decide if you want to keep going.`}
                </p>
              </>
            ) : waiting.length ? (
              <>
                <h2>Review your new jobs</h2>
                <p>{best ? `Best match: ${best.title} at ${best.company} (${best.match_score}% fit)` : `${waiting.length} waiting`}</p>
              </>
            ) : feed.length ? (
              <>
                <h2>You’re caught up</h2>
                <p>Pick up where you left off in Applications, or browse everything that matched.</p>
              </>
            ) : !status.llm_configured ? (
              <>
                <h2>Set up your AI</h2>
                <p>JobQuest needs an AI to judge how well each job fits you. It takes a couple of minutes.</p>
              </>
            ) : (
              <>
                <h2>Looking for jobs</h2>
                <p>
                  The first search takes a while, because every job gets a real review.{' '}
                  {me?.host_mode ? 'You can close this page: JobQuest keeps searching on its own.' : 'You can close this window: JobQuest keeps working from the tray.'}
                </p>
              </>
            )}
          </div>
          <div className="next-actions">
            {!waiting.length && topSaved ? (
              <>
                <button className="btn primary" onClick={() => onOpenJob(topSaved.id)}>
                  Open it <Icon name="right" size={16} />
                </button>
                <button className="btn ghost" onClick={() => onGo('quests')}>
                  {saved.length > 1 ? `All ${saved.length} saved` : 'Applications'}
                </button>
              </>
            ) : waiting.length ? (
              <>
                <button className="btn primary" onClick={() => onGo('hunt')}>
                  Start <Icon name="right" size={16} />
                </button>
                <button className="btn ghost" onClick={() => onGo('loot')}>
                  See all matches
                </button>
              </>
            ) : feed.length ? (
              <>
                <button className="btn primary" onClick={() => onGo('quests')}>
                  Applications
                </button>
                <button className="btn ghost" onClick={() => onGo('loot')}>
                  Matches
                </button>
              </>
            ) : !status.llm_configured ? (
              <button className="btn primary" onClick={() => onGo('settings')}>
                Set it up
              </button>
            ) : (
              <button className="btn" onClick={scan} disabled={sc.scanning || sc.paused}>
                {sc.scanning ? <span className="spinner" /> : <Icon name="search" size={16} />} {sc.scanning ? 'Searching…' : 'Search now'}
              </button>
            )}
          </div>
        </section>

        <ComingUp onOpenJob={onOpenJob} version={version} />

        {status.scrapers_ok === false && status.llm_configured && !isGuest(me) && <BoardsOffer onDone={refreshGame} />}

        {game && game.energy == null && !game.rested_today && (
          <section className="energy">
            <div>
              <h3>How’s your energy today?</h3>
              <p className="muted small">Today’s goals size themselves to match. Every answer is a good answer.</p>
            </div>
            <div className="energy-options">
              <button className="energy-btn" onClick={() => energy('low')}>
                Running low
              </button>
              <button className="energy-btn" onClick={() => energy('okay')}>
                Doing okay
              </button>
              <button className="energy-btn" onClick={() => energy('high')}>
                Ready to go
              </button>
            </div>
          </section>
        )}

        {game && (
          <section className="home-section today">
            <div className="today-head">
              <h3>Today</h3>
              {game.energy && (
                <button className="chip toggle small" title="Change today’s energy" onClick={() => setGame({ ...game, energy: null })}>
                  {game.energy === 'low' ? 'Gentle day' : game.energy === 'high' ? 'Big day' : 'Steady day'}
                </button>
              )}
              <span className="spacer" />
              {!game.rested_today && (
                <button
                  className="btn sm ghost"
                  title="Rest is part of the journey. Keeps your streak alive."
                  onClick={async () => {
                    await api.rest()
                    toast('Rest day taken', 'Recovering is progress too. See you tomorrow.')
                    refreshGame()
                  }}
                >
                  <Icon name="moon" size={15} /> Rest day
                </button>
              )}
            </div>
            {game.rested_today ? (
              <p className="muted" style={{ margin: 0 }}>
                You’re resting today. Nothing more is expected of you.
              </p>
            ) : (
              <ul className="goals">
                {game.quests.map((q) => {
                  const where = q.kind ? GOAL_PAGE[q.kind] : undefined
                  return (
                    <li key={q.key} className={q.done ? 'done' : ''}>
                      <span className="goal-check">{q.done && <Icon name="check" size={14} />}</span>
                      <span className="goal-text">
                        {where && !q.done ? (
                          <button className="linkish goal-go" onClick={() => onGo(where)}>
                            {q.description}
                          </button>
                        ) : (
                          <span>{q.description}</span>
                        )}
                        {q.target > 1 && !q.done && (
                          <small>
                            {q.progress} of {q.target}
                          </small>
                        )}
                      </span>
                      <span className="goal-xp">+{q.reward} XP</span>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        )}

        {game && <DayWrap game={game} onPlanned={refreshGame} />}
      </div>

      <aside className="home-rail">
        {game && (
          <section className="rail-block">
            <h3>This week</h3>
            <WeekDots days={game.days} />
            {game.week && (
              <div className="week-stats">
                <Stat value={game.week.applications} label="applied" />
                <Stat value={game.week.hunts} label="sorted" />
                <Stat value={game.week.xp} label="XP" />
              </div>
            )}
          </section>
        )}

        {game && (!game.chest_opened || chestShowing) && <DailyChest onStart={() => setChestShowing(true)} onOpened={() => setChestShowing(false)} />}

        <section className="rail-block">
          <h3>Job search</h3>
          <p className="muted small">
            {sc.paused
              ? 'Searching is paused.'
              : sc.current
                ? sc.current
                : `Next search ${sc.next_scan_at ? timeUntil(sc.next_scan_at) : 'soon'}.`}{' '}
            {sc.last_scan_at ? `Last search ${timeAgo(sc.last_scan_at)}.` : ''}
            {sc.last_summary?.fetched != null && ` ${sc.last_summary.fetched} postings checked, ${sc.last_summary.new} new.`}
            {sc.queued > 0 && ` ${sc.queued} waiting for review.`}
          </p>
          <div className="row">
            <button className="btn sm" onClick={scan} disabled={sc.scanning}>
              <Icon name="search" size={15} /> Search now
            </button>
            <button className="btn sm ghost" onClick={() => api.saveSettings({ paused: !sc.paused })}>
              <Icon name={sc.paused ? 'play' : 'pause'} size={15} /> {sc.paused ? 'Resume' : 'Pause'}
            </button>
          </div>
        </section>
      </aside>
      </div>

      <details className="more home-more">
        <summary>
          More <Icon name="chevron" size={16} />
        </summary>
        <div className="home-more-grid">
          {game && game.bounties.length > 0 && (
            <section className="panel">
              <h3>This week’s bigger goals</h3>
              <ul className="goals">
                {game.bounties.map((b) => (
                  <li key={b.key} className={b.done ? 'done' : ''}>
                    <span className="goal-check">{b.done && <Icon name="check" size={14} />}</span>
                    <span className="goal-text">
                      <span>{b.title}</span>
                      {b.target > 1 && !b.done && (
                        <small>
                          {b.progress} of {b.target}
                        </small>
                      )}
                    </span>
                    <span className="goal-xp">+{b.reward} XP</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="panel how">
            <div className="row">
              <h3 style={{ margin: 0 }}>How JobQuest works</h3>
              <span className="spacer" />
              {!status.intro_done && (
                <button className="btn sm ghost" onClick={() => api.saveSettings({ intro_done: true })}>
                  Got it
                </button>
              )}
            </div>
            <ul className="how-list">
              <li>
                <strong>New jobs</strong> arrive one at a time. Keep the ones you like, pass on the rest.
              </li>
              <li>
                <strong>Every job is checked</strong> for fit and for warning signs before you see it.
              </li>
              <li>
                <strong>Applications</strong> tracks where each one stands, and nudges you to follow up.
              </li>
              <li>
                Open any job for a <strong>tailored resume, cover letter and interview practice</strong>.
              </li>
              <li>
                <strong>Auto-apply</strong> can fill in application forms for you to check and send.
              </li>
            </ul>
          </section>

          {game && (
            <section className="panel ach-panel">
              <h3>Achievements</h3>
              <div className="achievements">
                {game.achievements.map((a) => (
                  <div key={a.key} className={`ach ${a.unlocked_at ? 'on' : ''}`} title={a.description}>
                    <Medal id={a.key} earned={!!a.unlocked_at} size={38} />
                    <div>
                      <div className="ach-title">{a.title}</div>
                      <div className="faint small">{a.description}</div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      </details>
    </div>
  )
}

const GOAL_PAGE: Record<string, Page> = {
  job_viewed: 'loot',
  hunt_decision: 'hunt',
  job_saved: 'hunt',
  job_applied: 'quests',
  note_added: 'quests',
  letter_written: 'quests',
  boss_hit: 'quests',
}

/** This week at a glance: days you showed up, rest days, quiet days. No streak to break, nothing to lose. */
function WeekDots({ days }: { days: GameSummary['days'] }) {
  const shown = days.filter((d) => d.state === 'active').length
  const rested = days.filter((d) => d.state === 'rest').length
  return (
    <div className="week-dots" aria-label={`You showed up ${shown} days this week`}>
      <div className="dots">
        {days.map((d) => (
          <span key={d.date} className={`wd ${d.state} ${d.today ? 'today' : ''}`} title={d.state === 'rest' ? 'Rest day' : d.state === 'active' ? 'You showed up' : d.state === 'future' ? '' : 'A quiet day'}>
            <span className="wd-dot">{d.state === 'rest' ? <Icon name="moon" size={11} /> : d.state === 'active' ? <Icon name="check" size={11} /> : null}</span>
            <small>{d.label}</small>
          </span>
        ))}
      </div>
      <span className="faint small">
        {shown === 0 ? 'A fresh week.' : `You showed up ${shown} day${shown === 1 ? '' : 's'} this week${rested ? `, and rested ${rested}` : ''}.`}
      </span>
    </div>
  )
}

const FIRST_STEPS = ['Apply to one saved job', 'Look at new jobs', 'Send a follow-up', 'Practice an interview', 'Just open JobQuest']

/** The end of the day: what you did, permission to stop, and tomorrow's first step picked tonight. */
function DayWrap({ game, onPlanned }: { game: GameSummary; onPlanned: () => void }) {
  const [text, setText] = useState('')
  const [editing, setEditing] = useState(false)
  const allDone = game.quests.length > 0 && game.quests.every((q) => q.done)
  const evening = new Date().getHours() >= 17
  if (game.rested_today || !game.recap.length || !(allDone || evening)) return null
  const save = async (value: string) => {
    await api.planTomorrow(value)
    setEditing(false)
    onPlanned()
  }
  return (
    <section className="home-section day-wrap">
      <h3>{allDone ? 'That’s today done' : 'Wrapping up the day'}</h3>
      <p>Today you {listWords(game.recap)}.</p>
      <p className="muted small">That’s enough. The search is off duty until tomorrow; JobQuest keeps watching for jobs while you rest.</p>
      {game.plans.tomorrow && !editing ? (
        <div className="plan-set">
          <span className="faint small">Tomorrow you’ll start with</span>
          <b>{game.plans.tomorrow}</b>
          <button className="linkish small" onClick={() => setEditing(true)}>
            Change
          </button>
        </div>
      ) : (
        <div className="plan-pick">
          <span className="small">Pick tomorrow’s first step now, so tomorrow starts without deciding:</span>
          <div className="plan-chips">
            {FIRST_STEPS.map((s) => (
              <button key={s} className="chip toggle" onClick={() => save(s)}>
                {s}
              </button>
            ))}
          </div>
          <div className="row">
            <input type="text" value={text} placeholder="Or write your own" maxLength={200} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && text.trim() && save(text)} />
            <button className="btn sm" disabled={!text.trim()} onClick={() => save(text)}>
              Save
            </button>
          </div>
        </div>
      )}
    </section>
  )
}

function listWords(items: string[]) {
  if (items.length <= 1) return items.join('')
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`
}

function greeting(name?: string) {
  const h = new Date().getHours()
  const who = name ? `, ${name}` : ''
  return h < 5 ? `Still up${who}?` : h < 12 ? `Good morning${who}` : h < 18 ? `Good afternoon${who}` : `Good evening${who}`
}

function timeUntil(iso: string) {
  const t = new Date(iso).getTime() - Date.now()
  if (t <= 0) return 'any moment'
  const m = Math.round(t / 60000)
  return m < 60 ? `in ${m} min` : `in ${Math.round(m / 60)} h`
}

const ENERGY_REPLY: Record<Energy, { title: string; body: string }> = {
  low: { title: 'A gentle day', body: 'One tiny goal today. That is plenty, and it still counts.' },
  okay: { title: 'A steady day', body: 'A couple of small goals. Go at your own pace.' },
  high: { title: 'A big day', body: 'A bigger goal is on the list. Ride the wave, and rest when you’re done.' },
}

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div className="week-stat">
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  )
}
