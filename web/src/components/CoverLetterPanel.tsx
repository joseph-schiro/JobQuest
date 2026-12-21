import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  timeAgo,
  type Contact,
  type CoverLetter,
  type JobDetail,
  type LetterLength,
  type LetterOptions,
  type LetterTone,
} from '../api'
import { useServerEvents } from '../events'
import { useToast } from './Toasts'
import './CoverLetter.css'

const TONES: { value: LetterTone; label: string; hint: string }[] = [
  { value: 'warm', label: '🤝 Warm & direct', hint: 'Confident and human. The default.' },
  { value: 'formal', label: '🎩 Formal', hint: 'Polished, for government and traditional employers.' },
  { value: 'enthusiastic', label: 'Enthusiastic', hint: 'Upbeat, but still specific.' },
  { value: 'concise', label: '⚙️ Concise & technical', hint: 'Short sentences, concrete specifics.' },
]
const LENGTHS: { value: LetterLength; label: string }[] = [
  { value: 'short', label: 'Short (~200 words)' },
  { value: 'standard', label: 'Standard (~300)' },
  { value: 'detailed', label: 'Detailed (~400)' },
]
const TONE_NAME: Record<LetterTone, string> = { warm: 'Warm', formal: 'Formal', enthusiastic: 'Enthusiastic', concise: 'Concise' }

type Draft = { id: number; text: string; base: string } // base = what the server has saved

