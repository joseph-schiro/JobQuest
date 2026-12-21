import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, type ForgeBlock, type ForgeEdit, type ForgeLine, type JobDetail, type TailoredResume } from '../api'
import { burst, RARITY_COLORS } from '../game/fx'
import { sfx } from '../game/sfx'
import { useToast } from './Toasts'
import { WizardWorking } from './Wizard'
import './Forge.css'
import { Icon } from './Icon'
import { FrogSprite } from '../builder/Frog'

const TYPED_BULLET = /^\s*[•·▪◦●○■□➢➤►✓✔–—*-]\s*/

/** The Forge: a resume tailored to this job, hammered out of the user's real resume only. */
export function Forge({ job, aiReady }: { job: JobDetail; aiReady: boolean }) {
  const [res, setRes] = useState<TailoredResume | null | undefined>(undefined)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const toast = useToast()

  useEffect(() => {
    api.tailored(job.id).then((r) => setRes(r.resume)).catch(() => setRes(null))
  }, [job.id])

  const forge = async (el?: HTMLElement | null) => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.makeTailored(job.id)
      setRes(r.resume)
      sfx.apply()
      const rect = el?.getBoundingClientRect()
      if (rect) burst(rect.left + rect.width / 2, rect.top, ['#fb923c', '#fbbf24', '#f87171', ...RARITY_COLORS.gold], 40)
    } catch (e) {
      setError((e as Error).message)
      sfx.error()
    } finally {
      setBusy(false)
    }
  }

  const copyText = () =>
    api
      .tailoredText(job.id)
      .then((t) => navigator.clipboard.writeText(t.text))
      .then(() => toast('Copied', 'Paste it wherever you need it.'))
      .catch((e: Error) => setError(e.message))

  if (res === undefined) return <div className="spinner" />
  if (!res)
    return (
      <section className="panel forge-intro">
        <div className="forge-anvil">
          <FrogSprite mood={busy ? 'writing' : 'idle'} size={72} />
        </div>
        <h3>The Forge</h3>
        <p className="muted">
          Hammer your resume into shape for <strong>{job.title}</strong>: your most relevant experience first, in the job's own words where it honestly fits.
        </p>
        <p className="muted small">
          If your resume is a <strong>Word file</strong>, the Forge rewords lines inside your own document, so your name, layout and fonts stay exactly as you
          made them. Built only from your real resume: figures are checked against it, and skills you don't list are left out.
        </p>
        {error && <div className="error-box small">{error}</div>}
        {aiReady ? (
          <button className="btn primary" disabled={busy} onClick={(e) => forge(e.currentTarget)}>
            {busy && <span className="spinner" />} {busy ? 'The hammer is ringing…' : 'Forge my resume'}
          </button>
        ) : (
          <div className="info-box small">Set up an AI in Settings to use the Forge.</div>
        )}
        {aiReady && busy && <WizardWorking task="forge" />}
      </section>
    )

  const d = res.data
  const inPlace = d.mode === 'inplace' || d.mode === 'lines' // reworded line by line (their Word file, or their text resume's lines)
  const actions = (
    <div className="row">
      {!res.stale && (
        <a className="btn sm primary" href={api.tailoredDocxUrl(job.id)}>
          <Icon name="download" size={16} /> Word (.docx)
        </a>
      )}
      {!res.stale && (
        <button className="btn sm" onClick={() => void copyText()}>
          <Icon name="copy" size={16} /> Copy text
        </button>
      )}
      <button className={`btn sm ${res.stale ? 'primary' : 'ghost'}`} disabled={busy} onClick={(e) => forge(e.currentTarget)}>
        {busy && <span className="spinner" />} Re-forge
      </button>
    </div>
  )

  return (
    <div className="col" style={{ gap: 12 }}>
      {inPlace ? <InPlaceStatus res={res} actions={actions} /> : <RebuiltStatus res={res} actions={actions} />}
      {error && <div className="error-box small">{error}</div>}
      {busy && <WizardWorking task="forge" />}
      {inPlace ? <InPlaceDoc res={res} jobId={job.id} onChange={setRes} onError={setError} /> : <RebuiltDoc blocks={res.preview ?? []} />}

      {(d.matched.length > 0 || d.missing.length > 0) && (
        <div className="grid-2">
          {d.matched.length > 0 && (
            <section className="panel">
              <h3>Now clearly shown</h3>
              <ul className="brief-list small">
                {d.matched.map((m, i) => (
                  <li key={i}>{m}</li>
                ))}
              </ul>
            </section>
          )}
          {d.missing.length > 0 && (
            <section className="panel">
              <h3>Can't honestly claim</h3>
              <ul className="brief-list small">
                {d.missing.map((m, i) => (
                  <li key={i}>{m}</li>
                ))}
              </ul>
              <div className="faint small" style={{ marginTop: 6 }}>Mention them only if you have experience your resume leaves out.</div>
            </section>
          )}
        </div>
      )}
    </div>
  )
}

