import { useEffect, useState, type FormEvent } from 'react'
import { api, timeAgo, type Me, type PeopleState, type ShareState } from '../api'
import { setMe } from '../host'
import { Icon } from './Icon'
import { useToast } from './Toasts'
import './Sharing.css'

const GUIDE = 'https://github.com/joseph-schiro/JobQuest/blob/main/HOSTING.md'

async function copy(text: string, toast: ReturnType<typeof useToast>) {
  try {
    await navigator.clipboard.writeText(text)
    toast('Copied', 'Send it to them however you like: text, email, chat.')
  } catch {
    window.prompt('Copy this link:', text)
  }
}

/** The owner's switch: run this JobQuest for family and friends too. */
export function ShareSettings({ me }: { me: Me }) {
  const [state, setState] = useState<ShareState | null>(null)
  const [url, setUrl] = useState('')
  const [owner, setOwner] = useState({ display_name: '', username: '', password: '' })
  const [busy, setBusy] = useState(false)
  const [restarting, setRestarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api
      .share()
      .then((s) => {
        setState(s)
        setUrl(s.public_urls[0] ?? '')
      })
      .catch(() => setState(null))
  }, [])
  if (!state) return null

  /** Restart, wait for the new JobQuest to answer, then reload the page (which then asks everyone to sign in). */
  const restart = async () => {
    setRestarting(true)
    try {
      await api.restart()
    } catch {
      /* it may already be going down */
    }
    await new Promise((r) => setTimeout(r, 2500))
    for (let i = 0; i < 90; i++) {
      try {
        const r = await fetch('/api/health', { cache: 'no-store' })
        if (r.ok) {
          window.location.reload()
          return
        }
      } catch {
        /* not up yet */
      }
      await new Promise((r) => setTimeout(r, 1000))
    }
    setRestarting(false)
    setError('JobQuest didn’t come back on its own. Open it again from the Start menu.')
  }

  const save = async (enabled: boolean, e?: FormEvent) => {
    e?.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const next = await api.saveShare({ enabled, public_urls: url.trim() ? [url.trim()] : [], owner: enabled && !state.has_owner ? owner : undefined })
      setState(next)
      setUrl(next.public_urls[0] ?? '')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel col share">
      <h3>Share JobQuest with family and friends</h3>
      {state.running ? (
        <p className="muted small share-lede">
          Sharing is on{state.public_urls[0] ? (
            <>
              {' '}at <a href={state.public_urls[0]}>{state.public_urls[0]}</a>
            </>
          ) : null}
          . Everyone signs in with their own account, sees only their own jobs and notes, and uses this computer’s AI.
        </p>
      ) : (
        <p className="muted small share-lede">
          Let other people use JobQuest from any browser, on a phone or a laptop, without installing anything. Each person gets a private account: their resume, jobs and
          journal are theirs alone. This computer does the work for everyone, so it needs to stay on.
        </p>
      )}

      {!state.forced && (
      <form className="col share-form" onSubmit={(e) => save(true, e)}>
        {!state.has_owner && !state.enabled && (
          <fieldset className="share-owner">
            <legend>Your own sign-in</legend>
            <p className="faint small">You’ll use this to sign in from other devices. You run the place: you invite people and choose the AI.</p>
            <div className="grid-3">
              <label className="field">
                Your name
                <input type="text" value={owner.display_name} onChange={(e) => setOwner({ ...owner, display_name: e.target.value })} maxLength={40} required />
              </label>
              <label className="field">
                Username
                <input type="text" value={owner.username} onChange={(e) => setOwner({ ...owner, username: e.target.value })} autoCapitalize="none" spellCheck={false} autoComplete="username" required />
              </label>
              <label className="field">
                Password
                <input type="password" value={owner.password} onChange={(e) => setOwner({ ...owner, password: e.target.value })} minLength={8} autoComplete="new-password" required />
              </label>
            </div>
          </fieldset>
        )}
        <label className="field">
          Web address
          <span className="hint">
            The https:// address your tunnel gives you (Tailscale Funnel or Cloudflare Tunnel). You can add it later. <a href={GUIDE} target="_blank" rel="noreferrer">How to get one free ↗</a>
          </span>
          <input type="text" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://jobquest.your-name.ts.net" spellCheck={false} inputMode="url" />
        </label>
        {error && <div className="error-box">{error}</div>}
        <div className="row">
          <button className="btn primary" disabled={busy}>
            {state.enabled ? 'Save address' : 'Turn on sharing'}
          </button>
          {state.enabled && (
            <button type="button" className="btn ghost" disabled={busy} onClick={() => save(false)}>
              Turn off sharing
            </button>
          )}
        </div>
      </form>
      )}
      {state.forced && (
        <p className="faint small">
          Sharing and its web address are set by this server’s own settings (JOBQUEST_HOST_MODE and JOBQUEST_PUBLIC_URLS), so they’re changed there.
        </p>
      )}
      {state.restart_needed && (
        <div className="info-box share-restart">
          <Icon name="bell" size={16} />
          <span>
            <b>Restart JobQuest to finish.</b>
            {state.enabled && !me.host_mode && ' After that you’ll sign in with the username and password you just picked.'}
            <span className="row" style={{ marginTop: 8 }}>
              <button className="btn sm primary" disabled={restarting} onClick={restart}>
                {restarting ? 'Restarting…' : 'Restart now'}
              </button>
            </span>
          </span>
        </div>
      )}
    </section>
  )
}