const countWords = (text: string) => (text.match(/[A-Za-z0-9][\w'’-]*/g) ?? []).length

export function CoverLetterPanel({
  job,
  aiReady,
  onChanged,
  onMarkApplied,
}: {
  job: JobDetail
  aiReady: boolean
  onChanged: () => void
  onMarkApplied: () => void
}) {
  const [letters, setLetters] = useState<CoverLetter[] | null>(null)
  const [activeId, setActiveId] = useState<number | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [saving, setSaving] = useState(false)
  const [composing, setComposing] = useState(false)
  const [options, setOptions] = useState<LetterOptions>({ tone: 'warm', length: 'standard', instructions: '' })
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const toast = useToast()

  const active = letters?.find((l) => l.id === activeId) ?? null
  const dirty = draft != null && draft.text !== draft.base

  // Keep the editor in step with the selected version. Unsaved typing is never overwritten.
  if (active && active.status === 'ready' && (draft === null || draft.id !== active.id || (!dirty && draft.base !== active.content))) {
    setDraft({ id: active.id, text: active.content, base: active.content })
  }

  const load = useCallback(
    async (selectId?: number) => {
      const list = await api.letters(job.id)
      setLetters(list)
      setActiveId((current) => selectId ?? (list.some((l) => l.id === current) ? current : (list[0]?.id ?? null)))
    },
    [job.id],
  )

  useEffect(() => {
    load().catch((e: Error) => setError(e.message))
  }, [load])

  useServerEvents((e) => {
    if (e.type === 'letter' && e.data.job_id === job.id) {
      load()
      if (e.data.status === 'ready') onChanged()
    }
  })

  const save = useCallback(async () => {
    if (!draft || draft.text === draft.base) return
    setSaving(true)
    try {
      const saved = await api.saveLetter(draft.id, draft.text)
      setLetters((list) => list?.map((l) => (l.id === saved.id ? saved : l)) ?? list)
      setDraft((d) => (d && d.id === saved.id ? { ...d, base: saved.content } : d))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }, [draft])

  // Autosave a moment after typing stops.
  const saveRef = useRef(save)
  useEffect(() => {
    saveRef.current = save
  }, [save])
  useEffect(() => {
    if (!dirty) return
    const timer = setTimeout(() => {
      saveRef.current()
    }, 1200)
    return () => clearTimeout(timer)
  }, [dirty, draft?.text])
  // Closing the drawer mid-sentence still keeps the words.
  useEffect(() => {
    return () => {
      saveRef.current()
    }
  }, [])

  const startCompose = () => {
    if (active) setOptions({ tone: active.tone, length: active.length, instructions: active.instructions ?? '' })
    setComposing(true)
  }

  const create = async () => {
    setError(null)
    try {
      await save()
      const letter = await api.createLetter(job.id, options)
      setComposing(false)
      setSent(false)
      await load(letter.id)
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const switchTo = async (id: number) => {
    await save()
    setActiveId(id)
  }

  const copy = async () => {
    if (!draft) return
    try {
      await navigator.clipboard.writeText(draft.text)
      toast('📋 Copied', 'Paste it into the application form.')
      setSent(true)
    } catch {
      toast('Copy failed', 'Select the text and copy it manually.')
    }
  }

  const download = async () => {
    if (!active) return
    await save()
    const link = document.createElement('a')
    link.href = api.letterDocxUrl(active.id)
    link.download = ''
    document.body.appendChild(link)
    link.click()
    link.remove()
    setSent(true)
  }

  const recheck = async () => {
    if (!active) return
    setError(null)
    try {
      await save()
      await api.checkLetter(active.id)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const remove = async () => {
    if (!active || !window.confirm(`Delete version ${active.version} of this letter?`)) return
    await api.deleteLetter(active.id)
    setDraft(null)
    await load()
    onChanged()
  }

  if (letters === null) return error ? <div className="error-box">{error}</div> : <span className="spinner" />

  const showCompose = composing || letters.length === 0
  const notYetApplied = job.user_status == null || job.user_status === 'saved'

  return (
    <div className="col letter-panel">
      {letters.length === 0 && (
        <div className="info-box small">
          <strong>🪶 The scribe only writes what's true.</strong> The letter is built from your resume and nothing else. Every claim is
          fact-checked against it before you see the draft, and anything the job wants that your resume doesn't show is listed separately
          instead of being faked.
        </div>
      )}

      {showCompose && (
        <ComposeForm
          options={options}
          setOptions={setOptions}
          aiReady={aiReady}
          onSubmit={create}
          onCancel={letters.length > 0 ? () => setComposing(false) : undefined}
        />
      )}

      {!showCompose && active && (
        <>
          <div className="row letter-toolbar">
            <select value={active.id} onChange={(e) => switchTo(Number(e.target.value))} aria-label="Letter version">
              {letters.map((l) => (
                <option key={l.id} value={l.id}>
                  v{l.version} · {TONE_NAME[l.tone]} · {timeAgo(l.created_at)}
                  {l.edited ? ' · edited' : ''}
                </option>
              ))}
            </select>
            <span className="spacer" />
            <button className="btn sm" onClick={startCompose} disabled={!aiReady || active.status === 'generating' || active.status === 'checking'}>
              New version
            </button>
            <button className="btn sm ghost danger" onClick={remove} title="Delete this version">
              🗑
            </button>
          </div>

          {(active.status === 'generating' || active.status === 'checking') && (
            <div className="panel letter-progress">
              <span className="quill" aria-hidden>
                🪶
              </span>
              <div>
                <strong>{active.progress ?? 'Working…'}</strong>
                <div className="small muted">
                  With a local model this takes a minute or three. You can close this panel; you'll get a notification when it's ready.
                </div>
              </div>
            </div>
          )}

          {active.status === 'error' && (
            <div className="col">
              <div className="error-box">The scribe stumbled: {active.error}</div>
              <div className="row">
                <button className="btn primary" onClick={startCompose} disabled={!aiReady}>
                  Try again
                </button>
              </div>
            </div>
          )}

          {active.status === 'ready' && draft && (
            <>
              <textarea
                className="parchment"
                value={draft.text}
                onChange={(e) => setDraft({ ...draft, text: e.target.value })}
                onBlur={() => save()}
                rows={22}
                spellCheck
                aria-label="Cover letter text"
              />
              <div className="row small faint">
                <span>{countWords(draft.text)} words</span>
                <span className="spacer" />
                <span>{saving ? 'Saving…' : dirty ? 'Unsaved changes' : 'Saved ✓'}</span>
              </div>
              <div className="row">
                <button className="btn primary" onClick={download}>
                  ⬇️ Download .docx
                </button>
                <button className="btn" onClick={copy}>
                  📋 Copy text
                </button>
                <button className="btn ghost" onClick={recheck} disabled={!aiReady}>
                  🔎 Re-check facts
                </button>
              </div>

              {sent && notYetApplied && (
                <div className="nudge row">
                  <span>Sent it off? Log it in your Quest Log.</span>
                  <span className="spacer" />
                  <button
                    className="btn sm primary"
                    onClick={() => {
                      onMarkApplied()
                      setSent(false)
                    }}
                  >
                    ⚔️ Mark as applied (+50 XP)
                  </button>
                </div>
              )}

              {active.error && <div className="info-box small">{active.error}</div>}
              <FactCheckPanel letter={active} dirty={dirty} onRecheck={recheck} aiReady={aiReady} />
              {active.gaps.length > 0 && (
                <div className="panel tight">
                  <h4 className="letter-h">🧭 Left out on purpose</h4>
                  <p className="small muted">
                    The posting asks for these and the AI didn't find them in your resume, so the letter doesn't claim them. The AI can miss
                    things: if you do have one, add it to your notes and write a new version. Otherwise, be ready to talk about it honestly.
                  </p>
                  <ul className="bullets small">
                    {active.gaps.map((g, i) => (
                      <li key={i}>• {g}</li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="faint small">
                Written by {active.provider === 'claude' ? 'Claude' : 'Ollama'} · {active.model}
              </div>
            </>
          )}
        </>
      )}

      {error && <div className="error-box">{error}</div>}
      <LetterHeader />
    </div>
  )
}

function ComposeForm({
  options,
  setOptions,
  aiReady,
  onSubmit,
  onCancel,
}: {
  options: LetterOptions
  setOptions: (o: LetterOptions) => void
  aiReady: boolean
  onSubmit: () => void
  onCancel?: () => void
}) {
  const [busy, setBusy] = useState(false)
  return (
    <div className="panel col">
      <div className="letter-label">Tone</div>
      <div className="row" style={{ gap: 8 }}>
        {TONES.map((t) => (
          <span
            key={t.value}
            className={`chip toggle ${options.tone === t.value ? 'on' : ''}`}
            title={t.hint}
            role="radio"
            aria-checked={options.tone === t.value}
            tabIndex={0}
            onClick={() => setOptions({ ...options, tone: t.value })}
            onKeyDown={(e) => (e.key === ' ' || e.key === 'Enter') && (e.preventDefault(), setOptions({ ...options, tone: t.value }))}
          >
            {t.label}
          </span>
        ))}
      </div>
      <div className="letter-label">Length</div>
      <div className="row" style={{ gap: 8 }}>
        {LENGTHS.map((l) => (
          <span
            key={l.value}
            className={`chip toggle ${options.length === l.value ? 'on' : ''}`}
            role="radio"
            aria-checked={options.length === l.value}
            tabIndex={0}
            onClick={() => setOptions({ ...options, length: l.value })}
            onKeyDown={(e) => (e.key === ' ' || e.key === 'Enter') && (e.preventDefault(), setOptions({ ...options, length: l.value }))}
          >
            {l.label}
          </span>
        ))}
      </div>
      <label className="field">
        Anything to emphasize or mention?
        <span className="hint">Optional. Facts you add here count as true, e.g. "I finish my B.S. in May" or "focus on my Intune migration".</span>
        <textarea
          rows={3}
          maxLength={1000}
          value={options.instructions}
          onChange={(e) => setOptions({ ...options, instructions: e.target.value })}
        />
      </label>
      {!aiReady && <div className="error-box small">Cover letters need an AI. Set one up in Settings → AI oracle.</div>}
      <div className="row">
        <button
          className="btn primary"
          disabled={!aiReady || busy}
          onClick={async () => {
            setBusy(true)
            try {
              await onSubmit()
            } finally {
              setBusy(false)
            }
          }}
        >
          {busy ? <span className="spinner" /> : '🪶'} Write my cover letter
        </button>
        {onCancel && (
          <button className="btn ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </div>
  )
}

function FactCheckPanel({
  letter,
  dirty,
  onRecheck,
  aiReady,
}: {
  letter: CoverLetter
  dirty: boolean
  onRecheck: () => void
  aiReady: boolean
}) {
  const fc = letter.fact_check
  if (!fc) return null
  const stale = dirty || fc.stale
  const n = fc.issues.length
  return (
    <div className={`panel tight ${n === 0 && !stale ? 'fact-ok' : 'fact-warn'}`}>
      <h4 className="letter-h">🔎 Fact check</h4>
      {stale && (
        <div className="row small">
          <span>You've edited the letter since it was checked.</span>
          <button className="btn sm" onClick={onRecheck} disabled={!aiReady}>
            Re-check now
          </button>
        </div>
      )}
      {n === 0 ? (
        <p className="small" style={{ margin: stale ? '8px 0 0' : 0 }}>
          ✅ {stale ? 'The last check found' : 'Every claim traces back to your resume.'}
          {stale ? ' no problems.' : ''}
          {fc.fixed ? ` JobQuest caught and fixed ${fc.fixed} statement${fc.fixed === 1 ? '' : 's'} in the first draft that your resume didn't back up.` : ''}
          {!fc.ai_checked ? ' (Only the figures check ran; the AI check was unavailable.)' : ''}
        </p>
      ) : (
        <>
          <p className="small" style={{ marginTop: 6 }}>
            ⚠️ {n} statement{n === 1 ? '' : 's'} your resume doesn't back up. Edit or cut {n === 1 ? 'it' : 'these'} before sending:
          </p>
          <ul className="issues">
            {fc.issues.map((issue, i) => (
              <li key={i}>
                <div className="issue-quote">“{issue.statement}”</div>
                {issue.reason && <div className="small muted">{issue.reason}</div>}
                {issue.suggestion && <div className="small">Try: {issue.suggestion}</div>}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

function LetterHeader() {
  const [open, setOpen] = useState(false)
  const [contact, setContact] = useState<Contact | null>(null)
  const [links, setLinks] = useState('')
  const toast = useToast()

  useEffect(() => {
    if (!open || contact) return
    api.profile().then((p) => {
      setContact(p.contact)
      setLinks(p.contact.links.join(', '))
    })
  }, [open, contact])

  const set = (key: keyof Contact, value: string) => setContact((c) => (c ? { ...c, [key]: value } : c))

  return (
    <div className="panel tight">
      <button className="btn sm ghost" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? '▾' : '▸'} Your letter header (name and contact line)
      </button>
      {open && contact && (
        <div className="col" style={{ marginTop: 10 }}>
          <div className="grid-2">
            <label className="field">
              Name
              <input type="text" value={contact.name} onChange={(e) => set('name', e.target.value)} />
            </label>
            <label className="field">
              Email
              <input type="text" value={contact.email} onChange={(e) => set('email', e.target.value)} />
            </label>
            <label className="field">
              Phone
              <input type="text" value={contact.phone} onChange={(e) => set('phone', e.target.value)} />
            </label>
            <label className="field">
              City, state
              <input type="text" value={contact.location} onChange={(e) => set('location', e.target.value)} />
            </label>
          </div>
          <label className="field">
            Links
            <span className="hint">Comma-separated, e.g. LinkedIn or a portfolio.</span>
            <input type="text" value={links} onChange={(e) => setLinks(e.target.value)} />
          </label>
          <div className="row">
            <button
              className="btn sm primary"
              onClick={async () => {
                const saved = await api.saveContact({ ...contact, links: links.split(',').map((l) => l.trim()).filter(Boolean) })
                setContact(saved)
                toast('🪪 Header saved', 'New downloads and letters will use it.')
              }}
            >
              Save header
            </button>
            <span className="faint small">The name is also used to sign new letters.</span>
          </div>
        </div>
      )}
    </div>
  )
}
