import { useEffect, useState } from 'react'
import { UpdateSettings } from '../components/Updates'
import { VoiceSettings } from '../components/VoiceSettings'
import { api, timeAgo, type SettingsResponse, type Settings, type SourceInfo } from '../api'
import { AIWizard } from '../components/wizard/AIWizard'
import { TagInput } from '../components/TagInput'
import { Icon } from '../components/Icon'
import { PowerControls } from '../components/Power'
import { ThemePicker } from '../components/ThemePicker'
import { usePower } from '../game/power'
import { useToast } from '../components/Toasts'
import { isCalm, setCalm } from '../game/calm'
import { isMuted, setMuted } from '../game/sfx'
import { getChatter, setChatter, WIZARD_NAME, type Chatter } from '../game/wizard'
import { AccountSettings, FamilyPanel, ShareSettings } from '../components/Sharing'
import { isGuest, useMe } from '../host'
import { askToNotify } from '../notify'

const SECRET_LABELS: Record<string, string> = {
  usajobs_api_key: 'USAJOBS API key',
  adzuna_app_key: 'Adzuna app key',
  jooble_api_key: 'Jooble API key',
  serpapi_api_key: 'SerpApi API key',
}
const BOARD_EXAMPLES: Record<string, [string, string]> = {
  greenhouse: ['boards.greenhouse.io/', 'spacex'],
  lever: ['jobs.lever.co/', 'palantir'],
  ashby: ['jobs.ashbyhq.com/', 'ramp'],
  workable: ['apply.workable.com/', 'cloudshare'],
  recruitee: ['', 'bunq.recruitee.com → bunq'],
  smartrecruiters: ['jobs.smartrecruiters.com/', 'Visa'],
  workday: ['', ''],
}
const PLAIN_LABELS: Record<string, keyof Settings> = {
  usajobs_email: 'usajobs_email',
  adzuna_app_id: 'adzuna_app_id',
}

