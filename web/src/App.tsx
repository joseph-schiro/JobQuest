import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type GameSummary, type JobCard, type Me, type Profile, type Status } from './api'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Icon, type IconName } from './components/Icon'
import { JobDetail } from './components/JobDetail'
import { MeChip } from './components/MeChip'
import { AiDock } from './components/Power'
import { ScoutPanel } from './components/Scout'
import { ToastProvider } from './components/Toasts'
import { UpdateBanner } from './components/Updates'
import { HomeScreenTip } from './components/HomeScreenTip'
import { NotifyTip } from './components/NotifyTip'
import { WelcomeTour } from './components/WelcomeTour'
import { useServerEvents } from './events'
import { GameFX } from './game/fx'
import { applyTheme } from './game/themes'
import { DESKTOP, isGuest, setMe, useMe } from './host'
import { popUp, popUpFind } from './notify'
import { Character } from './pages/Character'
import { Hub } from './pages/Hub'
import { Hunt } from './pages/Hunt'
import { Journal } from './pages/Journal'
import { Loot } from './pages/Loot'
import { Onboarding } from './pages/Onboarding'
import { QuestLog } from './pages/QuestLog'
import { SettingsPage } from './pages/SettingsPage'
import { SignIn } from './pages/SignIn'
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
        <Gate />
        <GameFX />
      </ToastProvider>
    </ErrorBoundary>
  )
}

const onThisComputer = ['localhost', '127.0.0.1'].includes(window.location.hostname)

/** A shared JobQuest asks who you are first; the desktop app goes straight in. */
function Gate() {
  const me = useMe()
  useEffect(() => {
    const check = () =>
      api
        .me()
        .then(setMe)
        .catch(() => setMe(DESKTOP)) // can't tell: the app shell shows its own "can't reach JobQuest"
    check()
    window.addEventListener('jq:signin', check)
    return () => window.removeEventListener('jq:signin', check)
  }, [])
  if (!me) return <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}><span className="spinner" /></div>
  const onInviteLink = /^\/(join|reset)\//.test(window.location.pathname)
  if (me.host_mode && (!me.signed_in || onInviteLink)) {
    if (me.signed_in && onInviteLink) window.history.replaceState(null, '', '/') // already in: the link isn't needed
    else return <SignIn me={me} />
  }
  return <Shell me={me} key={me.username ?? 'me'} />
}

function Shell({ me }: { me: Me }) {
  const [status, setStatus] = useState<Status | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [game, setGame] = useState<GameSummary | null>(null)
  const [feed, setFeed] = useState<JobCard[]>([])
  const [page, setPage] = useState<Page>(readPage)
  const [openJob, setOpenJob] = useState<number | null>(null)
  const [moreOpen, setMoreOpen] = useState(false)
  const [version, setVersion] = useState(0) // bump to make pages refetch
  const [error, setError] = useState<string | null>(null)

  const refreshStatus = useCallback(
    () =>
      api
        .status()
        .then((st) => {
          setStatus(st)
          return st
        })
        .catch((e) => {
          setError(e.message)
          return null
        }),
    [],
  )
  const refreshProfile = useCallback(() => api.profile().then(setProfile), [])
  const refreshGame = useCallback(() => api.game().then(setGame), [])
  const refreshFeed = useCallback(() => api.jobs('feed').then(setFeed), [])
  const refreshAll = useCallback(() => {
    // The game (and today's "you showed up" reward) starts once setup is done, not over the welcome screen.
    refreshStatus().then((st) => {
      if (st?.onboarded) refreshGame()
    })
    refreshProfile()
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
    if (me.host_mode && status?.notifications !== false) {
      if (e.type === 'job_found') popUpFind(String(e.data.line ?? ''))
      if (e.type === 'notify') popUp(String(e.data.title ?? 'JobQuest'), String(e.data.message ?? ''))
    }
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
          <p className="muted" style={{ marginTop: 12 }}>
            {onThisComputer ? 'Make sure JobQuest is running (look for the shield in your system tray).' : 'The computer JobQuest runs on may be off or restarting. Try again in a few minutes.'}
          </p>
        </div>
      </div>
    )
  }
  if (!status || !profile) return <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}><span className="spinner" /></div>

  // First launch: a short tour (tray, bookmark, shortcut) on top of whatever comes next. It's about this computer's tray,
  // so not for someone using a shared JobQuest from elsewhere.
  const guest = isGuest(me)
  const tour = !status.tour_done && !guest && <WelcomeTour onboarded={status.onboarded} onClose={refreshStatus} />
  const pages = PAGES.filter((p) => !(guest && p.key === 'squire')) // the Squire drives a browser on the host computer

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
  const meChip = <MeChip game={game} name={firstName ?? me.name ?? undefined} avatar={status.avatar} characterClass={sheet?.character_class} onClick={() => go('character')} />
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
        {pages.filter((p) => !p.more).map(navButton)}
        <div className="nav-group">More</div>
        {pages.filter((p) => p.more).map(navButton)}
        <div className="sidebar-foot">
          {meChip}
          <AiDock doing={status.scanner.current} scanPaused={status.scanner.paused} readOnly={guest} queue={me.host_mode ? status.ai_queue : 0} />
          <div className="version">
            JobQuest {status.version}
            {me.host_mode && <SignOut />}
          </div>
        </div>
      </nav>
      <main className="main">
        <div className={`page-wrap page-${page}`}>
          {!guest && <UpdateBanner />}
          {me.host_mode && <HomeScreenTip />}
          {me.host_mode && page === 'hub' && status.notifications !== false && <NotifyTip />}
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
        {pages.filter((p) => !p.more).map((p) => (
          <button key={p.key} className={page === p.key ? 'on' : ''} onClick={() => go(p.key)}>
            <span className="tab-icon">
              <Icon name={p.icon} size={22} />
              {badge(p.key) > 0 && <span className="tab-badge">{badge(p.key) > 99 ? '99+' : badge(p.key)}</span>}
            </span>
            <span className="tab-label">{p.label}</span>
          </button>
        ))}
        <button className={moreOpen || pages.some((p) => p.more && p.key === page) ? 'on' : ''} onClick={() => setMoreOpen((o) => !o)} aria-expanded={moreOpen}>
          <span className="tab-icon">
            <Icon name="more" size={22} />
          </span>
          <span className="tab-label">More</span>
        </button>
      </nav>
      {moreOpen && (
        <div className="more-sheet-backdrop" onClick={() => setMoreOpen(false)}>
          <div className="more-sheet" role="dialog" aria-label="More" onClick={(e) => e.stopPropagation()}>
            {meChip}
            <div className="more-links">
              {pages.filter((p) => p.more).map((p) => (
                <button key={p.key} className={`nav-btn ${page === p.key ? 'active' : ''}`} onClick={() => go(p.key)}>
                  <Icon name={p.icon} />
                  <span className="nav-label">{p.label}</span>
                </button>
              ))}
            </div>
            <AiDock doing={status.scanner.current} scanPaused={status.scanner.paused} readOnly={guest} queue={me.host_mode ? status.ai_queue : 0} />
            {me.host_mode && <SignOut />}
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

function SignOut() {
  return (
    <button
      className="linkish sign-out"
      onClick={async () => {
        await api.logout().catch(() => undefined)
        setMe(await api.me())
      }}
    >
      Sign out
    </button>
  )
}
