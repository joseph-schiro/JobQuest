import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import {
  api,
  timeAgo,
  type GameSummary,
  type Profile,
  type RealmActivity,
  type RealmBoard,
  type RealmFriends,
  type RealmGuild,
  type RealmGuildSummary,
  type RealmMe,
  type RealmMessage,
  type RealmParty,
  type RealmStatus,
  type RealmUser,
} from '../api'
import { classIcon, tierColor } from '../components/Hud'
import { useToast } from '../components/Toasts'
import { burst, RARITY_COLORS } from '../game/fx'
import { sfx } from '../game/sfx'
import './Tavern.css'
import { kept } from '../host'
import { Icon } from '../components/Icon'

type Tab = 'hall' | 'friends' | 'party' | 'guild' | 'ranks' | 'me'
/** Open someone's profile card from anywhere in the Tavern. */
const ProfileCtx = createContext<(username: string) => void>(() => {})
export const AVATARS = ['🧝', '🧙', '🛡️', '🏹', '🗡️', '🎻', '✨', '🌿', '⚙️', '🔮', '⚔️', '🧘', '🧭', '🐉', '🦊', '🦉', '🐺', '🦁', '🐢', '🌟', '🔥', '🌙', '🍀', '🐙']
const EMBLEMS = ['🏰', '🔥', '🐉', '🦉', '⚔️', '🛡️', '🌙', '🌟', '🍀', '🦊', '🐺', '💎', '🏹', '🧭', '📜', '🗝️']
const GOALS: Record<RealmParty['goal_kind'], { label: string; icon: string }> = {
  applications: { label: 'applications sent', icon: '⚔️' },
  hunts: { label: 'Hunt decisions', icon: '🎯' },
  xp: { label: 'XP earned', icon: '⭐' },
  quests: { label: 'quests completed', icon: '📜' },
}

export function Tavern({ game, profile }: { game: GameSummary | null; profile: Profile }) {
  const [status, setStatus] = useState<RealmStatus | null>(null)
  const load = useCallback(() => api.realmStatus().then(setStatus).catch(() => setStatus(null)), [])
  useEffect(() => {
    load()
  }, [load])
  if (!status) return <div className="spinner" />
  if (!status.connected) return <RealmConnect status={status} game={game} profile={profile} onConnected={load} />
  return <RealmHub status={status} onSignedOut={load} onStatus={setStatus} />
}

// ---------------------------------------------------------------- connect

function RealmConnect({ status, game, profile, onConnected }: { status: RealmStatus; game: GameSummary | null; profile: Profile; onConnected: () => void }) {
  const [mode, setMode] = useState<'register' | 'login'>('register')
  const [url, setUrl] = useState(status.url || '')
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState(profile.analysis?.sheet.name?.split(' ')[0] ?? '')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const icon = classIcon(profile.analysis?.sheet.character_class)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const probe = await api.realmProbe(url)
      await api.realmAuth(mode, { url: probe.url, username, password, display_name: displayName || undefined })
      sfx.levelUp()
      onConnected()
    } catch (err) {
      sfx.error()
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="tavern-connect">
      <section className="tavern-hero panel">
        <div className="tavern-sign">
          <Icon name="users" size={40} />
        </div>
        <div>
          <h1>The Tavern</h1>
          <p className="muted">
            Job hunting is lonely. It doesn't have to be. Join a <strong>realm</strong> to add friends, form a <strong>party</strong> that chases a weekly
            goal together, join a <strong>guild</strong>, cheer each other's wins, and climb the leaderboards.
          </p>
          <ul className="tavern-promises">
            <li>Shared: your level, XP, streak, achievements and milestones like "landed an interview".</li>
            <li>Never shared: your resume, notes, letters, or which jobs you look at. Job details stay off unless you switch them on.</li>
            <li>Everything else keeps working without a realm.</li>
          </ul>
        </div>
        <div className="tavern-preview" aria-hidden>
          <span className="avatar big" style={{ ['--ring' as string]: tierColor(game?.level ?? 1), ['--pct' as string]: '70%' }}>
            <span className="avatar-inner" style={{ fontSize: 34 }}>{icon}</span>
            <span className="avatar-lvl">{game?.level ?? 1}</span>
          </span>
        </div>
      </section>

      <form className="panel tavern-form" onSubmit={submit}>
        <div className="seg">
          <button type="button" className={mode === 'register' ? 'on' : ''} onClick={() => setMode('register')}>
            Create an account
          </button>
          <button type="button" className={mode === 'login' ? 'on' : ''} onClick={() => setMode('login')}>
            I have an account
          </button>
        </div>
        <label className="field">
          Realm address
          <span className="hint">Realms are JobQuest community servers. Use the address a friend gave you, or run your own (see the README: run-realm.bat).</span>
          <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://realm.example.com" required />
        </label>
        <div className="grid-2">
          <label className="field">
            Username
            <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" placeholder="letters, numbers, _" required minLength={3} maxLength={20} />
          </label>
          {mode === 'register' && (
            <label className="field">
              Display name
              <input type="text" value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={40} placeholder="What friends see" />
            </label>
          )}
          <label className="field">
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} required minLength={8} />
            {mode === 'register' && <span className="hint">At least 8 characters. Kept by the realm as a salted hash.</span>}
          </label>
        </div>
        {error && <div className="error-box small">{error}</div>}
        <button className="btn primary" disabled={busy}>
          {busy && <span className="spinner" />} {mode === 'register' ? 'Enter the Tavern' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}

// ---------------------------------------------------------------- hub