export function SettingsPage({ onChanged }: { onChanged: () => void }) {
  const [data, setData] = useState<SettingsResponse | null>(null)
  const toast = useToast()
  const me = useMe()
  const guest = isGuest(me) // using someone else's shared JobQuest: its AI, power and updates are the owner's

  const load = () => api.settings().then(setData)
  useEffect(() => {
    load()
  }, [])
  if (!data) return <div className="spinner" />
  const s = data.settings

  const save = async (changes: Partial<Settings>) => {
    try {
      await api.saveSettings(changes)
      await load()
      onChanged()
    } catch (e) {
      toast('Save failed', (e as Error).message)
    }
  }
  const setLocal = (changes: Partial<Settings>) => setData({ ...data, settings: { ...s, ...changes } })

  return (
    <div className="settings-page">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p>Set things up once, then let JobQuest get on with it.</p>
        </div>
      </header>

      {me?.host_mode && <AccountSettings me={me} />}

      {!guest && (
        <section className="panel col">
          <h3>Your AI</h3>
          <AIWizard mode="settings" onDone={onChanged} />
          <PowerSettings />
        </section>
      )}


      <section className="panel col">
        <h3>Job search</h3>
        <p className="muted small" style={{ margin: 0 }}>Only jobs at or above both bars reach your matches and send a notification.</p>
        <Slider label="Minimum fit" value={s.min_match} onChange={(v) => setLocal({ min_match: v })} onCommit={(v) => save({ min_match: v })} />
        <Slider label="Minimum trustworthiness" value={s.min_legit} onChange={(v) => setLocal({ min_legit: v })} onCommit={(v) => save({ min_legit: v })} />
        <label className="check">
          <input
            type="checkbox"
            checked={s.notifications}
            onChange={(e) => {
              if (e.target.checked && me?.host_mode) askToNotify() // a shared JobQuest notifies through the browser
              save({ notifications: e.target.checked })
            }}
          />{' '}
          {me?.host_mode ? 'Notifications' : 'Desktop notifications'} for new matches and reminders
        </label>
        <label className="check">
          <input type="checkbox" checked={s.paused} onChange={(e) => save({ paused: e.target.checked })} /> Pause searching for now
        </label>
        <details className="more">
          <summary>
            More options <Icon name="chevron" size={16} />
          </summary>
          <div className="col" style={{ paddingTop: 6 }}>
        <div className="grid-2">
          <label className="field">
            Scan every (minutes)
            <input type="number" min={15} max={1440} value={s.scan_interval_minutes} onChange={(e) => setLocal({ scan_interval_minutes: Number(e.target.value) })} onBlur={() => save({ scan_interval_minutes: Math.max(15, s.scan_interval_minutes) })} />
          </label>
          <label className="field">
            AI reviews per scan
            <span className="hint">Max new jobs per scan that get the full AI fit + legitimacy check. Raise for more coverage, lower to save time or API cost.</span>
            <input type="number" min={1} max={100} value={s.ai_budget_per_scan} onChange={(e) => setLocal({ ai_budget_per_scan: Number(e.target.value) })} onBlur={() => save({ ai_budget_per_scan: Math.max(1, s.ai_budget_per_scan) })} />
          </label>
        </div>
        {!guest && (
          <>
            <div className="row">
              <button
                type="button"
                className="btn sm ghost"
                onClick={() => {
                  if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission()
                  api.testNotification()
                }}
              >
                Send a test notification
              </button>
            </div>
            <AutostartToggle />
            <div className="row">
              <button type="button" className="btn sm ghost" onClick={() => save({ tour_done: false })}>
                Replay the welcome tour
              </button>
              <span className="faint small">Where JobQuest lives, bookmarking, and the desktop shortcut.</span>
            </div>
          </>
        )}
          </div>
        </details>
      </section>

      <details className="more settings-sites">
        <summary>
          Job sites JobQuest searches <Icon name="chevron" size={16} />
        </summary>
        <div className="col" style={{ gap: 18, paddingTop: 8 }}>
      <BigBoards data={data} save={save} guest={guest} />

      <section className="panel col">
        <h3>Job feeds</h3>
        <p className="muted small" style={{ margin: 0 }}>
          Official and public job feeds. Each one is checked at most as often as its owners ask.
        </p>
        {data.sources.filter((src) => !src.unofficial).map((src) => (
          <div key={src.key} className="panel tight col" style={{ gap: 8 }}>
            <div className="row">
              <label className="check" style={{ fontWeight: 700 }}>
                <input type="checkbox" checked={!!s.sources[src.key]} onChange={(e) => save({ sources: { ...s.sources, [src.key]: e.target.checked } })} />
                {src.label}
              </label>
              <span className="muted small">{src.description}</span>
              <span className="spacer" />
              {src.needs_keys.length > 0 && (src.configured ? <span className="chip small"><Icon name="key" size={13} /> Key saved</span> : <a className="small" href={src.homepage} target="_blank" rel="noreferrer">Get a free key</a>)}
            </div>
            {s.sources[src.key] && <SourceStatus src={src} />}
            {src.key === 'google_jobs' && s.sources[src.key] && (
              <div className="faint small">
                Google Jobs gathers listings from LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster, CareerBuilder and company sites. Sign up free at SerpApi, copy
                your API key from its dashboard, and paste it below. Used {s.google_jobs_used?.month === new Date().toISOString().slice(0, 7) ? s.google_jobs_used.count ?? 0 : 0} of{' '}
                {s.google_jobs_monthly} searches this month.
              </div>
            )}
            {src.needs_keys.length > 0 && s.sources[src.key] && (
              <div className="grid-2">
                {src.needs_keys.map((k) =>
                  k in SECRET_LABELS ? (
                    <SecretField key={k} name={k} label={SECRET_LABELS[k]} isSet={data.secrets[k]} onSaved={load} />
                  ) : (
                    <label className="field" key={k}>
                      {k === 'usajobs_email' ? 'Email you registered with' : 'App ID'}
                      <input type="text" value={String(s[PLAIN_LABELS[k]] ?? '')} onChange={(e) => setLocal({ [PLAIN_LABELS[k]]: e.target.value } as Partial<Settings>)} onBlur={(e) => save({ [PLAIN_LABELS[k]]: e.target.value } as Partial<Settings>)} />
                    </label>
                  ),
                )}
              </div>
            )}
            {src.key in BOARD_EXAMPLES && s.sources[src.key] && (
              <label className="field">
                Companies to watch
                {src.key === 'workday' ? (
                  <span className="hint">
                    Paste the company's careers page address when it's on Workday, e.g. <code>https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite</code>. Many
                    large employers use it; search “<i>company name</i> careers” and look for <code>myworkdayjobs.com</code> in the address.
                  </span>
                ) : (
                  <span className="hint">
                    The company's board slug, e.g. for <code>{BOARD_EXAMPLES[src.key][0]}<b>{BOARD_EXAMPLES[src.key][1]}</b></code> enter{' '}
                    <code>{BOARD_EXAMPLES[src.key][1]}</code>.
                  </span>
                )}
                <TagInput value={s.watchlist[src.key] ?? []} onChange={(v) => save({ watchlist: { ...s.watchlist, [src.key]: v } })} placeholder="company-slug" />
              </label>
            )}
          </div>
        ))}
        <div className="faint small">Job data courtesy of Remotive, Remote OK, Himalayas, Jobicy and the other sources above. Every listing links back to its original posting.</div>
      </section>
        </div>
      </details>

      {me && !guest && <ShareSettings me={me} />}
      {me?.host_mode && !guest && <FamilyPanel me={me} />}

      <DisplaySettings theme={s.theme} onChanged={onChanged} />

      {!guest && <VoiceSettings />}

      {!guest && <UpdateSettings />}

      {!me?.host_mode && (
        <section className="panel col">
          <h3>Your data</h3>
          <p className="muted small" style={{ margin: 0 }}>
            Everything JobQuest keeps is in <code>%LOCALAPPDATA%\JobQuest</code> on this computer.{' '}
            <a href="/api/profile/export" download>
              Download a copy
            </a>{' '}
            as readable files: your resume details, applications with their dates and notes, cover letters, journal and people.
          </p>
        </section>
      )}

    </div>
  )
}