function InPlaceStatus({ res, actions }: { res: TailoredResume; actions: ReactNode }) {
  if (res.stale)
    return (
      <section className="panel forge-status warn">
        <div style={{ flex: 1, minWidth: 0 }}>
          <strong>
            <Icon name="alert" size={16} className="lead warn" />
            This one needs re-forging
          </strong>
          <div className="small muted">{res.stale}</div>
        </div>
        {actions}
      </section>
    )
  const edits = res.data.edits ?? []
  const on = edits.filter((e) => e.on).length
  const word = res.data.mode === 'inplace'
  const count = edits.length === 0 ? 'already a good fit: nothing needed changing' : `${on} of ${edits.length} reworded line${edits.length === 1 ? '' : 's'} in use`
  return (
    <>
      {res.data.notice && <div className="info-box small">{res.data.notice}</div>}
      <section className="panel forge-status ok">
        <div style={{ flex: 1, minWidth: 0 }}>
          <strong>
            {word ? 'Your own resume' : 'Your resume, line for line'}, {count}
          </strong>
          <div className="small muted">
            {word ? (
              <>
                Your name, contact details, headings, dates, fonts and layout are exactly as you made them
                {res.data.source ? (
                  <>
                    {' '}
                    (from <em>{res.data.source}</em>)
                  </>
                ) : null}
                .
              </>
            ) : (
              <>Every heading, job, date and section is yours, in your order; only the highlighted lines changed.</>
            )}{' '}
            Switch off any change you don't like; the download follows your choices.
          </div>
        </div>
        {actions}
      </section>
      {!word && (
        <div className="forge-tip small">
          Your resume came in as {/\.pdf$/i.test(res.data.source ?? '') ? 'a PDF' : 'text'}, so the Word download lays your lines out cleanly. To keep
          your <strong>exact</strong> fonts and design, upload your resume as a <strong>Word file (.docx)</strong> on the Profile page and re-forge.
        </div>
      )}
    </>
  )
}

function RebuiltStatus({ res, actions }: { res: TailoredResume; actions: ReactNode }) {
  const c = res.checks
  const issues = [...c.figures, ...(c.facts ?? [])]
  return (
    <>
      {res.data.notice && <div className="info-box small">{res.data.notice}</div>}
      <section className={`panel forge-status ${c.ok ? 'ok' : 'warn'}`}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <strong>
            <Icon name={c.ok ? 'check' : 'alert'} size={16} className={`lead ${c.ok ? 'good' : 'warn'}`} />
            {c.ok ? 'Every figure and fact checks out against your resume.' : `${issues.length} thing${issues.length === 1 ? '' : 's'} to double-check`}
          </strong>
          {issues.map((f, i) => (
            <div key={i} className="small muted">
              • {f.reason} <span className="faint">“{f.statement.slice(0, 120)}”</span>
            </div>
          ))}
          {c.dropped_skills.length > 0 && <div className="small muted">Left out (not on your resume): {c.dropped_skills.join(', ')}</div>}
        </div>
        {actions}
      </section>
      {!res.data.notice && (
        <div className="forge-tip small">
          This copy follows your resume's sections and headings in a clean layout. Want your <strong>exact</strong> look? Upload your resume as a{' '}
          <strong>Word file (.docx)</strong> on the Profile page and re-forge: the Forge will reword lines inside your own document and leave everything else
          alone.
        </div>
      )}
    </>
  )
}

