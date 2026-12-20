import { useEffect, useState } from 'react'
import { api, type UpdateStatus } from '../api'
import { useServerEvents } from '../events'
import { Icon } from './Icon'
import './Voices.css'

function mb(n: number) {
  return `${(n / 1048576).toFixed(0)} MB`
}

/** The download-and-install part, shared by the banner and Settings. */
function InstallControls({ status, onStatus }: { status: UpdateStatus; onStatus: (s: UpdateStatus) => void }) {
  const [error, setError] = useState<string | null>(null)
  const d = status.download
  const downloading = d.state === 'downloading'
  useEffect(() => {
    if (!downloading) return
    const t = window.setInterval(() => api.updates().then(onStatus), 800)
    return () => window.clearInterval(t)
  }, [downloading, onStatus])
  if (!status.can_install) {
    return (
      <a className="btn sm primary" href={status.latest?.url ?? status.page} target="_blank" rel="noreferrer">
        Get it from GitHub <Icon name="right" size={14} />
      </a>
    )
  }
  return (
    <>
      {d.state === 'ready' ? (
        <button
          className="btn sm primary"
          onClick={() =>
            api
              .installUpdate()
              .then(() => setError(null))
              .catch((e: Error) => setError(e.message))
          }
        >
          Install and restart
        </button>
      ) : downloading ? (
        <span className="small">
          <span className="spinner" /> Downloading… {d.total ? `${Math.round((100 * d.done) / d.total)}% of ${mb(d.total)}` : mb(d.done)}
        </span>
      ) : (
        <button className="btn sm primary" onClick={() => api.downloadUpdate().then(onStatus).catch((e: Error) => setError(e.message))}>
          <Icon name="download" size={14} /> Download {status.latest?.asset ? `(${mb(status.latest.asset.size)})` : ''}
        </button>
      )}
      {(d.state === 'error' || error) && <span className="small bad">{error ?? d.error}</span>}
    </>
  )
}

/** A quiet banner when a newer JobQuest is out (once per version; "Not now" hides it). */
export function UpdateBanner() {
  const [status, setStatus] = useState<UpdateStatus | null>(null)
  const [notes, setNotes] = useState(false)
  useEffect(() => {
    api.updates().then(setStatus).catch(() => undefined)
  }, [])
  useServerEvents((e) => {
    if (e.type === 'update') api.updates().then(setStatus)
  })
  if (!status?.available || status.dismissed || !status.latest) return null
  return (
    <div className="update-banner" role="status">
      <div className="update-line">
        <Icon name="spark" size={16} />
        <span>
          <b>JobQuest {status.latest.version}</b> is out.{' '}
          <button className="linkish" onClick={() => setNotes(!notes)}>
            {notes ? 'Hide what’s new' : 'What’s new?'}
          </button>
        </span>
        <span className="spacer" />
        <InstallControls status={status} onStatus={setStatus} />
        <button className="btn sm ghost" onClick={() => api.dismissUpdate().then(setStatus)}>
          Not now
        </button>
      </div>
      {notes && <pre className="update-notes">{status.latest.notes || 'No notes for this release.'}</pre>}
    </div>
  )
}

/** Settings → Updates. */
export function UpdateSettings() {
  const [status, setStatus] = useState<UpdateStatus | null>(null)
  const [checking, setChecking] = useState(false)
  useEffect(() => {
    api.updates().then(setStatus)
  }, [])
  if (!status) return null
  const check = async () => {
    setChecking(true)
    try {
      setStatus(await api.checkUpdates())
    } finally {
      setChecking(false)
    }
  }
  return (
    <section className="panel col">
      <h3>Updates</h3>
      <div className="row">
        <span>
          You have JobQuest <b>{status.current}</b>.{' '}
          {status.available && status.latest
            ? `Version ${status.latest.version} is available.`
            : status.checked_at
              ? status.error ?? (status.latest ? 'That’s the newest version.' : 'No releases have been published yet.')
              : ''}
        </span>
        <span className="spacer" />
        <button className="btn sm" onClick={check} disabled={checking}>
          {checking ? <span className="spinner" /> : <Icon name="search" size={14} />} Check now
        </button>
      </div>
      {status.available && status.latest && (
        <>
          <pre className="update-notes">{status.latest.notes || 'No notes for this release.'}</pre>
          <div className="row">
            <InstallControls status={status} onStatus={setStatus} />
          </div>
        </>
      )}
      <label className="check">
        <input type="checkbox" checked={status.auto_check} onChange={(e) => api.saveSettings({ update_check: e.target.checked }).then(() => api.updates().then(setStatus))} />
        Look for updates once a day
      </label>
      <div className="faint small">
        JobQuest asks GitHub for the newest release on{' '}
        <a href={status.page} target="_blank" rel="noreferrer">
          the Releases page
        </a>
        , and checks every download against GitHub’s fingerprint for it before installing. Nothing about you is sent.
      </div>
    </section>
  )
}
