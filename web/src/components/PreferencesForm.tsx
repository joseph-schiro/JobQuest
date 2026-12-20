import { useEffect, useState } from 'react'
import { api, type Analysis, type PayRange, type Preferences } from '../api'
import { TagInput, ToggleChips } from './TagInput'

const WORK_MODES = [
  { value: 'remote', label: '🏠 Remote' },
  { value: 'hybrid', label: '🔀 Hybrid' },
  { value: 'onsite', label: '🏢 On-site' },
]
const EMPLOYMENT = [
  { value: 'full_time', label: 'Full-time' },
  { value: 'contract', label: 'Contract (W2)' },
  { value: 'contract_1099', label: 'Contract (1099/C2C)' },
  { value: 'part_time', label: 'Part-time' },
]
const SENIORITY = [
  { value: 'entry', label: 'Entry' },
  { value: 'junior', label: 'Junior' },
  { value: 'mid', label: 'Mid' },
  { value: 'senior', label: 'Senior' },
  { value: 'lead', label: 'Lead / Principal' },
]

export function PreferencesForm({
  initial,
  analysis,
  submitLabel,
  onSubmit,
}: {
  initial: Preferences
  analysis: Analysis | null
  submitLabel: string
  onSubmit: (p: Preferences) => Promise<void>
}) {
  const [p, setP] = useState<Preferences>(initial)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const set = <K extends keyof Preferences>(key: K, value: Preferences[K]) => setP((prev) => ({ ...prev, [key]: value }))

  const roleSuggestions = analysis?.research.roles.map((r) => r.title) ?? []
  const keywordSuggestions = analysis?.research.keywords ?? []
  const onsite = p.work_modes.includes('onsite') || p.work_modes.includes('hybrid')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!p.target_roles.length) return setError('Pick at least one target role so JobQuest knows what to hunt.')
    if (!p.work_modes.length) return setError('Pick at least one work mode.')
    setSaving(true)
    setError(null)
    try {
      await onSubmit(p)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="col" style={{ gap: 18 }} onSubmit={submit}>
      <div className="panel col">
        <h3>🎯 What are we hunting?</h3>
        <label className="field">
          Target roles
          <span className="hint">JobQuest searches for these titles. Suggestions come from your character analysis.</span>
        </label>
        <TagInput value={p.target_roles} onChange={(v) => set('target_roles', v)} suggestions={roleSuggestions} placeholder="e.g. Systems Administrator" />
        <label className="field">
          Seniority
          <span className="hint">Leave empty for any level.</span>
        </label>
        <ToggleChips options={SENIORITY} value={p.seniority} onChange={(v) => set('seniority', v)} />
        <label className="field">
          Employment type
        </label>
        <ToggleChips options={EMPLOYMENT} value={p.employment_types} onChange={(v) => set('employment_types', v)} />
      </div>

      <div className="panel col">
        <h3>🗺️ Where?</h3>
        <ToggleChips options={WORK_MODES} value={p.work_modes} onChange={(v) => set('work_modes', v)} />
        <div className="grid-2">
          <label className="field">
            Country
            <span className="hint">Remote jobs restricted to other countries get filtered out.</span>
            <input type="text" value={p.country} onChange={(e) => set('country', e.target.value)} />
          </label>
          <label className="field">
            Minimum salary (USD / year)
            <span className="hint">Jobs listing a max below this are skipped. Jobs without pay info still show.</span>
            <input
              type="number"
              min={0}
              step={5000}
              value={p.min_salary ?? ''}
              placeholder="e.g. 85000"
              onChange={(e) => set('min_salary', e.target.value ? Number(e.target.value) : null)}
            />
            <PayHint />
          </label>
        </div>
        {onsite && (
          <>
            <label className="field">
              Preferred locations
              <span className="hint">Cities or states, e.g. "Knoxville, TN" or "TX".</span>
            </label>
            <TagInput value={p.locations} onChange={(v) => set('locations', v)} placeholder="City, ST or state" />
            <label className="check">
              <input type="checkbox" checked={p.willing_to_relocate} onChange={(e) => set('willing_to_relocate', e.target.checked)} />
              Willing to relocate for the right role
            </label>
          </>
        )}
      </div>

      <div className="panel col">
        <h3>🔍 Fine-tuning</h3>
        <label className="field">
          Keywords that make a job more interesting
        </label>
        <TagInput value={p.keywords} onChange={(v) => set('keywords', v)} suggestions={keywordSuggestions.slice(0, 12)} />
        <label className="field">
          Excluded keywords
          <span className="hint">A job with one of these in its title is skipped (e.g. "Sales", "Night shift").</span>
        </label>
        <TagInput value={p.excluded_keywords} onChange={(v) => set('excluded_keywords', v)} suggestions={analysis?.research.avoid_keywords ?? []} />
        <label className="field">
          Anything else that matters to you?
          <span className="hint">Plain words. The AI reads this when judging fit, e.g. "small teams, no on-call, mission-driven".</span>
          <textarea rows={3} value={p.notes} onChange={(e) => set('notes', e.target.value)} />
        </label>
      </div>

      <div className="panel col">
        <h3>🌱 Pace</h3>
        <label className="field">
          How many applications per week feels doable right now?
          <span className="hint">Be gentle with yourself. This sets your weekly quest. Small and steady beats burnout.</span>
        </label>
        <div className="row">
          <input type="range" min={1} max={20} value={p.weekly_goal} onChange={(e) => set('weekly_goal', Number(e.target.value))} style={{ flex: 1 }} />
          <strong className="gold" style={{ minWidth: 90 }}>{p.weekly_goal} / week</strong>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      <div className="row">
        <button className="btn primary" type="submit" disabled={saving}>
          {saving ? <span className="spinner" /> : null} {submitLabel}
        </button>
      </div>
    </form>
  )
}

/** Typical pay among the jobs JobQuest found that fit you, so the minimum isn't a guess. */
function PayHint() {
  const [range, setRange] = useState<PayRange | null>(null)
  useEffect(() => {
    api.payRange().then((r) => setRange(r.range)).catch(() => undefined)
  }, [])
  if (!range) return null
  const k = (n: number) => `$${Math.round(n / 1000)}k`
  return (
    <span className="hint pay-hint">
      Jobs like yours typically pay {k(range.low)} to {k(range.high)} a year (the middle half of {range.count} listings JobQuest has seen with pay).
    </span>
  )
}