/** How hard the local AI works (only when it runs on this computer). */
function PowerSettings() {
  const { power, change } = usePower(15000)
  if (!power || !power.local) return null
  return (
    <div className="col settings-power">
      <div>
        <strong>How hard it works</strong>
        <p className="muted small" style={{ margin: '2px 0 0' }}>
          A local AI can use a lot of your graphics card, memory and processor while it thinks. Low power is gentler and slower; Full power is
          fastest, best for when you’re away.
        </p>
      </div>
      <PowerControls power={power} onChange={change} />
    </div>
  )
}

/** Indeed, LinkedIn, Dice, ClearanceJobs and Built In: no public API, so they need the user's informed opt-in. */
function BigBoards({ data, save, guest = false }: { data: SettingsResponse; save: (c: Partial<Settings>) => Promise<void>; guest?: boolean }) {
  const s = data.settings
  const boards = data.sources.filter((src) => src.unofficial)
  const [asking, setAsking] = useState(false)
  const [understood, setUnderstood] = useState(false)
  if (guest && !s.scrapers_ok) {
    return (
      <section className="panel col big-boards">
        <h3 style={{ margin: 0 }}>The big job boards</h3>
        <p className="muted small" style={{ margin: 0 }}>
          Indeed, LinkedIn, Dice, ClearanceJobs and Built In are off on this JobQuest. The person who runs it can turn them on in their settings.
        </p>
      </section>
    )
  }
  return (
    <section className="panel col big-boards">
      <div className="row">
        <h3 style={{ margin: 0 }}>The big job boards</h3>
        <span className="spacer" />
        {s.scrapers_ok && !guest && (
          <button className="btn sm ghost" onClick={() => save({ scrapers_ok: false })}>
            Turn off
          </button>
        )}
      </div>
      {!s.scrapers_ok ? (
        <>
          <p className="muted small" style={{ margin: 0 }}>
            Indeed, LinkedIn, Dice, ClearanceJobs and Built In carry most job listings, but they don’t offer an API. JobQuest can read their public job search the way a
            visitor would: a few searches every few hours, never signed in.
          </p>
          {!asking ? (
            <div>
              <button className="btn sm primary" onClick={() => setAsking(true)}>
                Search the big boards too…
              </button>
            </div>
          ) : (
            <div className="info-box col" style={{ gap: 8 }}>
              <b>Before you turn this on</b>
              <div className="small">
                These sites’ terms of service don’t allow automated access. JobQuest keeps it light (a handful of searches every few hours, a pause between every
                request, no sign-in, no proxies, no CAPTCHA solving) and backs off for hours the moment a site pushes back. Sites can still block it at any time,
                and they change their pages without warning, so results may stop until JobQuest is updated. Your accounts on those sites are never touched.
              </div>
              <label className="check small">
                <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} /> I understand, and I’m using this for my own job
                search.
              </label>
              <div className="row">
                <button className="btn sm primary" disabled={!understood} onClick={() => save({ scrapers_ok: true }).then(() => api.scan())}>
                  Turn on the big boards
                </button>
                <button className="btn sm ghost" onClick={() => setAsking(false)}>
                  Not now
                </button>
              </div>
            </div>
          )}
        </>
      ) : (
        <>
          <p className="muted small" style={{ margin: 0 }}>
            On. Each board is searched every few hours with your target roles and locations. Links to these sites also work in “Check a job”.
          </p>
          {boards.map((src) => (
            <div key={src.key} className="panel tight col" style={{ gap: 6 }}>
              <div className="row">
                <label className="check" style={{ fontWeight: 700 }}>
                  <input type="checkbox" checked={!!s.sources[src.key]} onChange={(e) => save({ sources: { ...s.sources, [src.key]: e.target.checked } })} />
                  {src.label}
                </label>
                <span className="muted small">{src.description.replace(/ ?Unofficial[^.]*\.?/, '')}</span>
              </div>
              {s.sources[src.key] && <SourceStatus src={src} />}
            </div>
          ))}
        </>
      )}
    </section>
  )
}

