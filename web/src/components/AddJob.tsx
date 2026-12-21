import { useState } from 'react'
import { Icon } from './Icon'
import { api } from '../api'
import { sfx } from '../game/sfx'
import './AddJob.css'
import { kept } from '../host'

/** Bring in a job from anywhere: paste the posting or a recruiter's message, or give a link. */
export function AddJobButton({ onAdded, className = 'btn sm' }: { onAdded: (id: number) => void; className?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button className={className} onClick={() => setOpen(true)}>
        <Icon name="plus" size={16} /> Check a job
      </button>
      {open && (
        <AddJobModal
          onClose={() => setOpen(false)}
          onAdded={(id) => {
            setOpen(false)
            onAdded(id)
          }}
        />
      )}
    </>
  )
}

function AddJobModal({ onClose, onAdded }: { onClose: () => void; onAdded: (id: number) => void }) {
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [company, setCompany] = useState('')
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api.addManualJob({ text, url: url || null, title: title || null, company: company || null })
      sfx.claim()
      onAdded(r.id)
    } catch (err) {
      sfx.error()
      setError((err as Error).message)
      if (/title/i.test((err as Error).message)) setMore(true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <form className="modal addjob" onClick={(e) => e.stopPropagation()} onSubmit={submit} aria-label="Check a job">
        <div className="row">
          <h2 style={{ margin: 0 }}>🔍 Check a job</h2>
          <span className="spacer" />
          <button type="button" className="btn sm ghost" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          Found something on LinkedIn, Indeed, in an email, or got a recruiter message? Paste it here. JobQuest sizes up the fit, checks whether it's legit, and boils it down to the
          facts. It lands in your Quest Log.
        </p>
        <textarea
          rows={10}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={'Paste the whole job posting or recruiter message here…\n\nTip: on most sites, click into the description, press Ctrl+A then Ctrl+C.'}
          autoFocus
        />
        <label className="field">
          Link to the posting <span className="hint">Optional. For company career pages, JobQuest can read the page itself if you don't paste anything.</span>
          <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
        </label>
        {more ? (
          <div className="grid-2">
            <label className="field">
              Job title
              <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} />
            </label>
            <label className="field">
              Company
              <input type="text" value={company} onChange={(e) => setCompany(e.target.value)} />
            </label>
          </div>
        ) : (
          <button type="button" className="btn sm ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setMore(true)}>
            ✏️ Add the title and company myself
          </button>
        )}
        {error && <div className="error-box small">{error}</div>}
        <div className="row">
          <span className="faint small">{kept('Stays on this computer.', 'Private to your account.')} Nothing is posted anywhere.</span>
          <span className="spacer" />
          <button className="btn primary" disabled={busy || (text.trim().length < 120 && !url.trim())}>
            {busy ? <span className="spinner" /> : '🔍'} {busy ? 'Reading…' : 'Check it'}
          </button>
        </div>
      </form>
    </div>
  )
}