function RealmHub({ status, onSignedOut, onStatus }: { status: RealmStatus; onSignedOut: () => void; onStatus: (s: RealmStatus) => void }) {
  const [me, setMe] = useState<RealmMe | null>(null)
  const [tab, setTab] = useState<Tab>('hall')
  const [error, setError] = useState<string | null>(null)
  const [viewing, setViewing] = useState<string | null>(null)
  const toast = useToast()

  const loadMe = useCallback(
    () =>
      api
        .realm<RealmMe>('GET', 'me')
        .then((m) => {
          setMe(m)
          setError(null)
        })
        .catch((e: Error) => {
          setError(e.message)
          if (/sign in|expired/i.test(e.message)) onSignedOut()
        }),
    [onSignedOut],
  )
  useEffect(() => {
    loadMe()
    const t = setInterval(loadMe, 30000)
    return () => clearInterval(t)
  }, [loadMe])

  if (!me) return error ? <div className="error-box">Can't reach the realm: {error}</div> : <div className="spinner" />

  const tabs: [Tab, string, number?][] = [
    ['hall', 'Hall'],
    ['friends', 'Friends', me.friend_requests],
    ['party', 'Party'],
    ['guild', me.guild ? `${me.guild.emblem} Guild` : 'Guild'],
    ['ranks', 'Ranks'],
    ['me', 'Profile'],
  ]

  return (
    <ProfileCtx.Provider value={setViewing}>
    <div className="col tavern" style={{ gap: 14 }}>
      <section className="realm-me panel">
        <UserAvatar user={me} size={64} />
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="realm-name">
            {me.display_name}
            {me.guild && <span className="guild-tag">[{me.guild.tag}]</span>}
          </div>
          <div className="faint small">@{me.username} · {me.character_class}</div>
          <div className="realm-chips">
            <span className="hud-stat">Lv {me.level} · {me.title}</span>
            <span className={`hud-stat ${me.streak ? 'lit' : ''}`}>
              <Icon name="flame" size={14} /> {me.streak}
            </span>
            <span className="hud-stat">{me.week.xp} XP this week</span>
          </div>
        </div>
        <button
          className="btn sm ghost"
          title="Share your latest progress now"
          onClick={async () => {
            const r = await api.realmSync()
            toast(r.ok ? '🔄 Synced with the realm' : "Couldn't sync", r.ok ? (r.added ? `${r.added} new milestone${r.added === 1 ? '' : 's'} shared.` : 'Your stats are up to date.') : r.reason)
            loadMe()
          }}
        >
          🔄 Sync
        </button>
      </section>

      <div className="tabs realm-tabs" role="tablist">
        {tabs.map(([key, label, count]) => (
          <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(key)}>
            {label}
            {count ? <span className="badge">{count}</span> : null}
          </button>
        ))}
      </div>

      {tab === 'hall' && <Hall me={me} />}
      {tab === 'friends' && <Friends onChanged={loadMe} />}
      {tab === 'party' && <PartyTab me={me} onChanged={loadMe} />}
      {tab === 'guild' && <GuildTab me={me} onChanged={loadMe} />}
      {tab === 'ranks' && <Ranks me={me} />}
      {tab === 'me' && <ProfileTab me={me} status={status} onChanged={loadMe} onStatus={onStatus} onSignedOut={onSignedOut} />}
      {viewing && <ProfileCard username={viewing} me={me} onClose={() => setViewing(null)} />}
    </div>
    </ProfileCtx.Provider>
  )
}

type PublicProfile = RealmUser & {
  relation: 'self' | 'friend' | 'incoming' | 'outgoing' | 'none'
  guild: { name: string; tag: string; emblem: string } | null
  recent: RealmActivity[]
}

function ProfileCard({ username, me, onClose }: { username: string; me: RealmMe; onClose: () => void }) {
  const [p, setP] = useState<PublicProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [reporting, setReporting] = useState(false)
  const toast = useToast()
  useEffect(() => {
    api.realm<PublicProfile>('GET', `users/${username}`).then(setP).catch((e: Error) => setError(e.message))
  }, [username])
  const add = async () => {
    const r = await api.realm<{ status: string }>('POST', 'friends/request', { username })
    toast(r.status === 'accepted' ? '🤝 You are now friends!' : '📨 Friend request sent', `@${username}`)
    setP((cur) => (cur ? { ...cur, relation: r.status === 'accepted' ? 'friend' : 'outgoing' } : cur))
    sfx.click()
  }
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal profile-card" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Adventurer profile">
        {error ? (
          <div className="error-box">{error}</div>
        ) : !p ? (
          <div className="spinner" />
        ) : (
          <>
            <div className="profile-head">
              <UserAvatar user={p} size={76} />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="realm-name">
                  {p.display_name} {p.guild && <span className="guild-tag">[{p.guild.tag}]</span>}
                </div>
                <div className="faint small">@{p.username} · {p.character_class}</div>
                <div className="realm-chips">
                  <span className="hud-stat">Lv {p.level} · {p.title}</span>
                  <span className={`hud-stat ${p.streak ? 'lit' : ''}`}>
                    <Icon name="flame" size={14} /> {p.streak} (best {p.best_streak})
                  </span>
                  <span className="hud-stat">
                    <Icon name="trophy" size={14} /> {p.achievements}
                  </span>
                </div>
              </div>
              <button className="btn sm ghost" onClick={onClose} aria-label="Close">✕</button>
            </div>
            {p.bio && <p className="profile-bio">“{p.bio}”</p>}
            {(p.badges?.length ?? 0) > 0 && (
              <div className="badges" aria-label="Achievements">
                {p.badges!.map((b) => (
                  <span key={b.title} className="badge-icon" title={b.title}>
                    {b.icon}
                  </span>
                ))}
              </div>
            )}
            {p.guild && (
              <div className="small muted">
                {p.guild.emblem} Member of <strong>{p.guild.name}</strong>
              </div>
            )}
            <div className="profile-week">
              <div><strong>{p.week.xp}</strong><span>XP this week</span></div>
              <div><strong>{p.week.applications}</strong><span>applied</span></div>
              <div><strong>{p.week.hunts}</strong><span>sorted</span></div>
              <div><strong>{p.week.quests}</strong><span>quests</span></div>
            </div>
            {p.recent.length > 0 && (
              <div className="col" style={{ gap: 6 }}>
                <div className="faint small" style={{ textTransform: 'uppercase', letterSpacing: '0.06em' }}>Recent milestones</div>
                {p.recent.slice(0, 5).map((a) => (
                  <div key={a.id} className="small">
                    {a.icon} {a.text} <span className="faint">· {timeAgo(a.created_at)}</span>
                  </div>
                ))}
              </div>
            )}
            {p.username !== me.username && (
              <div className="row">
                {p.relation === 'friend' ? (
                  <span className="chip">🤝 Friends</span>
                ) : p.relation === 'outgoing' ? (
                  <span className="chip">📨 Request sent</span>
                ) : (
                  <button className="btn primary sm" onClick={add}>
                    {p.relation === 'incoming' ? '🤝 Accept friend request' : '+ Add friend'}
                  </button>
                )}
                <span className="spacer" />
                <button className="btn sm ghost" onClick={() => setReporting(true)}>⚑ Report or block</button>
              </div>
            )}
            {reporting && <SafetyDialog target={{ username: p.username, display_name: p.display_name }} onClose={() => setReporting(false)} onBlocked={onClose} />}
          </>
        )}
      </div>
    </div>
  )
}