function SourceStatus({ src }: { src: SourceInfo }) {
  const st = src.status
  if (!st) return <div className="faint small">Not searched yet.</div>
  if (st.blocked_until) {
    const until = new Date(st.blocked_until).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    return (
      <div className="small source-status warn">
        <Icon name="pause" size={13} /> Taking a break until {until}: {st.error}
      </div>
    )
  }
  if (st.error)
    return (
      <div className="small source-status bad">
        <Icon name="alert" size={13} /> Last try {timeAgo(st.at)}: {st.error}
      </div>
    )
  return (
    <div className="small source-status ok">
      <Icon name="check" size={13} /> Searched {timeAgo(st.at)}: {st.fetched} found, {st.new} new
    </div>
  )
}

function AutostartToggle() {
  const [state, setState] = useState<{ supported: boolean; enabled: boolean } | null>(null)
  useEffect(() => {
    api.autostart().then(setState)
  }, [])
  if (!state?.supported) return null
  return (
    <label className="check">
      <input type="checkbox" checked={state.enabled} onChange={(e) => api.setAutostart(e.target.checked).then(setState)} /> Start JobQuest when I log in to
      Windows (lives quietly in the tray)
    </label>
  )
}

function Slider({ label, value, onChange, onCommit }: { label: string; value: number; onChange: (v: number) => void; onCommit: (v: number) => void }) {
  return (
    <label className="field">
      <div className="row">
        {label}
        <span className="spacer" />
        <strong className="gold">{value}%</strong>
      </div>
      <input type="range" min={0} max={100} step={5} value={value} onChange={(e) => onChange(Number(e.target.value))} onMouseUp={(e) => onCommit(Number((e.target as HTMLInputElement).value))} onKeyUp={(e) => onCommit(Number((e.target as HTMLInputElement).value))} onTouchEnd={(e) => onCommit(Number((e.target as HTMLInputElement).value))} />
    </label>
  )
}

function SecretField({ name, label, isSet, onSaved }: { name: string; label: string; isSet: boolean; onSaved: () => void }) {
  const [value, setValue] = useState('')
  return (
    <label className="field">
      {label} {isSet && <span className="hint">Saved</span>}
      <div className="row">
        <input type="password" value={value} placeholder={isSet ? '••••••••' : ''} onChange={(e) => setValue(e.target.value)} style={{ flex: 1 }} autoComplete="off" />
        <button type="button" className="btn sm" disabled={!value} onClick={() => api.saveSecret(name, value).then(() => (setValue(''), onSaved()))}>
          Save
        </button>
      </div>
    </label>
  )
}

function DisplaySettings({ theme, onChanged }: { theme: string; onChanged: () => void }) {
  const [calm, setCalmState] = useState(isCalm())
  const [muted, setMutedState] = useState(isMuted())
  const [chatter, setChatterState] = useState<Chatter>(getChatter())
  return (
    <section className="panel col">
      <h3>Look and sound</h3>
      <ThemePicker current={theme} level={99} onChanged={onChanged} />
      <label className="check">
        <input
          type="checkbox"
          checked={calm}
          onChange={(e) => {
            setCalm(e.target.checked)
            setCalmState(e.target.checked)
          }}
        />{' '}
        Calm mode: no sparkles, confetti or sound effects, and minimal animation (for low-energy days)
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={!muted}
          onChange={(e) => {
            setMuted(!e.target.checked)
            setMutedState(!e.target.checked)
          }}
        />{' '}
        Sound effects
      </label>
      <label className="field" style={{ maxWidth: 420 }}>
        {WIZARD_NAME}, the wizard who does the AI work
        <select
          value={chatter}
          onChange={(e) => {
            setChatter(e.target.value as Chatter)
            setChatterState(e.target.value as Chatter)
          }}
        >
          <option value="lots">Chatty: greets you and tells jokes when poked</option>
          <option value="some">Some: talks while he works (default)</option>
          <option value="quiet">Quiet: no speech bubbles</option>
        </select>
      </label>
    </section>
  )
}