/** The owner's list: who uses this JobQuest, and invite links for anyone new. */
export function FamilyPanel({ me }: { me: Me }) {
  const [data, setData] = useState<PeopleState | null>(null)
  const [house, setHouse] = useState(me.house ?? '')
  const [note, setNote] = useState('')
  const [link, setLink] = useState<{ text: string; kind: 'join' | 'reset'; who: string } | null>(null)
  const toast = useToast()
  useEffect(() => {
    api.hostPeople().then(setData)
  }, [])
  if (!data) return null

  const invite = async (e: FormEvent) => {
    e.preventDefault()
    const made = await api.createInvite(note.trim())
    setData(made)
    setLink({ text: made.link, kind: 'join', who: note.trim() })
    setNote('')
  }
  const act = async (work: Promise<PeopleState>) => {
    try {
      setData(await work)
    } catch (err) {
      toast('That didn’t work', (err as Error).message)
    }
  }

  return (
    <section className="panel col family">
      <h3>Family and friends</h3>
      <label className="field family-house">
        What do you call this JobQuest?
        <span className="hint">Shown on the sign-in page, like “The Schiro house”. Optional.</span>
        <input
          type="text"
          value={house}
          maxLength={40}
          placeholder="The Schiro house"
          onChange={(e) => setHouse(e.target.value)}
          onBlur={async () => setMe({ ...me, house: (await api.setHouse(house)).house })}
        />
      </label>
      <form className="family-invite" onSubmit={invite}>
        <label className="field">
          Invite someone
          <span className="hint">Each link works once, for one person, and expires in a week.</span>
          <div className="row">
            <input type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Who’s it for? (just for you to tell links apart)" maxLength={60} />
            <button className="btn primary">Make a link</button>
          </div>
        </label>
      </form>
      {link && (
        <div className="family-link">
          <div className="small">
            {link.kind === 'join' ? <>Invite link{link.who ? ` for ${link.who}` : ''}:</> : <>Password reset link for {link.who}:</>} it’s shown only once.
          </div>
          <div className="row">
            <code>{link.text}</code>
            <button className="btn sm" onClick={() => copy(link.text, toast)}>
              Copy link
            </button>
            {link.kind === 'join' && (
              <button className="btn sm ghost" onClick={() => copy(inviteMessage(link.text, link.who, me), toast)}>
                Copy a message with it
              </button>
            )}
          </div>
        </div>
      )}
      <ul className="family-people">
        {data.people.map((p) => (
          <li key={p.id} className={p.disabled ? 'paused' : ''}>
            <div className="family-who">
              <strong>{p.display_name}</strong> <span className="faint">@{p.username}</span>
              {p.role === 'owner' && <span className="chip small">You</span>}
              {p.disabled && <span className="chip small">Paused</span>}
              <div className="faint small">
                {p.last_seen ? `Last here ${timeAgo(p.last_seen)}` : 'Hasn’t signed in yet'}
                {p.data_mb != null && ` · ${p.data_mb} MB`}
              </div>
            </div>
            {p.role !== 'owner' && (
              <div className="family-actions">
                <button
                  className="btn sm ghost"
                  onClick={async () => {
                    const made = await api.resetLink(p.id)
                    setLink({ text: made.link, kind: 'reset', who: p.display_name })
                  }}
                >
                  Reset password
                </button>
                <button className="btn sm ghost" onClick={() => act(api.setPersonPaused(p.id, !p.disabled))}>
                  {p.disabled ? 'Let back in' : 'Pause'}
                </button>
                <button
                  className="btn sm ghost danger"
                  onClick={() => {
                    if (window.confirm(`Remove ${p.display_name}? Their account and everything they kept in JobQuest (resume, jobs, notes) is deleted for good. The daily backups keep a copy for up to a week, then that's gone too.`)) act(api.removePerson(p.id))
                  }}
                >
                  Remove
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {data.invites.filter((i) => i.kind === 'join').length > 0 && (
        <div className="family-open col">
          <div className="small muted">Links not used yet</div>
          {data.invites
            .filter((i) => i.kind === 'join')
            .map((i) => (
              <div key={i.id} className="row small">
                <span>{i.note || 'Invite'}</span>
                <span className="faint">expires {new Date(i.expires_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</span>
                <span className="spacer" />
                <button className="btn sm ghost" onClick={() => act(api.cancelInvite(i.id))}>
                  Cancel
                </button>
              </div>
            ))}
        </div>
      )}
      {data.backups && (
        <p className="faint small family-backups">
          <Icon name="shield" size={14} className="lead" />
          {`Everyone's data is backed up once a day, and the last week of copies is kept${data.backups.last ? ` (newest ${timeAgo(data.backups.last)})` : ''}, in ${data.backups.folder}.`}{' '}
          A copy on another drive is still a good idea now and then.
        </p>
      )}
    </section>
  )
}

/** A friendly note to send with an invite link. */
function inviteMessage(link: string, who: string, me: Me) {
  const name = who.trim().replace(/^(for|to)\s+/i, '').replace(/^(my|our)\s+/i, '').split(/\s+/)[0] ?? ''
  const hi = /^\p{Lu}/u.test(name) ? `Hi ${name}!` : 'Hi!' // "Alexis R." or "for Mom", but not "my sister"
  return `${hi} I set up JobQuest${me.house ? ` (${me.house})` : ''} for job hunting: it searches the big job boards for you, sorts out the real openings, and helps with resumes, cover letters and interview practice. Nobody else on it sees your resume or your jobs.\n\nHere's your invite (it works once, for the next week): ${link}\n\n${me.name ?? ''}`.trim()
}

/** Signed in to a shared JobQuest: who you are, a new password, and signing out. */
export function AccountSettings({ me }: { me: Me }) {
  const [old, setOld] = useState('')
  const [next, setNext] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const change = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await api.changePassword(old, next)
      setOld('')
      setNext('')
      setMsg({ ok: true, text: 'Password changed.' })
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message })
    }
  }
  return (
    <section className="panel col account">
      <div className="row">
        <h3 style={{ margin: 0 }}>Your account</h3>
        <span className="spacer" />
        <button
          className="btn sm ghost"
          onClick={async () => {
            await api.logout().catch(() => undefined)
            setMe(await api.me())
          }}
        >
          Sign out
        </button>
      </div>
      <p className="muted small" style={{ margin: 0 }}>
        Signed in as <strong>{me.name}</strong> (@{me.username}).
      </p>
      <p className="small" style={{ margin: 0 }}>
        <a href="/api/profile/export" download>
          Download a copy of your data
        </a>{' '}
        <span className="faint">(your resume details, applications, notes, journal and people, as readable files)</span>
      </p>
      <form className="row account-password" onSubmit={change}>
        <input type="password" placeholder="Current password" value={old} onChange={(e) => setOld(e.target.value)} autoComplete="current-password" required />
        <input type="password" placeholder="New password (8+ characters)" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={8} required />
        <button className="btn sm">Change password</button>
      </form>
      {msg && <div className={`small ${msg.ok ? 'good' : 'bad'}`}>{msg.text}</div>}
    </section>
  )
}
