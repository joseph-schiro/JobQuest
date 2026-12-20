import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type GameSummary, type JobCard, type Profile, type Status } from './api'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Icon, type IconName } from './components/Icon'
import { JobDetail } from './components/JobDetail'
import { MeChip } from './components/MeChip'
import { AiDock } from './components/Power'
import { ScoutPanel } from './components/Scout'
import { ToastProvider } from './components/Toasts'
import { WelcomeTour } from './components/WelcomeTour'
import { useServerEvents } from './events'
import { GameFX } from './game/fx'
import { applyTheme } from './game/themes'
import { Character } from './pages/Character'
import { Hub } from './pages/Hub'
import { Hunt } from './pages/Hunt'
import { Journal } from './pages/Journal'
import { Loot } from './pages/Loot'
import { Onboarding } from './pages/Onboarding'
import { QuestLog } from './pages/QuestLog'
import { SettingsPage } from './pages/SettingsPage'
import { Squire } from './pages/Squire'
import { Tavern } from './pages/Tavern'

export type Page = 'hub' | 'hunt' | 'loot' | 'quests' | 'journal' | 'squire' | 'tavern' | 'character' | 'settings'

/** Four places for the everyday flow; the rest sits under "More". */
const PAGES: { key: Page; label: string; icon: IconName; more?: boolean }[] = [
  { key: 'hub', label: 'Home', icon: 'home' },
  { key: 'hunt', label: 'New jobs', icon: 'cards' },
  { key: 'loot', label: 'Matches', icon: 'list' },
  { key: 'quests', label: 'Applications', icon: 'board' },
  { key: 'journal', label: 'Journal', icon: 'pen', more: true },
  { key: 'squire', label: 'Auto-apply', icon: 'wand', more: true },
  { key: 'tavern', label: 'Friends', icon: 'users', more: true },
  { key: 'character', label: 'Profile', icon: 'user', more: true },
  { key: 'settings', label: 'Settings', icon: 'gear', more: true },
]

function readPage(): Page {
  const h = window.location.hash.slice(1) as Page
  return PAGES.some((p) => p.key === h) ? h : 'hub'
}

export default function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <Shell />
        <GameFX />
      </ToastProvider>
    </ErrorBoundary>
  )
}

