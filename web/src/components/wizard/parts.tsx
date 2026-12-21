import type { ModelAdvice, ModelOption, OllamaStatus, OllamaTask } from '../../api'
import { Icon, type IconName } from '../Icon'

export function fmtBytes(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`
  if (bytes >= 1e6) return `${Math.round(bytes / 1e6)} MB`
  return `${Math.max(0, Math.round(bytes / 1e3))} KB`
}

function fmtEta(seconds: number): string {
  if (seconds < 60) return 'less than a minute left'
  const minutes = Math.round(seconds / 60)
  return minutes < 60 ? `about ${minutes} min left` : `about ${Math.round(minutes / 6) / 10} h left`
}

/** Progress for a download or install, with size, speed and time left when known. */
export function TaskProgress({ task }: { task: OllamaTask }) {
  const pct = task.total_bytes ? Math.min(100, (task.done_bytes / task.total_bytes) * 100) : null
  const left = task.rate_bps > 0 && task.total_bytes ? (task.total_bytes - task.done_bytes) / task.rate_bps : null
  const downloading = task.stage === 'download' || task.stage === 'pull'
  return (
    <div className="task-progress">
      <div className="row small">
        <strong>{task.message}</strong>
        <span className="spacer" />
        {pct != null && downloading && <span className="gold">{pct.toFixed(0)}%</span>}
      </div>
      <div className={`bar gold ${pct == null || !downloading ? 'indeterminate' : ''}`}>
        <div style={{ width: `${downloading && pct != null ? pct : 35}%` }} />
      </div>
      {downloading && task.total_bytes > 0 && (
        <div className="faint small">
          {fmtBytes(task.done_bytes)} of {fmtBytes(task.total_bytes)}
          {task.rate_bps > 0 && ` · ${fmtBytes(task.rate_bps)}/s`}
          {left != null && ` · ${fmtEta(left)}`}
        </div>
      )}
    </div>
  )
}

const INSTALL_STAGES: [string, string][] = [
  ['download', 'Download'],
  ['verify', 'Check signature'],
  ['install', 'Install'],
  ['start', 'Start'],
]

export function InstallStages({ task }: { task: OllamaTask }) {
  const current = INSTALL_STAGES.findIndex(([key]) => key === task.stage)
  return (
    <ol className="install-stages">
      {INSTALL_STAGES.map(([key, label], i) => {
        const state = task.status === 'done' || i < current ? 'done' : i === current ? 'now' : ''
        return (
          <li key={key} className={state}>
            <span className="stage-dot">{state === 'done' ? '✓' : i + 1}</span>
            {label}
          </li>
        )
      })}
    </ol>
  )
}

/** The permission screen for installing or updating Ollama: says exactly what will happen. */
export function InstallConsent({
  status,
  update,
  onConfirm,
  onCancel,
}: {
  status: OllamaStatus
  update: boolean
  onConfirm: () => void
  onCancel?: () => void
}) {
  const size = status.installer_mb ? fmtBytes(status.installer_mb * 1e6) : 'about 2 GB'
  return (
    <div className="panel consent">
      <h3>{update ? `Update Ollama to ${status.latest_version}?` : 'Install Ollama?'}</h3>
      <p className="muted small" style={{ marginTop: 0 }}>
        {update
          ? `You have Ollama ${status.version}. Newer AI models can need the latest version.`
          : 'JobQuest uses Ollama, a free app, to run AI models on your own computer. Nothing you write leaves your PC.'}
      </p>
      <ul className="consent-facts">
        <li>
          <Icon name="download" size={16} /> Downloads Ollama {status.latest_version ?? ''} ({size}) from Ollama's official release
        </li>
        <li>
          <Icon name="shield" size={16} /> Checks it's digitally signed by Ollama Inc. before running it, and deletes it otherwise
        </li>
        <li>
          <Icon name="user" size={16} /> Installs for your Windows account only. No admin rights needed
        </li>
        {update && (
          <li>
            <Icon name="refresh" size={16} /> Ollama restarts during the update; your downloaded models stay
          </li>
        )}
        <li>
          <Icon name="trash" size={16} /> You can uninstall it anytime from Windows Settings → Apps
        </li>
      </ul>
      <div className="row">
        <button className="btn primary" onClick={onConfirm}>
          {update ? 'Yes, update Ollama' : 'Yes, install Ollama'}
        </button>
        {onCancel && (
          <button className="btn ghost" onClick={onCancel}>
            Not now
          </button>
        )}
        <a className="btn ghost" href={status.download_page} target="_blank" rel="noreferrer">
          I'll do it myself ↗
        </a>
      </div>
    </div>
  )
}

export function HardwareCard({ advice }: { advice: ModelAdvice }) {
  const hw = advice.hardware
  const icon: IconName = advice.summary.level === 'great' || advice.summary.level === 'good' ? 'check' : 'info'
  return (
    <div className={`panel hw-card hw-${advice.summary.level}`}>
      <div className="hw-title">Your computer</div>
      <div className="hw-grid">
        <Spec label="Graphics" value={hw.gpu ? `${hw.gpu.name} · ${hw.gpu.vram_gb} GB` : 'No supported graphics card'} />
        <Spec label="Processor" value={`${hw.cpu} · ${hw.cpu_threads} threads`} />
        <Spec label="Memory" value={`${hw.ram_gb} GB RAM`} />
        <Spec label="Free disk" value={hw.disk_free_gb != null ? `${hw.disk_free_gb} GB` : 'unknown'} />
      </div>
      <div className="hw-verdict">
        <Icon name={icon} size={16} className="lead" />
        {advice.summary.text}
      </div>
    </div>
  )
}

function Spec({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="faint small">{label}</div>
      <div className="hw-value">{value}</div>
    </div>
  )
}

const SPEED: Record<string, [string, string]> = {
  fast: ['Fast', 'good'],
  medium: ['Medium speed', 'warn'],
  slow: ['Slow', 'bad'],
}
const LOAD: Record<string, [string, string]> = {
  light: ['Light on your PC', 'good'],
  moderate: ['Moderate load', 'warn'],
  heavy: ['Heavy load', 'bad'],
}

export function ModelCard({
  option,
  selected,
  recommended,
  onSelect,
}: {
  option: ModelOption
  selected: boolean
  recommended?: boolean
  onSelect: () => void
}) {
  const disabled = option.fit === 'too_big'
  const [speedLabel, speedTone] = SPEED[option.speed ?? ''] ?? ['Too big', 'bad']
  const [loadLabel, loadTone] = LOAD[option.background_load]
  return (
    <button
      type="button"
      className={`model-card ${selected ? 'selected' : ''} ${recommended ? 'recommended' : ''}`}
      onClick={onSelect}
      disabled={disabled}
      aria-pressed={selected}
    >
      <div className="mc-head">
        <strong>{option.name}</strong>
        {option.installed ? <span className="pill good">✓ On your PC</span> : <span className="pill">⬇ {option.download_gb} GB</span>}
      </div>
      <div className="faint small mc-tag">{option.tag}</div>
      <Quality value={option.quality} />
      <div className="mc-pills">
        <span className={`pill ${speedTone}`}>{speedLabel}</span>
        <span className={`pill ${loadTone}`}>{loadLabel}</span>
      </div>
      <div className="small">{option.fit_label}</div>
      <div className="faint small">
        Uses {option.memory_measured ? '' : '≈'}
        {option.memory_gb} GB of memory while working{option.memory_measured ? ' (measured)' : ''}
      </div>
      <p className="small muted mc-blurb">{option.blurb}</p>
      {selected && <span className="mc-check">✓ Selected</span>}
    </button>
  )
}

function Quality({ value }: { value: number }) {
  const stars = value / 2
  return (
    <div className="quality" aria-label={`Quality ${stars} out of 5`} title="How well it handles JobQuest's work: judging fit and writing letters">
      <span className="faint small">Quality </span>
      {Array.from({ length: 5 }, (_, i) => (
        <i key={i} className={stars >= i + 1 ? 'full' : stars >= i + 0.5 ? 'half' : ''} />
      ))}
    </div>
  )
}