function UserAvatar({ user, size = 40 }: { user: Pick<RealmUser, 'avatar' | 'level'> & { online?: boolean }; size?: number }) {
  return (
    <span className="avatar" style={{ width: size, height: size, ['--ring' as string]: tierColor(user.level), ['--pct' as string]: '100%' }}>
      <span className="avatar-inner" style={{ fontSize: size * 0.5 }}>{user.avatar}</span>
      <span className="avatar-lvl">{user.level}</span>
      {user.online && <span className="online-dot" title="Online" />}
    </span>
  )
}

// ---------------------------------------------------------------- safety

type ReportTarget = { username: string; display_name: string; activity_id?: number; message_id?: number }

function SafetyDialog({ target, onClose, onBlocked }: { target: ReportTarget; onClose: () => void; onBlocked?: () => void }) {
  const [reason, setReason] = useState<'spam' | 'harassment' | 'scam' | 'other' | null>(null)
  const [details, setDetails] = useState('')
  const [alsoBlock, setAlsoBlock] = useState(true)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const submit = async () => {
    setBusy(true)
    try {
      if (reason) await api.realm('POST', 'reports', { username: target.username, reason, details, activity_id: target.activity_id, message_id: target.message_id })
      if (alsoBlock) await api.realm('POST', 'blocks', { username: target.username })
      toast(reason ? '⚑ Report sent' : '🚫 Blocked', alsoBlock ? `You won't see ${target.display_name} anymore.` : "The realm's keepers will take a look.")
      if (alsoBlock) onBlocked?.()
      onClose()
    } catch (e) {
      toast("Couldn't do that", (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Report or block">
        <h3 style={{ margin: 0 }}>Report or block {target.display_name}</h3>
        <div className="row">
          {(['spam', 'harassment', 'scam', 'other'] as const).map((r) => (
            <button key={r} className={`chip toggle ${reason === r ? 'on' : ''}`} onClick={() => setReason(reason === r ? null : r)}>
              {{ spam: '📢 Spam', harassment: '😠 Harassment', scam: '🚩 Scam', other: '❔ Other' }[r]}
            </button>
          ))}
        </div>
        {reason && <input type="text" value={details} onChange={(e) => setDetails(e.target.value)} maxLength={500} placeholder="Anything the keepers should know? (optional)" />}
        <label className="check">
          <input type="checkbox" checked={alsoBlock} onChange={(e) => setAlsoBlock(e.target.checked)} /> Block them: you stop seeing each other in search, feeds and chat, and they can't friend you
        </label>
        <div className="row">
          <span className="spacer" />
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={busy || (!reason && !alsoBlock)} onClick={submit}>
            {reason ? 'Send report' : 'Block'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- hall (feed)

function Hall({ me }: { me: RealmMe }) {
  const view = useContext(ProfileCtx)
  const [items, setItems] = useState<RealmActivity[] | null>(null)
  const [more, setMore] = useState(true)
  const [reporting, setReporting] = useState<ReportTarget | null>(null)
  const load = useCallback(() => api.realm<RealmActivity[]>('GET', 'feed').then((a) => {
    setItems(a)
    setMore(a.length >= 40)
  }), [])
  useEffect(() => {
    load()
    const t = setInterval(load, 20000)
    return () => clearInterval(t)
  }, [load])

  const cheer = async (a: RealmActivity, el: HTMLElement) => {
    const r = await api.realm<{ cheered: boolean; cheers: number }>('POST', `activities/${a.id}/cheer`)
    setItems((list) => list?.map((x) => (x.id === a.id ? { ...x, cheered: r.cheered, cheers: r.cheers } : x)) ?? null)
    if (r.cheered) {
      const rect = el.getBoundingClientRect()
      burst(rect.left + rect.width / 2, rect.top, RARITY_COLORS.gold, 16, 0.7)
      sfx.cheer()
    }
  }

  if (!items) return <div className="spinner" />
  if (!items.length)
    return (
      <div className="panel empty-hall">
        <div style={{ fontSize: '2.4rem' }}>🕯️</div>
        <h3>The hall is quiet</h3>
        <p className="muted">Add friends or join a guild, and their wins show up here. Your own milestones appear as you play.</p>
      </div>
    )
  return (
    <div className="feed">
      {items.map((a) => (
        <article key={a.id} className={`feed-item kind-${a.kind}`}>
          <button className="person-open" onClick={() => view(a.user.username)} title="View profile">
            <UserAvatar user={a.user} size={42} />
          </button>
          <div className="feed-body">
            <div>
              <strong>{a.user.username === me.username ? 'You' : a.user.display_name}</strong> {a.text}
            </div>
            <div className="faint small">{timeAgo(a.created_at)}</div>
          </div>
          <span className="feed-icon" aria-hidden>{a.icon}</span>
          <button className={`cheer ${a.cheered ? 'on' : ''}`} onClick={(e) => cheer(a, e.currentTarget)} title={a.cheered ? 'Undo cheer' : 'Cheer!'}>
            <Icon name="heart" size={14} /> {a.cheers || ''}
          </button>
          {a.user.username !== me.username && (
            <button className="flag" title="Report or block" onClick={() => setReporting({ username: a.user.username, display_name: a.user.display_name, activity_id: a.id })}>
              ⚑
            </button>
          )}
        </article>
      ))}
      {reporting && <SafetyDialog target={reporting} onClose={() => setReporting(null)} onBlocked={load} />}
      {more && (
        <button
          className="btn ghost sm"
          onClick={() =>
            api.realm<RealmActivity[]>('GET', `feed?before=${items[items.length - 1].id}`).then((a) => {
              setItems([...items, ...a])
              setMore(a.length >= 40)
            })
          }
        >
          Older…
        </button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- friends

function Friends({ onChanged }: { onChanged: () => void }) {
  const [data, setData] = useState<RealmFriends | null>(null)
  const [q, setQ] = useState('')
  const [results, setResults] = useState<(RealmUser & { relation: string })[]>([])
  const [reporting, setReporting] = useState<ReportTarget | null>(null)
  const toast = useToast()
  const load = useCallback(() => api.realm<RealmFriends>('GET', 'friends').then(setData), [])
  useEffect(() => {
    load()
  }, [load])
  useEffect(() => {
    if (q.trim().length < 2) {
      setResults([])
      return
    }
    const t = setTimeout(() => api.realm<(RealmUser & { relation: string })[]>('GET', `users/search?q=${encodeURIComponent(q.trim())}`).then(setResults), 300)
    return () => clearTimeout(t)
  }, [q])

  const add = async (username: string) => {
    const r = await api.realm<{ status: string }>('POST', 'friends/request', { username })
    toast(r.status === 'accepted' ? '🤝 You are now friends!' : '📨 Friend request sent', `@${username}`)
    sfx.click()
    setResults((list) => list.map((u) => (u.username === username ? { ...u, relation: r.status === 'accepted' ? 'friend' : 'outgoing' } : u)))
    load()
  }
  const accept = async (id: number) => {
    await api.realm('POST', `friends/${id}/accept`)
    sfx.cheer()
    load()
    onChanged()
  }
  const remove = async (id: number) => {
    await api.realm('DELETE', `friends/${id}`)
    load()
    onChanged()
  }

  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel">
        <h3>🔎 Find adventurers</h3>
        <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by username or name" />
        {results.length > 0 && (
          <div className="people" style={{ marginTop: 10 }}>
            {results.map((u) => (
              <PersonRow key={u.id} user={u}>
                {u.relation === 'friend' ? (
                  <span className="chip small">🤝 Friends</span>
                ) : u.relation === 'outgoing' ? (
                  <span className="chip small">📨 Requested</span>
                ) : (
                  <button className="btn sm primary" onClick={() => add(u.username)}>
                    {u.relation === 'incoming' ? 'Accept' : '+ Add'}
                  </button>
                )}
              </PersonRow>
            ))}
          </div>
        )}
      </section>
      {data && data.incoming.length > 0 && (
        <section className="panel">
          <h3>📨 Friend requests</h3>
          <div className="people">
            {data.incoming.map((u) => (
              <PersonRow key={u.id} user={u}>
                <button className="btn sm primary" onClick={() => accept(u.friendship_id)}>Accept</button>
                <button className="btn sm ghost" onClick={() => remove(u.friendship_id)}>Decline</button>
              </PersonRow>
            ))}
          </div>
        </section>
      )}
      <section className="panel">
        <h3>👥 Your friends {data ? `(${data.friends.length})` : ''}</h3>
        {!data ? (
          <div className="spinner" />
        ) : data.friends.length === 0 ? (
          <p className="muted small">No friends yet. Search above, or share your username: friends find each other by name.</p>
        ) : (
          <div className="people">
            {data.friends.map((u) => (
              <PersonRow key={u.id} user={u} showWeek>
                <button className="btn sm ghost" onClick={() => setReporting({ username: u.username, display_name: u.display_name })} title="Report or block">
                  ⚑
                </button>
                <button className="btn sm ghost danger" onClick={() => window.confirm(`Remove ${u.display_name} from your friends?`) && remove(u.friendship_id)} title="Remove friend">
                  ✕
                </button>
              </PersonRow>
            ))}
          </div>
        )}
        {data && data.outgoing.length > 0 && <div className="faint small" style={{ marginTop: 8 }}>Waiting on: {data.outgoing.map((u) => '@' + u.username).join(', ')}</div>}
      </section>
      {reporting && <SafetyDialog target={reporting} onClose={() => setReporting(null)} onBlocked={() => (load(), onChanged())} />}
    </div>
  )
}

function PersonRow({ user, children, showWeek, extra }: { user: RealmUser; children?: React.ReactNode; showWeek?: boolean; extra?: React.ReactNode }) {
  const view = useContext(ProfileCtx)
  return (
    <div className="person">
      <button className="person-open" onClick={() => view(user.username)} title="View profile">
        <UserAvatar user={user} size={40} />
      </button>
      <div className="person-info clickable" onClick={() => view(user.username)}>
        <div className="person-name">
          {user.display_name} <span className="faint small">@{user.username}</span>
          {extra}
        </div>
        <div className="faint small">
          Level {user.level} {user.title}, streak {user.streak}
          {showWeek && `, ${user.week.xp} XP and ${user.week.applications} applied this week`}
        </div>
      </div>
      <div className="person-actions">{children}</div>
    </div>
  )
}

// ---------------------------------------------------------------- party

function PartyTab({ me, onChanged }: { me: RealmMe; onChanged: () => void }) {
  const [party, setParty] = useState<RealmParty | null | undefined>(undefined)
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [editGoal, setEditGoal] = useState(false)
  const toast = useToast()
  const load = useCallback(() => api.realm<{ party: RealmParty | null }>('GET', 'parties/mine').then((r) => setParty(r.party)), [])
  useEffect(() => {
    load()
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [load])

  const act = async (fn: () => Promise<{ party: RealmParty | null }>) => {
    setError(null)
    try {
      const r = await fn()
      setParty(r.party)
      onChanged()
    } catch (e) {
      setError((e as Error).message)
      sfx.error()
    }
  }

  if (party === undefined) return <div className="spinner" />
  if (!party)
    return (
      <div className="grid-2">
        <section className="panel">
          <h3>Start a party</h3>
          <p className="muted small">A party is 2-{6} friends chasing one weekly goal together, like "10 applications between us". Small groups, real accountability.</p>
          <form className="row" onSubmit={(e) => (e.preventDefault(), act(() => api.realm('POST', 'parties', { name })))}>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="Party name, e.g. The Night Owls" maxLength={40} required style={{ flex: 1 }} />
            <button className="btn primary">Create</button>
          </form>
        </section>
        <section className="panel">
          <h3>🔑 Join with a code</h3>
          <p className="muted small">Got a 6-letter party code from a friend? Enter it here.</p>
          <form className="row" onSubmit={(e) => (e.preventDefault(), act(() => api.realm('POST', 'parties/join', { code })))}>
            <input type="text" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="ABC123" maxLength={8} required style={{ flex: 1, textTransform: 'uppercase', letterSpacing: '0.2em' }} />
            <button className="btn">Join</button>
          </form>
        </section>
        {error && <div className="error-box small">{error}</div>}
      </div>
    )

  const goal = GOALS[party.goal_kind]
  const pct = Math.min(100, (party.progress / Math.max(1, party.goal_target)) * 100)
  const top = Math.max(1, ...party.members.map((m) => m.week[party.goal_kind]))
  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel party-card">
        <div className="row">
          <h2 style={{ margin: 0 }}>{party.name}</h2>
          <span className="spacer" />
          <button
            className="chip toggle"
            title="Copy the invite code"
            onClick={() => navigator.clipboard.writeText(party.code).then(() => toast('📋 Party code copied', `Send ${party.code} to a friend so they can join.`))}
          >
            🔑 {party.code}
          </button>
        </div>
        <div className="party-goal">
          <div className="row small">
            <strong>
              {goal.icon} Weekly goal: {party.goal_target} {goal.label}
            </strong>
            <span className="spacer" />
            <span className={pct >= 100 ? 'gold' : 'muted'}>{pct >= 100 ? 'Goal reached! +100 XP each' : `${party.progress} / ${party.goal_target} · +100 XP each when reached`}</span>
          </div>
          <div className={`bar ${pct >= 100 ? 'gold' : ''}`} style={{ height: 14, marginTop: 6 }}>
            <div style={{ width: `${pct}%` }} />
          </div>
          {party.leader &&
            (editGoal ? (
              <GoalEditor party={party} onSave={(g) => act(() => api.realm('PATCH', 'parties/mine', g)).then(() => setEditGoal(false))} />
            ) : (
              <button className="btn sm ghost" style={{ marginTop: 8 }} onClick={() => setEditGoal(true)}>
                ✏️ Change goal
              </button>
            ))}
        </div>
        <div className="party-members">
          {party.members.map((m) => (
            <div key={m.id} className="pm">
              <UserAvatar user={m} size={38} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="person-name">
                  {m.display_name} {m.leader && <span title="Party leader">👑</span>} {m.username === me.username && <span className="faint small">(you)</span>}
                </div>
                <div className="bar" style={{ height: 7, marginTop: 4 }}>
                  <div style={{ width: `${(m.week[party.goal_kind] / top) * 100}%` }} />
                </div>
              </div>
              <strong className="pm-count">{m.week[party.goal_kind]}</strong>
            </div>
          ))}
          {party.members.length < party.max && <div className="faint small">Room for {party.max - party.members.length} more. Share the code {party.code}.</div>}
        </div>
      </section>
      <Chat messages={party.messages} me={me} onSend={(text) => act(() => api.realm('POST', 'parties/mine/chat', { text }))} placeholder="Message your party…" />
      {error && <div className="error-box small">{error}</div>}
      <button className="btn sm ghost danger" style={{ alignSelf: 'flex-start' }} onClick={() => window.confirm('Leave this party?') && act(() => api.realm('POST', 'parties/leave'))}>
        🚪 Leave party
      </button>
    </div>
  )
}

function GoalEditor({ party, onSave }: { party: RealmParty; onSave: (g: { goal_kind: string; goal_target: number }) => void }) {
  const [kind, setKind] = useState(party.goal_kind)
  const [target, setTarget] = useState(party.goal_target)
  return (
    <div className="row" style={{ marginTop: 8 }}>
      <select value={kind} onChange={(e) => setKind(e.target.value as RealmParty['goal_kind'])} style={{ maxWidth: 220 }}>
        {Object.entries(GOALS).map(([k, g]) => (
          <option key={k} value={k}>
            {g.icon} {g.label}
          </option>
        ))}
      </select>
      <input type="number" min={1} max={100000} value={target} onChange={(e) => setTarget(Number(e.target.value))} style={{ maxWidth: 110 }} />
      <button className="btn sm primary" onClick={() => onSave({ goal_kind: kind, goal_target: Math.max(1, target) })}>
        Save
      </button>
    </div>
  )
}

function Chat({ messages, me, onSend, placeholder }: { messages: RealmMessage[]; me: RealmMe; onSend: (text: string) => Promise<void> | void; placeholder: string }) {
  const [text, setText] = useState('')
  const [reporting, setReporting] = useState<ReportTarget | null>(null)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight })
  }, [messages.length])
  return (
    <section className="panel chat">
      <h3>💬 Chat</h3>
      <div className="chat-log" ref={box}>
        {messages.length === 0 && <div className="faint small">No messages yet. Say hi!</div>}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.user.username === me.username ? 'mine' : ''}`}>
            <span className="msg-avatar">{m.user.avatar}</span>
            <div className="msg-bubble">
              <div className="msg-head">
                <strong>{m.user.display_name}</strong> <span className="faint">{timeAgo(m.created_at)}</span>
              </div>
              <div className="msg-text">{linkify(m.text)}</div>
            </div>
            {m.user.username !== me.username && (
              <button className="flag" title="Report or block" onClick={() => setReporting({ username: m.user.username, display_name: m.user.display_name, message_id: m.id })}>
                ⚑
              </button>
            )}
          </div>
        ))}
      </div>
      {reporting && <SafetyDialog target={reporting} onClose={() => setReporting(null)} />}
      <form
        className="row"
        onSubmit={async (e) => {
          e.preventDefault()
          if (!text.trim()) return
          const t = text
          setText('')
          await onSend(t)
        }}
      >
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} maxLength={500} style={{ flex: 1 }} />
        <button className="btn">Send</button>
      </form>
    </section>
  )
}

// ---------------------------------------------------------------- guild

function GuildTab({ me, onChanged }: { me: RealmMe; onChanged: () => void }) {
  const [guild, setGuild] = useState<RealmGuild | null | undefined>(undefined)
  const [list, setList] = useState<RealmGuildSummary[]>([])
  const [q, setQ] = useState('')
  const [form, setForm] = useState({ name: '', tag: '', emblem: '🏰', description: '', public: true })
  const [invite, setInvite] = useState('')
  const [error, setError] = useState<string | null>(null)
  const toast = useToast()
  const load = useCallback(() => api.realm<{ guild: RealmGuild | null }>('GET', 'guilds/mine').then((r) => setGuild(r.guild)), [])
  useEffect(() => {
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [load])
  useEffect(() => {
    if (guild !== null) return
    const t = setTimeout(() => api.realm<RealmGuildSummary[]>('GET', `guilds?q=${encodeURIComponent(q)}`).then(setList), 250)
    return () => clearTimeout(t)
  }, [guild, q])

  const act = async (fn: () => Promise<{ guild: RealmGuild | null }>, celebrate = false) => {
    setError(null)
    try {
      const r = await fn()
      setGuild(r.guild)
      onChanged()
      if (celebrate) {
        sfx.levelUp()
        burst(window.innerWidth / 2, window.innerHeight / 3, RARITY_COLORS.Epic, 50, 1.2)
      }
    } catch (e) {
      setError((e as Error).message)
      sfx.error()
    }
  }

  if (guild === undefined) return <div className="spinner" />
  if (!guild)
    return (
      <div className="col" style={{ gap: 14 }}>
        <section className="panel">
          <div className="row">
            <h3 style={{ margin: 0 }}>🏰 Guilds recruiting</h3>
            <span className="spacer" />
            <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search guilds" style={{ maxWidth: 220 }} />
          </div>
          {list.length === 0 ? (
            <p className="muted small" style={{ marginTop: 10 }}>No public guilds yet. Found the first one below!</p>
          ) : (
            <div className="guild-list">
              {list.map((g) => (
                <div key={g.id} className="guild-row">
                  <span className="guild-emblem">{g.emblem}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="person-name">
                      {g.name} <span className="guild-tag">[{g.tag}]</span>
                    </div>
                    <div className="faint small">{g.description || 'No description'} · {g.members}/{g.max} members, {g.week_xp} XP this week</div>
                  </div>
                  <button className="btn sm primary" disabled={g.members >= g.max} onClick={() => act(() => api.realm('POST', `guilds/${g.id}/join`, {}), true)}>
                    Join
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
        <div className="grid-2">
          <form className="panel col" onSubmit={(e) => (e.preventDefault(), act(() => api.realm('POST', 'guilds', form), true))}>
            <h3 style={{ margin: 0 }}>⚒️ Found a guild</h3>
            <div className="row">
              <input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Guild name" minLength={3} maxLength={40} required style={{ flex: 2 }} />
              <input type="text" value={form.tag} onChange={(e) => setForm({ ...form, tag: e.target.value.toUpperCase() })} placeholder="TAG" minLength={2} maxLength={5} required style={{ flex: 1, textTransform: 'uppercase' }} />
            </div>
            <div className="emblems">
              {EMBLEMS.map((em) => (
                <button type="button" key={em} className={form.emblem === em ? 'on' : ''} onClick={() => setForm({ ...form, emblem: em })}>
                  {em}
                </button>
              ))}
            </div>
            <input type="text" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="What's your guild about? (optional)" maxLength={300} />
            <label className="check small">
              <input type="checkbox" checked={form.public} onChange={(e) => setForm({ ...form, public: e.target.checked })} /> Anyone can find and join (otherwise invite code only)
            </label>
            <button className="btn primary">Found guild</button>
          </form>
          <form className="panel col" onSubmit={(e) => (e.preventDefault(), act(() => api.realm('POST', 'guilds/join-code', { invite_code: invite }), true))}>
            <h3 style={{ margin: 0 }}>🗝️ Have an invite code?</h3>
            <p className="muted small" style={{ margin: 0 }}>Private guilds hand out invite codes.</p>
            <input type="text" value={invite} onChange={(e) => setInvite(e.target.value.toUpperCase())} placeholder="Invite code" maxLength={10} required style={{ letterSpacing: '0.15em' }} />
            <button className="btn">Join guild</button>
          </form>
        </div>
        {error && <div className="error-box small">{error}</div>}
      </div>
    )

  const gold = guild.tiers[guild.tiers.length - 1].xp
  const pct = Math.min(100, (guild.week_xp / gold) * 100)
  return (
    <div className="col" style={{ gap: 14 }}>
      <section className="panel guild-hall">
        <div className="guild-banner">
          <span className="guild-emblem big">{guild.emblem}</span>
          <div>
            <h2 style={{ margin: 0 }}>
              {guild.name} <span className="guild-tag">[{guild.tag}]</span>
            </h2>
            <div className="faint small">
              {guild.members}/{guild.max} members · {guild.public ? 'Public' : 'Invite only'} · you are {guild.role === 'leader' ? 'the leader 👑' : guild.role === 'officer' ? 'an officer ⭐' : 'a member'}
            </div>
            {guild.description && <p className="muted small" style={{ margin: '6px 0 0' }}>{guild.description}</p>}
          </div>
          <span className="spacer" />
          {guild.invite_code && (
            <button className="chip toggle" onClick={() => navigator.clipboard.writeText(guild.invite_code!).then(() => toast('📋 Invite code copied', guild.invite_code!))}>
              🗝️ {guild.invite_code}
            </button>
          )}
        </div>
        <div className="guild-quest">
          <div className="row small">
            <strong>Weekly guild quest: earn XP together</strong>
            <span className="faint">· every member gets +40 XP per chest opened</span>
            <span className="spacer" />
            <span className="gold">{guild.week_xp} XP</span>
          </div>
          <div className="chest-track">
            <div className="chest-fill" style={{ width: `${pct}%` }} />
            {guild.tiers.map((t) => (
              <div key={t.name} className={`chest ${guild.week_xp >= t.xp ? 'open' : ''}`} style={{ left: `${(t.xp / gold) * 100}%` }} title={`${t.name}: ${t.xp} XP`}>
                <span>{guild.week_xp >= t.xp ? t.icon : '🔒'}</span>
                <small>{t.xp}</small>
              </div>
            ))}
          </div>
        </div>
      </section>
      <div className="grid-2">
        <section className="panel">
          <h3>🛡️ Members</h3>
          <div className="people">
            {guild.member_list.map((m) => (
              <PersonRow key={m.id} user={m} showWeek extra={<span title={m.role}>{m.role === 'leader' ? ' 👑' : m.role === 'officer' ? ' ⭐' : ''}</span>}>
                {guild.role === 'leader' && m.username !== me.username && (
                  <button className="btn sm ghost" title={m.role === 'officer' ? 'Make member' : 'Make officer'} onClick={() => act(() => api.realm('POST', `guilds/mine/members/${m.id}/role`, { role: m.role === 'officer' ? 'member' : 'officer' }))}>
                    {m.role === 'officer' ? '⬇️' : '⭐'}
                  </button>
                )}
                {guild.role !== 'member' && m.role !== 'leader' && m.username !== me.username && !(guild.role === 'officer' && m.role === 'officer') && (
                  <button className="btn sm ghost danger" title="Remove from guild" onClick={() => window.confirm(`Remove ${m.display_name} from the guild?`) && act(() => api.realm('POST', `guilds/mine/members/${m.id}/kick`))}>
                    ✕
                  </button>
                )}
              </PersonRow>
            ))}
          </div>
        </section>
        <Chat messages={guild.messages} me={me} onSend={(text) => act(() => api.realm('POST', 'guilds/mine/chat', { text }))} placeholder="Message your guild…" />
      </div>
      {error && <div className="error-box small">{error}</div>}
      <button className="btn sm ghost danger" style={{ alignSelf: 'flex-start' }} onClick={() => window.confirm('Leave this guild?') && act(() => api.realm('POST', 'guilds/leave'))}>
        🚪 Leave guild
      </button>
    </div>
  )
}

// ---------------------------------------------------------------- ranks

function Ranks({ me }: { me: RealmMe }) {
  const [scope, setScope] = useState<'friends' | 'guild' | 'global'>('friends')
  const [metric, setMetric] = useState<'xp' | 'applications' | 'hunts' | 'quests'>('xp')
  const [board, setBoard] = useState<RealmBoard | null>(null)
  useEffect(() => {
    api.realm<RealmBoard>('GET', `leaderboard?scope=${scope}&metric=${metric}`).then(setBoard)
  }, [scope, metric])
  const label = { xp: 'XP', applications: 'applied', hunts: 'decisions', quests: 'quests' }[metric]
  const podium = board?.rows.slice(0, 3) ?? []
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="row">
        <div className="seg">
          {(['friends', 'guild', 'global'] as const).map((s) => (
            <button key={s} className={scope === s ? 'on' : ''} onClick={() => setScope(s)} disabled={s === 'guild' && !me.guild}>
              {s === 'friends' ? '👥 Friends' : s === 'guild' ? '🏰 Guild' : '🌍 Realm'}
            </button>
          ))}
        </div>
        <span className="spacer" />
        <select value={metric} onChange={(e) => setMetric(e.target.value as typeof metric)} style={{ maxWidth: 200 }}>
          <option value="xp">XP this week</option>
          <option value="applications">Applications</option>
          <option value="hunts">🎯 Hunt decisions</option>
          <option value="quests">📜 Quests</option>
        </select>
      </div>
      {!board ? (
        <div className="spinner" />
      ) : (
        <>
          {podium.length > 0 && (
            <div className="podium">
              {[podium[1], podium[0], podium[2]].map((r, i) =>
                r ? (
                  <div key={r.id} className={`podium-spot p${r.rank} ${r.you ? 'you' : ''}`}>
                    <UserAvatar user={r} size={i === 1 ? 64 : 50} />
                    <div className="podium-name">{r.you ? 'You' : r.display_name}</div>
                    <div className="podium-score">
                      {r.week[metric]} <small>{label}</small>
                    </div>
                    <div className="podium-block">{['🥈', '🥇', '🥉'][i]}</div>
                  </div>
                ) : (
                  <div key={i} className="podium-spot empty" />
                ),
              )}
            </div>
          )}
          <section className="panel">
            <div className="faint small" style={{ marginBottom: 8 }}>Week {board.week} · resets every Monday</div>
            {board.rows.length <= 1 && scope === 'friends' && <p className="muted small">Add friends to have someone to race. Friendly competition only: everyone wins when anyone gets hired.</p>}
            <ol className="rank-board">
              {board.rows.map((r) => (
                <li key={r.id} className={r.you ? 'you' : ''}>
                  <span className="board-rank">{r.rank}</span>
                  <UserAvatar user={r} size={34} />
                  <span className="board-name">
                    {r.you ? 'You' : r.display_name} <span className="faint small">Lv {r.level}</span>
                  </span>
                  <strong className="gold">
                    {r.week[metric]} <small className="faint">{label}</small>
                  </strong>
                </li>
              ))}
            </ol>
          </section>
        </>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- profile settings

function ProfileTab({ me, status, onChanged, onStatus, onSignedOut }: { me: RealmMe; status: RealmStatus; onChanged: () => void; onStatus: (s: RealmStatus) => void; onSignedOut: () => void }) {
  const [displayName, setDisplayName] = useState(me.display_name)
  const [bio, setBio] = useState(me.bio)
  const toast = useToast()
  const patch = async (body: Record<string, unknown>) => {
    await api.realm('PATCH', 'me', body)
    onChanged()
  }
  return (
    <div className="grid-2">
      <section className="panel col">
        <h3 style={{ margin: 0 }}>🪪 How others see you</h3>
        <label className="field">
          Display name
          <input type="text" value={displayName} maxLength={40} onChange={(e) => setDisplayName(e.target.value)} onBlur={() => displayName.trim() && displayName !== me.display_name && patch({ display_name: displayName.trim() })} />
        </label>
        <label className="field">
          Bio
          <input type="text" value={bio} maxLength={200} placeholder="e.g. Sysadmin looking for remote work. Ask me about PowerShell." onChange={(e) => setBio(e.target.value)} onBlur={() => bio !== me.bio && patch({ bio })} />
        </label>
        <div className="field">
          Avatar
          <div className="emblems">
            {AVATARS.map((a) => (
              <button
                type="button"
                key={a}
                className={me.avatar === a ? 'on' : ''}
                onClick={async () => {
                  await api.saveSettings({ avatar: a })
                  await patch({ avatar: a })
                  sfx.click()
                }}
              >
                {a}
              </button>
            ))}
          </div>
        </div>
      </section>
      <section className="panel col">
        <h3 style={{ margin: 0 }}>Privacy</h3>
        <label className="check">
          <input type="checkbox" checked={me.discoverable} onChange={(e) => patch({ discoverable: e.target.checked })} /> Others can find me by searching, and I appear on the realm leaderboard
        </label>
        <label className="check">
          <input type="checkbox" checked={me.share_activity} onChange={(e) => patch({ share_activity: e.target.checked })} /> Share my milestones (level ups, achievements, applications) with friends and guildmates
        </label>
        <label className="check">
          <input type="checkbox" checked={status.share_details} onChange={async (e) => onStatus(await api.realmPrefs(e.target.checked))} /> Include job titles and companies in shared milestones
        </label>
        <div className="info-box small">Your resume, notes, cover letters and job searches always stay {kept('on this computer', 'private to your account')}.</div>
        <BlockedList />
        {status.builtin ? (
          <div className="faint small">This is this JobQuest’s own tavern: everyone who uses it can find you here (unless you turn that off above).</div>
        ) : (
          <>
            <div className="faint small">Realm: {status.url}</div>
            <button
              className="btn sm ghost danger"
              style={{ alignSelf: 'flex-start' }}
              onClick={async () => {
                await api.realmLogout()
                toast('Signed out of the realm', 'Everything else keeps working.')
                onSignedOut()
              }}
            >
              Sign out
            </button>
          </>
        )}
      </section>
    </div>
  )
}

function BlockedList() {
  const [blocked, setBlocked] = useState<{ username: string; display_name: string; avatar: string }[]>([])
  const load = useCallback(() => api.realm<typeof blocked>('GET', 'blocks').then(setBlocked).catch(() => undefined), [])
  useEffect(() => {
    load()
  }, [load])
  if (!blocked.length) return null
  return (
    <div className="field">
      Blocked
      <div className="people">
        {blocked.map((b) => (
          <div key={b.username} className="person">
            <span style={{ fontSize: '1.3rem' }}>{b.avatar}</span>
            <div className="person-info">
              {b.display_name} <span className="faint small">@{b.username}</span>
            </div>
            <button className="btn sm ghost" onClick={() => api.realm('DELETE', `blocks/${b.username}`).then(load)}>
              Unblock
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

/** Plain text with http(s) links made clickable (React escapes everything else). */
function linkify(text: string): React.ReactNode[] {
  return text.split(/(https?:\/\/[^\s<>"]+)/g).map((part, i) =>
    /^https?:\/\//.test(part) ? (
      <a key={i} href={part} target="_blank" rel="noreferrer noopener">
        {part.length > 60 ? part.slice(0, 57) + '…' : part}
      </a>
    ) : (
      part
    ),
  )
}