function InPlaceDoc({
  res,
  jobId,
  onChange,
  onError,
}: {
  res: TailoredResume
  jobId: number
  onChange: (r: TailoredResume) => void
  onError: (message: string) => void
}) {
  const [pending, setPending] = useState<number | null>(null)
  const [showWas, setShowWas] = useState(true)
  const edits = useMemo(() => new Map((res.data.edits ?? []).map((e) => [e.n, e])), [res])
  const held = res.checks.rejected ?? []

  const toggle = async (e: ForgeEdit) => {
    setPending(e.n)
    try {
      const r = await api.setTailoredEdit(jobId, e.n, !e.on)
      onChange(r.resume)
    } catch (err) {
      onError((err as Error).message)
    } finally {
      setPending(null)
    }
  }

  return (
    <>
      {edits.size > 0 && (
        <div className="doc-toolbar small">
          <span className="muted">
            Your document, with the reworded lines <mark className="added">highlighted</mark>
          </span>
          <label className="doc-check">
            <input type="checkbox" checked={showWas} onChange={(e) => setShowWas(e.target.checked)} /> Show the original wording
          </label>
        </div>
      )}
      <article className="paper doc">
        {(res.data.lines ?? []).map((line) => {
          const e = edits.get(line.n)
          if (!e) return <DocLine key={line.n} line={line} />
          const reordered = line.kind === 'list' // a skills list only ever changes order, so a word diff would just be noise
          return (
            <div key={line.n} className={`doc-edit ${e.on ? 'on' : 'off'}`}>
              <DocLine line={line} text={e.on ? e.after : e.before} diffFrom={e.on && !reordered ? e.before : undefined} />
              {e.on && showWas && (
                <div className="doc-was">
                  <span className="doc-was-tag">{reordered ? 'same skills, most relevant first. was' : 'was'}</span>{' '}
                  {reordered ? e.before : <Diff from={e.after.replace(TYPED_BULLET, '')} to={e.before.replace(TYPED_BULLET, '')} mark="removed" />}
                </div>
              )}
              <label className="doc-switch">
                <input type="checkbox" checked={e.on} disabled={pending === e.n} onChange={() => void toggle(e)} />
                {e.on ? 'Using this change' : 'Keeping your original'}
              </label>
            </div>
          )
        })}
      </article>
      {held.length > 0 && (
        <details className="panel forge-held">
          <summary>
            <Icon name="shield" size={16} className="lead" />
            {held.length} suggestion{held.length === 1 ? '' : 's'} held back to keep your resume honest and in shape
          </summary>
          <ul>
            {held.map((r, i) => (
              <li key={i}>
                <div className="small">{r.after}</div>
                <div className="faint small">Held back: {r.reason}</div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}

function DocLine({ line, text, diffFrom }: { line: ForgeLine; text?: string; diffFrom?: string }) {
  const shown = text ?? line.text
  const typed = TYPED_BULLET.exec(shown)
  const body = typed ? shown.slice(typed[0].length) : shown
  const content = diffFrom !== undefined ? <Diff from={diffFrom.replace(TYPED_BULLET, '')} to={body} mark="added" /> : body
  if (line.kind === 'name') return <div className="doc-name">{content}</div>
  if (line.kind === 'contact') return <div className="doc-contact">{content}</div>
  if (line.kind === 'heading') return <h4>{content}</h4>
  if (line.kind === 'meta') return <div className="doc-meta">{content}</div>
  if (line.kind === 'role') {
    const [title, ...rest] = shown.split('\t') // a tab usually pushes the dates to the right margin
    return (
      <div className="doc-role">
        <strong>{title.trim()}</strong>
        {rest.length > 0 && <span>{rest.join(' ').trim()}</span>}
      </div>
    )
  }
  if (line.kind === 'bullet' || typed)
    return (
      <div className="doc-bullet">
        <span className="doc-dot">{typed ? typed[0].trim() || '•' : '•'}</span>
        <span>{content}</span>
      </div>
    )
  return <p className="doc-text">{content}</p>
}

type Segment = { text: string; changed: boolean }

/** `to` split into words, marking the ones that aren't in `from` (a word-level longest-common-subsequence diff). */
function diffWords(from: string, to: string): Segment[] {
  const a = from.split(/\s+/).filter(Boolean)
  const b = to.split(/\s+/).filter(Boolean)
  const key = (w: string) => w.toLowerCase().replace(/[^\p{L}\p{N}+#]/gu, '')
  const dp = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0))
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--) dp[i][j] = key(a[i]) === key(b[j]) ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
  const out: Segment[] = []
  const push = (word: string, changed: boolean) => {
    const last = out[out.length - 1]
    if (last && last.changed === changed) last.text += ` ${word}`
    else out.push({ text: out.length ? ` ${word}` : word, changed })
  }
  let i = 0
  let j = 0
  while (j < b.length) {
    if (i < a.length && key(a[i]) === key(b[j])) {
      push(b[j], false)
      i++
      j++
    } else if (i < a.length && dp[i + 1][j] >= dp[i][j + 1]) i++
    else {
      push(b[j], true)
      j++
    }
  }
  return out
}

function Diff({ from, to, mark }: { from: string; to: string; mark: 'added' | 'removed' }) {
  return (
    <>
      {diffWords(from, to).map((s, k) => {
        if (!s.changed) return <Fragment key={k}>{s.text}</Fragment>
        const lead = s.text.startsWith(' ') ? ' ' : ''
        return (
          <Fragment key={k}>
            {lead}
            <mark className={mark}>{s.text.trimStart()}</mark>
          </Fragment>
        )
      })}
    </>
  )
}

function RebuiltDoc({ blocks }: { blocks: ForgeBlock[] }) {
  const out: ReactNode[] = []
  let bullets: string[] = []
  const flush = (key: string) => {
    if (!bullets.length) return
    out.push(
      <ul key={`ul-${key}`}>
        {bullets.map((b, i) => (
          <li key={i}>{b}</li>
        ))}
      </ul>,
    )
    bullets = []
  }
  blocks.forEach((b, i) => {
    if (b.kind === 'bullet') {
      bullets.push(b.text)
      return
    }
    flush(String(i))
    if (b.kind === 'name') out.push(<div key={i} className="doc-name">{b.text}</div>)
    else if (b.kind === 'contact') out.push(<div key={i} className="doc-contact">{b.text}</div>)
    else if (b.kind === 'headline') out.push(<div key={i} className="paper-headline">{b.text}</div>)
    else if (b.kind === 'heading') out.push(<h4 key={i}>{b.text}</h4>)
    else if (b.kind === 'role')
      out.push(
        <div key={i} className="paper-role-head">
          <strong>{b.text}</strong>
        </div>,
      )
    else if (b.kind === 'gap') out.push(<div key={i} className="doc-gap" />)
    else out.push(<p key={i}>{b.text}</p>)
  })
  flush('end')
  return <article className="paper">{out}</article>
}
