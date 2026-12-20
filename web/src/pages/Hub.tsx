import { useState } from 'react'
import type { Page } from '../App'
import { api, timeAgo, type Energy, type GameSummary, type JobCard as Job, type Status } from '../api'
import { ComingUp } from '../components/ComingUp'
import { DailyChest } from '../components/DailyChest'
import { Icon } from '../components/Icon'
import { PowerIntro } from '../components/Power'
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
  const [chestShowing, setChestShowing] = useState(false) // keep the chest up while its result shows
  const sc = status.scanner
  const waiting = feed.filter((j) => j.user_status == null)
  const best = waiting.reduce<Job | null>((b, j) => ((j.match_score ?? 0) > (b?.match_score ?? -1) ? j : b), null)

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

      <div className="home-main">
        <PowerIntro />

        {/* The one thing to do next */}
        <section className="panel next-step">
          <span className="next-icon">
            <Icon name={waiting.length ? 'cards' : feed.length ? 'check' : 'search'} size={24} />
          </span>
          <div className="next-text">
            {waiting.length ? (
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
                <p>The first search takes a while, because every job gets a real review. You can close this window: JobQuest keeps working from the tray.</p>
              </>
            )}
          </div>
          <div className="next-actions">
            {waiting.length ? (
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

        {game && game.energy == null && !game.rested_today && (
          <section className="panel energy">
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
          <section className="panel today">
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
                {game.quests.map((q) => (
                  <li key={q.key} className={q.done ? 'done' : ''}>
                    <span className="goal-check">{q.done && <Icon name="check" size={14} />}</span>
                    <span className="goal-text">
                      <span>{q.title}</span>
                      {q.target > 1 && !q.done && (
                        <small>
                          {q.progress} of {q.target}
                        </small>
                      )}
                    </span>
                    <span className="goal-xp">+{q.reward} XP</span>
                  </li>
                ))}
              </ul>
            )}
            {game.streak > 1 && <p className="faint small streak">{game.streak} days in a row. Nice and steady.</p>}
          </section>
        )}

        {game && (!game.chest_opened || chestShowing) && <DailyChest onStart={() => setChestShowing(true)} onOpened={() => setChestShowing(false)} />}
      </div>

      <details className="more home-more">
        <summary>
          More <Icon name="chevron" size={16} />
        </summary>
        <div className="home-more-grid">
          {game?.week && (
            <section className="panel">
              <h3>This week</h3>
              <div className="week-stats">
                <Stat value={game.week.applications} label="applied" />
                <Stat value={game.week.hunts} label="jobs sorted" />
                <Stat value={game.week.quests} label="goals done" />
                <Stat value={game.week.xp} label="XP" />
              </div>
              {game.week.best_day && <p className="faint small">Best day: {game.week.best_day}</p>}
            </section>
          )}

          <section className="panel">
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
            <section className="panel">
              <h3>Achievements</h3>
              <div className="achievements">
                {game.achievements.map((a) => (
                  <div key={a.key} className={`ach ${a.unlocked_at ? 'on' : ''}`} title={a.description}>
                    <span className="ach-icon">{a.unlocked_at ? a.icon : '🔒'}</span>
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
