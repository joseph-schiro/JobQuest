import { useEffect, useState } from 'react'
import { api, type Offer, type OfferView } from '../api'
import { Icon } from './Icon'
import { useToast } from './Toasts'
import { WizardWorking } from './Wizard'
import './Offer.css'

const k = (n: number) => `$${Math.round(n / 1000)}k`
const money = (n: number | null | undefined) => (n ? `$${Math.round(n).toLocaleString()}` : '–')

/** At the Offer stage: write down the offer, see it against typical pay, and (if you want) ask for more. */
export function OfferPanel({ jobId, onChanged }: { jobId: number; onChanged: () => void }) {
  const toast = useToast()
  const [view, setView] = useState<OfferView | null>(null)
  const [form, setForm] = useState<Offer>({})
  const [editing, setEditing] = useState(false)
  const [counter, setCounter] = useState<{ subject: string; body: string } | null>(null)
  const [drafting, setDrafting] = useState(false)
  const [comparing, setComparing] = useState(false)

  useEffect(() => {
    api.offer(jobId).then((v) => {
      setView(v)
      setForm(v.offer)
      setEditing(!v.offer.base)
    })
  }, [jobId])
  if (!view) return null
  const set = <K extends keyof Offer>(key: K, value: Offer[K]) => setForm((f) => ({ ...f, [key]: value }))
  const num = (v: string) => (v === '' ? undefined : Number(v))

  const save = async () => {
    const v = await api.saveOffer(jobId, form)
    setView(v)
    setEditing(false)
    toast('Offer saved', form.deadline ? 'The deadline is on your calendar, with a reminder that morning.' : 'You can compare it with any others.')
    onChanged()
  }
  const draft = async () => {
    setDrafting(true)
    try {
      await api.saveOffer(jobId, form)
      setCounter(await api.counterOffer(jobId))
    } catch (e) {
      toast('Couldn’t draft it', (e as Error).message)
    } finally {
      setDrafting(false)
    }
  }

  return (
    <section className="offer">
      <div className="tl-head">
        <h3>Your offer</h3>
        <span className="spacer" />
        <button className="btn sm ghost" onClick={() => setComparing(true)}>
          Compare offers
        </button>
        {!editing && (
          <button className="btn sm ghost" onClick={() => setEditing(true)}>
            Edit
          </button>
        )}
      </div>
      {!editing && view.offer.base ? (
        <div className="offer-sum">
          <strong>
            {money(view.offer.base)} {view.offer.period === 'hour' ? 'an hour' : view.offer.period === 'month' ? 'a month' : 'a year'}
          </strong>
          {view.offer.period !== 'year' && view.yearly && <span className="faint small"> (about {money(view.yearly)} a year)</span>}
          {view.where && view.range && (
            <p className={`small offer-where ${view.where}`}>
              {view.where === 'above' ? 'Above' : view.where === 'below' ? 'Below' : 'About'} typical for jobs like yours (most pay {k(view.range.low)} to {k(view.range.high)}).
            </p>
          )}
          <p className="faint small">
            {[view.offer.bonus && `${money(view.offer.bonus)} bonus`, view.offer.pto_days && `${view.offer.pto_days} days off`, view.offer.work_mode, view.offer.start_date && `starts ${view.offer.start_date}`, view.offer.deadline && `decide by ${view.offer.deadline}`]
              .filter(Boolean)
              .join(' · ')}
          </p>
        </div>
      ) : (
        <div className="tl-form">
          <div className="tl-row">
            <label className="field">
              Base pay
              <input type="number" min={0} value={form.base ?? ''} onChange={(e) => set('base', num(e.target.value))} />
            </label>
            <label className="field">
              Per
              <select value={form.period ?? 'year'} onChange={(e) => set('period', e.target.value as Offer['period'])}>
                <option value="year">year</option>
                <option value="hour">hour</option>
                <option value="month">month</option>
              </select>
            </label>
            <label className="field">
              Bonus <span className="hint">(yearly, optional)</span>
              <input type="number" min={0} value={form.bonus ?? ''} onChange={(e) => set('bonus', num(e.target.value))} />
            </label>
          </div>
          <div className="tl-row">
            <label className="field">
              Days off
              <input type="number" min={0} value={form.pto_days ?? ''} onChange={(e) => set('pto_days', num(e.target.value))} />
            </label>
            <label className="field">
              Where
              <input type="text" value={form.work_mode ?? ''} placeholder="Remote, hybrid, on-site" onChange={(e) => set('work_mode', e.target.value)} />
            </label>
            <label className="field">
              Start date
              <input type="date" value={form.start_date ?? ''} onChange={(e) => set('start_date', e.target.value)} />
            </label>
            <label className="field">
              Decide by
              <input type="date" value={form.deadline ?? ''} onChange={(e) => set('deadline', e.target.value)} />
            </label>
          </div>
          <label className="field">
            Benefits and anything else <span className="hint">(health insurance, retirement match, equity…)</span>
            <textarea rows={2} value={form.benefits ?? ''} onChange={(e) => set('benefits', e.target.value)} />
          </label>
          <div className="row">
            <button className="btn primary sm" disabled={!form.base} onClick={save}>
              <Icon name="check" size={14} /> Save
            </button>
            {view.offer.base && (
              <button className="btn sm ghost" onClick={() => (setForm(view.offer), setEditing(false))}>
                Cancel
              </button>
            )}
          </div>
        </div>
      )}

      {view.offer.base && !editing && (
        <details className="more offer-ask">
          <summary>
            Want to ask for more? <Icon name="chevron" size={15} />
          </summary>
          <p className="faint small" style={{ margin: '6px 0' }}>
            Asking politely is normal, and it rarely costs an offer. Write down what you’d like and why; JobQuest drafts a short, friendly email.
          </p>
          <div className="tl-row">
            <label className="field">
              I’d like
              <input type="number" min={0} value={form.ask ?? ''} placeholder={view.range ? String(view.range.median) : ''} onChange={(e) => set('ask', num(e.target.value))} />
            </label>
            <label className="field" style={{ flex: '2 1 240px' }}>
              Because <span className="hint">(your experience, a skill they need, the cost of the commute…)</span>
              <input type="text" value={form.reasons ?? ''} onChange={(e) => set('reasons', e.target.value)} />
            </label>
          </div>
          <button className="btn sm" onClick={draft} disabled={drafting}>
            {drafting ? <span className="spinner" /> : <Icon name="mail" size={14} />} Draft the email
          </button>
        </details>
      )}

      {(drafting || counter) && (
        <div className="modal-overlay" onClick={() => setCounter(null)}>
          <div className="modal tl-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Counter-offer email">
            <h3>Asking for more</h3>
            {drafting || !counter ? (
              <WizardWorking task="raven" />
            ) : (
              <>
                <label className="field">
                  Subject
                  <input type="text" value={counter.subject} onChange={(e) => setCounter({ ...counter, subject: e.target.value })} />
                </label>
                <label className="field">
                  Email
                  <textarea rows={10} value={counter.body} onChange={(e) => setCounter({ ...counter, body: e.target.value })} />
                </label>
                <div className="row">
                  <button className="btn sm" onClick={() => navigator.clipboard.writeText(`${counter.subject}\n\n${counter.body}`).then(() => toast('Copied', 'Paste it into your email.'))}>
                    Copy
                  </button>
                  <span className="spacer" />
                  <button className="btn sm primary" onClick={() => setCounter(null)}>
                    Done
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
      {comparing && <CompareOffers onClose={() => setComparing(false)} />}
    </section>
  )
}

/** Every offer side by side. */
export function CompareOffers({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.compareOffers>> | null>(null)
  useEffect(() => {
    api.compareOffers().then(setRows)
  }, [])
  const lines: { label: string; get: (o: Offer, yearly: number | null) => string }[] = [
    { label: 'Pay (a year)', get: (_o, y) => money(y) },
    { label: 'Bonus', get: (o) => money(o.bonus) },
    { label: 'Days off', get: (o) => (o.pto_days ? String(o.pto_days) : '–') },
    { label: 'Where', get: (o) => o.work_mode || '–' },
    { label: 'Starts', get: (o) => o.start_date || '–' },
    { label: 'Decide by', get: (o) => o.deadline || '–' },
    { label: 'Benefits', get: (o) => o.benefits || '–' },
  ]
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal tl-modal offer-compare" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Compare offers">
        <div className="row">
          <h3>Your offers side by side</h3>
          <span className="spacer" />
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" size={16} />
          </button>
        </div>
        {!rows ? (
          <div className="spinner" />
        ) : rows.length < 2 ? (
          <p className="muted">Only one offer so far. When another one comes in, they’ll line up here.</p>
        ) : (
          <div className="offer-table-wrap">
            <table className="offer-table">
              <thead>
                <tr>
                  <th />
                  {rows.map((r) => (
                    <th key={r.job_id}>
                      {r.title}
                      <span className="faint small">{r.company}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {lines.map((l) => (
                  <tr key={l.label}>
                    <th>{l.label}</th>
                    {rows.map((r) => (
                      <td key={r.job_id}>{l.get(r.offer, r.yearly)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
