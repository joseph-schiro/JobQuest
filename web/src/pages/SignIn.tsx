import { useEffect, useState, type FormEvent } from 'react'
import { api, type InviteInfo, type Me } from '../api'
import { FrogSprite } from '../builder/Frog'
import { ScoutSprite } from '../components/Scout'
import { WizardSprite } from '../components/Wizard'
import { setMe } from '../host'
import './SignIn.css'

type Mode = 'signin' | 'setup' | 'join' | 'reset'

function linkCode(prefix: string) {
  const path = window.location.pathname
  return path.startsWith(prefix) ? decodeURIComponent(path.slice(prefix.length).split('/')[0]) : ''
}

/** The way in to a shared JobQuest: sign in, accept an invite, set a new password, or (once) set up the owner. */
export function SignIn({ me }: { me: Me }) {
  const joinCode = linkCode('/join/')
  const resetCode = linkCode('/reset/')
  const initial: Mode = joinCode ? 'join' : resetCode ? 'reset' : me.needs_setup ? 'setup' : 'signin'
  const [mode, setMode] = useState<Mode>(initial)
  const [invite, setInvite] = useState<InviteInfo | null>(null)
  const [linkError, setLinkError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const c = joinCode || resetCode
    if (!c) return
    api
      .inviteInfo(c)
      .then((info) => {
        setInvite(info)
        if (info.username) setUsername(info.username)
      })
      .catch((e) => setLinkError((e as Error).message))
  }, [joinCode, resetCode])

  const finish = async () => {
    window.history.replaceState(null, '', '/')
    setMe(await api.me())
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (mode === 'signin') await api.login(username, password)
      else if (mode === 'setup') await api.setupOwner({ username, password, display_name: name, code })
      else if (mode === 'join') await api.join({ code: joinCode, username, password, display_name: name })
      else await api.resetPassword(resetCode, password)
      await finish()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  const backToSignIn = () => {
    window.history.replaceState(null, '', '/')
    setLinkError(null)
    setMode('signin')
  }

  const heading =
    mode === 'join'
      ? invite?.from
        ? `${invite.from} saved you a seat`
        : 'You’re invited'
      : mode === 'reset'
        ? 'Pick a new password'
        : mode === 'setup'
          ? 'Make this JobQuest yours'
          : me.house
            ? `Welcome back to ${me.house.replace(/^the /i, 'the ')}`
            : 'Welcome back'

  return (
    <div className="signin">
      <div className="signin-cover">
        <div className="signin-brand">
          <img src="/favicon.svg" alt="" />
          <span>JobQuest</span>
        </div>
        <p className="signin-tag">{me.house ? `${me.house}. A job hunt with good company.` : 'A job hunt with good company.'}</p>
        <div className="signin-party" aria-hidden="true">
          <WizardSprite size={76} mood="happy" />
          <ScoutSprite size={70} mood="happy" />
          <FrogSprite size={64} mood="idle" />
        </div>
      </div>
      <div className="signin-card">
        <h1>{heading}</h1>
        {mode === 'join' && (
          <p className="signin-lede">
            JobQuest searches the job boards for you, sorts the real openings from the noise, and helps you write, practice and keep track, with a little game to keep you going. Your resume and everything you save stay private to you.
          </p>
        )}
        {mode === 'setup' && <p className="signin-lede">You’re the first one here, so this account runs the place: you pick the AI, and you invite everyone else. The setup code is in the JobQuest log on the host computer.</p>}
        {mode === 'reset' && invite?.username && (
          <p className="signin-lede">
            For <strong>{invite.username}</strong>. You’ll be signed in everywhere else again from scratch.
          </p>
        )}

        {linkError ? (
          <div className="signin-problem">
            <p>{linkError}</p>
            <button className="btn" onClick={backToSignIn}>
              I already have an account
            </button>
          </div>
        ) : (
          <form className="signin-form" onSubmit={submit}>
            {mode === 'setup' && (
              <label className="field">
                Setup code
                <input type="text" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" spellCheck={false} required />
              </label>
            )}
            {(mode === 'join' || mode === 'setup') && (
              <label className="field">
                Your name
                <span className="hint">What friends see, like “Sam” or “Sam R.”</span>
                <input type="text" value={name} onChange={(e) => setName(e.target.value)} autoComplete="nickname" maxLength={40} required />
              </label>
            )}
            {mode !== 'reset' && (
              <label className="field">
                Username
                <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" spellCheck={false} required />
              </label>
            )}
            <label className="field">
              {mode === 'signin' ? 'Password' : 'Choose a password'}
              {mode !== 'signin' && <span className="hint">At least 8 characters. A short sentence works well.</span>}
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} minLength={mode === 'signin' ? undefined : 8} required />
            </label>
            {error && <div className="error-box">{error}</div>}
            <button className="btn primary signin-go" disabled={busy}>
              {busy ? 'One moment…' : mode === 'signin' ? 'Sign in' : mode === 'join' ? 'Join JobQuest' : mode === 'reset' ? 'Save and sign in' : 'Create my account'}
            </button>
            {mode === 'signin' && <p className="signin-foot">Forgot your password? Ask the person who invited you for a reset link.</p>}
            {(mode === 'join' || mode === 'reset') && (
              <button type="button" className="linkish signin-foot" onClick={backToSignIn}>
                I already have an account
              </button>
            )}
          </form>
        )}
      </div>
    </div>
  )
}
