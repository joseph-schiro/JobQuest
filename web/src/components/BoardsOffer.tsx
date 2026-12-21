import { useState } from 'react'
import { api } from '../api'
import { Icon } from './Icon'

/** Home: the big job boards are off. Offer them right here (with the same honest note as Settings), once. */
export function BoardsOffer({ onDone }: { onDone: () => void }) {
  const [hidden, setHidden] = useState(() => {
    try {
      return localStorage.getItem('jq-boards-offer') === 'no'
    } catch {
      return false
    }
  })
  const [asking, setAsking] = useState(false)
  const [understood, setUnderstood] = useState(false)
  if (hidden) return null
  const dismiss = () => {
    try {
      localStorage.setItem('jq-boards-offer', 'no')
    } catch {
      /* private window */
    }
    setHidden(true)
  }
  return (
    <section className="boards-offer">
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <span className="next-icon">
          <Icon name="search" size={22} />
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <h3 style={{ margin: '2px 0 4px' }}>Search Indeed, LinkedIn, Dice and Built In too</h3>
          <p className="muted small" style={{ margin: 0 }}>
            Right now JobQuest only searches the free job feeds, which are mostly smaller remote-work sites. The big boards carry most listings. For Glassdoor,
            ZipRecruiter, Monster and more, add a free Google Jobs key in Settings → Job sites.
          </p>
          {asking && (
            <div className="info-box col" style={{ gap: 8, marginTop: 10 }}>
              <div className="small">
                These sites don’t offer an API, and their terms don’t allow automated access. JobQuest reads their public job search the way a visitor would: a
                handful of searches every few hours, a pause between requests, never signed in, and it backs off for hours if a site pushes back. A site can still
                block it, or change its pages, at any time.
              </div>
              <label className="check small">
                <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} /> I understand, and I’m using this for my own job search.
              </label>
            </div>
          )}
        </div>
      </div>
      <div className="row" style={{ justifyContent: 'flex-end' }}>
        {!asking ? (
          <button className="btn sm primary" onClick={() => setAsking(true)}>
            Turn them on…
          </button>
        ) : (
          <button
            className="btn sm primary"
            disabled={!understood}
            onClick={async () => {
              await api.saveSettings({ scrapers_ok: true })
              await api.scan()
              dismiss()
              onDone()
            }}
          >
            Turn on and search now
          </button>
        )}
        <button className="btn sm ghost" onClick={dismiss}>
          Not now
        </button>
      </div>
    </section>
  )
}