function Shell() {
  const [status, setStatus] = useState<Status | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [game, setGame] = useState<GameSummary | null>(null)
  const [feed, setFeed] = useState<JobCard[]>([])
  const [page, setPage] = useState<Page>(readPage)
  const [openJob, setOpenJob] = useState<number | null>(null)
  const [moreOpen, setMoreOpen] = useState(false)
  const [version, setVersion] = useState(0) // bump to make pages refetch
  const [error, setError] = useState<string | null>(null)

  const refreshStatus = useCallback(() => api.status().then(setStatus).catch((e) => setError(e.message)), [])
  const refreshProfile = useCallback(() => api.profile().then(setProfile), [])
  const refreshGame = useCallback(() => api.game().then(setGame), [])
  const refreshFeed = useCallback(() => api.jobs('feed').then(setFeed), [])
  const refreshAll = useCallback(() => {
    refreshStatus()
    refreshProfile()
    refreshGame()
    refreshFeed()
    setVersion((v) => v + 1)
  }, [refreshStatus, refreshProfile, refreshGame, refreshFeed])

  useEffect(() => {
    refreshAll()
    const t = setInterval(refreshStatus, 15000)
    const onHash = () => setPage(readPage())
    window.addEventListener('hashchange', onHash)
    return () => {
      clearInterval(t)
      window.removeEventListener('hashchange', onHash)
    }
  }, [refreshAll, refreshStatus])

  // Navigating (including browser back/forward) closes any open job drawer and starts at the top.
  useEffect(() => {
    setOpenJob(null)
    setMoreOpen(false)
    window.scrollTo(0, 0)
  }, [page])

  useServerEvents((e) => {
    if (e.type === 'scanner' || e.type === 'scan_done' || e.type === 'settings') refreshStatus()
    if (e.type === 'job_found' || e.type === 'scan_done') refreshFeed()
    if (e.type === 'scout') {
      refreshFeed() // a new lesson may have cleared jobs out of New jobs
      setVersion((v) => v + 1)
    }
    if (e.type === 'xp') refreshGame()
    if (e.type === 'tracker') setVersion((v) => v + 1)
    if (e.type === 'profile') {
      refreshProfile()
      refreshStatus()
    }
  })

  const theme = status?.theme
  useEffect(() => {
    applyTheme(theme)
  }, [theme])

  const skills = useMemo(() => {
    const sheet = profile?.analysis?.sheet
    return sheet ? [...sheet.skills.map((s) => s.name), ...sheet.perks.map((p) => p.name)] : []
  }, [profile])

  const go = (p: Page) => {
    window.location.hash = p
    setPage(p)
  }

  if (error && !status) {
    return (
      <div className="onboard">
        <div className="onboard-card">
          <h2>Can't reach JobQuest</h2>
          <div className="error-box">{error}</div>
          <p className="muted" style={{ marginTop: 12 }}>Make sure JobQuest is running (look for the shield in your system tray).</p>
        </div>
      </div>
    )
  }
  if (!status || !profile) return <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}><span className="spinner" /></div>

  // First launch: a short tour (tray, bookmark, shortcut) on top of whatever comes next.
  const tour = !status.tour_done && <WelcomeTour onboarded={status.onboarded} onClose={refreshStatus} />

  if (!status.onboarded) {
    return (
      <>
        <Onboarding
          profile={profile}
          onDone={() => {
            window.scrollTo(0, 0)
            refreshAll()
          }}
        />
        {tour}
      </>
    )
  }

  const waiting = feed.filter((j) => j.user_status == null).length
  const onJobChanged = () => {
    refreshFeed()
    refreshGame()
    setVersion((v) => v + 1)
  }
  const badge = (key: Page) => (key === 'hunt' && waiting > 0 ? waiting : 0)
  const sheet = profile.analysis?.sheet
  const firstName = sheet?.name && sheet.name !== 'Adventurer' ? sheet.name.split(' ')[0] : undefined
  const me = <MeChip game={game} name={firstName} avatar={status.avatar} characterClass={sheet?.character_class} onClick={() => go('character')} />
  const navButton = (p: (typeof PAGES)[number]) => (
    <button key={p.key} className={`nav-btn ${page === p.key ? 'active' : ''}`} aria-current={page === p.key ? 'page' : undefined} onClick={() => go(p.key)}>
      <Icon name={p.icon} />
      <span className="nav-label">{p.label}</span>
      {badge(p.key) > 0 && <span className="badge">{badge(p.key)}</span>}
    </button>
  )

  return (
    <div className={`shell page-${page}`}>
      <nav className="sidebar" aria-label="Main">
        <div className="brand">
          <img src="/favicon.svg" alt="" /> JobQuest
        </div>
        {PAGES.filter((p) => !p.more).map(navButton)}
        <div className="nav-group">More</div>
        {PAGES.filter((p) => p.more).map(navButton)}
        <div className="sidebar-foot">
          {me}
          <AiDock doing={status.scanner.current} scanPaused={status.scanner.paused} />
          <div className="version">JobQuest {status.version}</div>
        </div>
      </nav>
      <main className="main">
        <div className={`page-wrap page-${page}`}>
          {/* Keyed by page: a crash on one page doesn't lock you out of the others. */}
          <ErrorBoundary key={page}>
            {page === 'hub' && <Hub status={status} game={game} feed={feed} onOpenJob={setOpenJob} onGo={go} refreshGame={refreshGame} setGame={setGame} firstName={firstName} version={version} />}
            {page === 'hunt' && <Hunt feed={feed} status={status} skills={skills} drawerOpen={openJob != null} onOpenJob={setOpenJob} onChanged={onJobChanged} onGo={go} />}
            {page === 'loot' && <Loot feed={feed} onOpenJob={setOpenJob} version={version} />}
            {page === 'quests' && <QuestLog onOpenJob={setOpenJob} version={version} onChanged={onJobChanged} />}
            {page === 'journal' && <Journal />}
            {page === 'squire' && <Squire onOpenJob={setOpenJob} />}
            {page === 'tavern' && <Tavern game={game} profile={profile} />}
            {page === 'character' && <Character profile={profile} game={game} avatar={status.avatar} theme={status.theme} onChanged={refreshAll} onSettings={() => go('settings')} />}
            {page === 'settings' && <SettingsPage onChanged={refreshAll} />}
          </ErrorBoundary>
        </div>
      </main>
      <nav className="tabbar" aria-label="Main">
        {PAGES.filter((p) => !p.more).map((p) => (
          <button key={p.key} className={page === p.key ? 'on' : ''} onClick={() => go(p.key)}>
            <span className="tab-icon">
              <Icon name={p.icon} size={22} />
              {badge(p.key) > 0 && <span className="tab-badge">{badge(p.key) > 99 ? '99+' : badge(p.key)}</span>}
            </span>
            <span className="tab-label">{p.label}</span>
          </button>
        ))}
        <button className={moreOpen || PAGES.some((p) => p.more && p.key === page) ? 'on' : ''} onClick={() => setMoreOpen((o) => !o)} aria-expanded={moreOpen}>
          <span className="tab-icon">
            <Icon name="more" size={22} />
          </span>
          <span className="tab-label">More</span>
        </button>
      </nav>
      {moreOpen && (
        <div className="more-sheet-backdrop" onClick={() => setMoreOpen(false)}>
          <div className="more-sheet" role="dialog" aria-label="More" onClick={(e) => e.stopPropagation()}>
            {me}
            <div className="more-links">
              {PAGES.filter((p) => p.more).map((p) => (
                <button key={p.key} className={`nav-btn ${page === p.key ? 'active' : ''}`} onClick={() => go(p.key)}>
                  <Icon name={p.icon} />
                  <span className="nav-label">{p.label}</span>
                </button>
              ))}
            </div>
            <AiDock doing={status.scanner.current} scanPaused={status.scanner.paused} />
          </div>
        </div>
      )}
      {openJob != null && (
        <ErrorBoundary key={openJob}>
          <JobDetail jobId={openJob} aiReady={status.llm_configured} skills={skills} onClose={() => setOpenJob(null)} onChanged={onJobChanged} />
        </ErrorBoundary>
      )}
      <ErrorBoundary>
        <ScoutPanel />
      </ErrorBoundary>
      {tour}
    </div>
  )
}
