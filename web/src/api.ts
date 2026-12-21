// Typed client for the JobQuest backend.

export type Attribute = { name: string; score: number; blurb: string }
export type Skill = { name: string; category: string; level: number; years: number | null; evidence: string }
export type Perk = { name: string; description: string; kind: string }
export type CharacterSheet = {
  name: string
  headline: string
  character_class: string
  class_description: string
  years_experience: number
  relevant_years?: number | null
  seniority: string
  attributes: Attribute[]
  skills: Skill[]
  perks: Perk[]
  strengths: string[]
  growth_quests: string[]
  industries: string[]
  education: string
  clearance: string | null
  location: string | null
  summary: string
}
export type RoleFit = {
  title: string
  fit: number
  why: string
  seniority: string
  salary_range: string
  demand: string
  remote_friendly: boolean
  search_terms: string[]
}
export type PathFocus = 'stay' | 'blend' | 'pivot'
export type PathRole = { title: string; why: string; readiness: number; search_terms: string[]; salary_range: string }
export type CareerPath = {
  goal: string
  goal_class: string
  readiness: number
  transferable: string[]
  gaps: string[]
  bridge_roles: PathRole[]
  goal_roles: PathRole[]
  quests: { title: string; detail: string; kind: string; effort: string; resource: string }[]
  keywords: string[]
  summary: string
  wish: string
  focus: PathFocus
  done: number[]
  made_at: string
}
export type Analysis = {
  sheet: CharacterSheet
  research: { roles: RoleFit[]; market_notes: string; keywords: string[]; avoid_keywords: string[] }
  provider: string
  model: string
  path?: CareerPath | null
}
export type Preferences = {
  target_roles: string[]
  keywords: string[]
  excluded_keywords: string[]
  work_modes: string[]
  country: string
  locations: string[]
  willing_to_relocate: boolean
  min_salary: number | null
  employment_types: string[]
  seniority: string[]
  weekly_goal: number
  notes: string
}
export type GPUInfo = { name: string; vendor: string; vram_gb: number; usable: boolean }
export type HardwareInfo = {
  os: string
  cpu: string
  cpu_threads: number
  ram_gb: number
  gpus: GPUInfo[]
  gpu: GPUInfo | null
  models_dir: string
  disk_free_gb: number | null
}
export type ModelOption = {
  tag: string
  name: string
  blurb: string
  quality: number // 1-10
  memory_gb: number
  memory_measured: boolean
  download_gb: number
  moe: boolean
  installed: boolean
  catalog: boolean
  fit: 'gpu' | 'split' | 'cpu' | 'too_big'
  speed: 'fast' | 'medium' | 'slow' | null
  fit_label: string
  background_load: 'light' | 'moderate' | 'heavy'
}
export type ModelAdvice = {
  hardware: HardwareInfo
  budget: { gpu_gb: number; ram_gb: number }
  summary: { level: 'great' | 'good' | 'limited'; text: string }
  recommended: ModelOption | null
  lighter: ModelOption[]
  bigger: ModelOption[]
  installed: ModelOption[]
  more: ModelOption[]
  current: { model: string; background_model: string }
}
export type OllamaTask = {
  kind: 'install' | 'pull'
  status: 'idle' | 'running' | 'done' | 'error' | 'cancelled'
  stage: string
  message: string
  model: string | null
  use_for: string | null
  item: number
  items: number
  done_bytes: number
  total_bytes: number
  rate_bps: number
  error: string | null
  hint: string | null
}
export type OllamaStatus = {
  url: string
  running: boolean
  version: string | null
  installed: boolean
  path: string | null
  can_install: boolean
  latest_version: string | null
  installer_mb: number | null
  update_available: boolean
  download_page: string
  tasks: { install: OllamaTask; pull: OllamaTask }
}
export type LLMTest = {
  ok: boolean
  message: string
  speed?: 'fast' | 'fine' | 'slow'
  words_per_sec?: number
  memory?: { total_gb: number; vram_gb: number; on_gpu: number }
  reply?: string
}
export type DesktopInfo = {
  tray: boolean
  windows: boolean
  address: string
  shortcut: { supported: boolean; exists: boolean }
}
export type TrayPointer = { supported: boolean; shown: boolean; hidden: boolean; autohide: boolean; edge: string }
export type Contact = { name: string; email: string; phone: string; location: string; links: string[] }
export type LetterTone = 'warm' | 'formal' | 'enthusiastic' | 'concise'
export type LetterLength = 'short' | 'standard' | 'detailed'
export type LetterOptions = { tone: LetterTone; length: LetterLength; instructions: string }
export type FactIssue = { statement: string; reason: string; suggestion: string }
export type CoverLetter = {
  id: number
  job_id: number
  version: number
  status: 'generating' | 'checking' | 'ready' | 'error'
  progress: string | null
  error: string | null
  tone: LetterTone
  length: LetterLength
  instructions: string | null
  content: string
  gaps: string[]
  fact_check: {
    issues: FactIssue[]
    verdict: string
    ai_checked: boolean
    checked_at: string
    stale: boolean
    fixed?: number
  } | null
  edited: boolean
  provider: string | null
  model: string | null
  created_at: string
  updated_at: string
  word_count: number
}
export type Profile = {
  contact: Contact
  has_resume: boolean
  resume_filename: string | null
  analysis_status: 'none' | 'running' | 'done' | 'error'
  analysis_progress: string | null
  analysis_error: string | null
  analysis: Analysis | null
  analyzed_at: string | null
  preferences: Preferences | null
}
export type ScannerStatus = {
  scanning: boolean
  current: string | null
  queued: number
  last_scan_at: string | null
  next_scan_at: string | null
  last_summary: { fetched?: number; new?: number; queued?: number; sources?: Record<string, Record<string, unknown>> }
  paused: boolean
}
export type Status = {
  version: string
  onboarded: boolean
  has_resume: boolean
  analysis_status: string
  has_preferences: boolean
  llm_provider: string
  llm_configured: boolean
  tour_done: boolean
  avatar: string
  intro_done: boolean
  theme: string
  notifications?: boolean
  ai_queue?: number // AI requests running or waiting right now, from everyone on this computer
  scanner: ScannerStatus
  scrapers_ok?: boolean
}
export type PowerKey = 'low' | 'balanced' | 'full'
export type PowerMode = PowerKey | 'away'
export type Power = {
  mode: PowerMode // what the user picked (away: only while away from the computer)
  level: PowerKey // what's in force right now
  reason: '' | 'away' | 'battery'
  paused: boolean // quiet: no background AI, no searches, model memory let go
  pause_reason: '' | 'game' | 'gpu' | 'snoozed' | 'waiting'
  app: string // the full-screen program
  snoozed_until: string | null // ISO time or "forever"
  pause_gpu: boolean
  gpu_watch: boolean // an NVIDIA card JobQuest can watch
  activity: 'idle' | 'working' | 'resting' | 'paused'
  rest_left: number
  threads: number | null
  cpu_threads: number | null
  battery: { plugged: boolean; percent: number | null } | null
  away_full: boolean
  away_minutes: number
  battery_low: boolean
  pause_fullscreen: boolean
  explained: boolean
  doing: string | null
  memory: { models: { name: string; gb: number; vram_gb: number }[]; gb: number; vram_gb: number } | null
  local: boolean // the AI runs on this computer (Ollama)
}
export type PowerChanges = Partial<Pick<Power, 'mode' | 'away_full' | 'away_minutes' | 'battery_low' | 'pause_fullscreen' | 'pause_gpu' | 'explained'>> & { snooze_minutes?: number }
export type Rarity = 'Common' | 'Uncommon' | 'Rare' | 'Epic' | 'Legendary'
export type UserStatus = 'saved' | 'applied' | 'interviewing' | 'offer' | 'closed' | 'hidden' | null
export type Pay = { min: number | null; max: number | null; currency: string; period: string; text: string }
export type JobBrief = {
  summary: string
  pay: Pay
  work_mode: 'remote' | 'hybrid' | 'onsite' | 'unclear' | string
  location: string
  schedule: string
  seniority: string
  experience: string
  education: string
  must_have: string[]
  nice_to_have: string[]
  responsibilities: string[]
  tools: string[]
  benefits: string[]
  extras: string[]
  source: 'ai' | 'rules'
  model?: string
  ai_failed?: boolean
}
export type Glance = Pick<JobBrief, 'pay' | 'work_mode' | 'seniority' | 'schedule' | 'must_have' | 'tools' | 'summary' | 'source'>
export type BriefCheck = { text: string; status: 'have' | 'gap' | 'unknown'; skill: string | null }
export type PassReason = 'pay' | 'location' | 'skills' | 'seniority' | 'sketchy' | 'company' | 'vibe'
export type Energy = 'low' | 'okay' | 'high'
export type JobCard = {
  id: number
  letter_count: number
  title: string
  company: string
  location: string | null
  remote: boolean | null
  salary_min: number | null
  salary_max: number | null
  salary_text: string | null
  employment_type: string | null
  source: string
  url: string
  posted_at: string | null
  found_at: string
  ready_at: string | null
  stage: string
  match_score: number | null
  legit_score: number | null
  legit_label: string | null
  verdict: string | null
  toward_goal?: number | null
  rarity: Rarity
  user_status: UserStatus
  status_updated_at: string | null
  seen: boolean
  duplicate_count: number
  glance: Glance
  skip_reason?: string | null // screened out by something the user told Bramble
  applied_at?: string | null
  close_reason?: CloseReason | null
  next_event?: JobEvent | null // the next interview or reminder (Applications board only)
  ghost?: GhostHint | null // may not be a real, open job right now (services/ghost.py)
  via?: string | null // the board a Google Jobs listing came from
  also_at?: { source: string; url: string }[] // the same job on other boards
  fresh?: boolean // posted in the last 3 days: early applicants hear back more often
  age_days?: number | null // days since the board says it was posted
  fit?: JobFit | null
  rule_reason?: string | null // the right kind of job, but not one they can take (shown under Screened out)
  knows?: string[] // people you know at this company (a referral is the biggest lift there is)
}
/** What the screening worked out, in code, before any AI: services/prefilter.py. */
export type JobFit = {
  fresh?: boolean
  level?: string
  years?: { asks: number; have: number | null; equivalent: boolean }
  tools?: { asked: string[]; have: string[]; missing: string[]; plus_missing: string[] }
  asks?: Record<string, string | boolean | number>
  learned?: number
}
export type EmailKind = 'rejection' | 'interview' | 'next_step' | 'offer' | 'received' | 'other'
export type EmailRead = {
  kind: EmailKind
  label: string
  job_id: number | null
  job: { id: number; title: string; company: string; status: string } | null
  candidates: { id: number; title: string; company: string; status: string }[]
  summary: string
  interview_at: string | null
  interview_kind: string
  with_whom: string
  to_do: string
  ai: boolean
}
export type NumbersRow = { label: string; sent: number; count: number; rate: number | null; interviews: number }
type Rate = { sent: number; count: number; rate: number | null }
export type Numbers = {
  applied: number
  early: boolean
  replies: Rate
  interviews: Rate
  offers: number
  rejections: number
  no_reply: number
  waiting: number
  median_days_to_reply: number | null
  by_source: NumbersRow[]
  by_fit: NumbersRow[]
  tailoring: { tailored: Rate; plain: Rate } | null
  note: string
}
export type Person = {
  id: number
  name: string
  company: string
  role: string
  how: 'friend' | 'coworker' | 'school' | 'recruiter' | 'met' | 'other'
  how_label: string
  email: string
  link: string
  notes: string
  last_contact: string | null
  next_contact: string | null
}
export type PersonAsk = 'referral' | 'intro' | 'checkin' | 'thanks'
type PersonFields = Pick<Person, 'name' | 'company' | 'role' | 'how' | 'email' | 'link' | 'notes'> & { next_contact?: string | null }
export type PayRange = { count: number; low: number; median: number; high: number }
export type JournalEntry = { id: number; day: string; prompt: string; kind: 'series' | 'prompt' | 'moment' | 'free'; step: number | null; text: string; created_at: string }
export type JournalToday = {
  series: { step: number; of: number; prompt: string } | null
  series_done: number
  daily: string
  moment: { kind: 'interview' | 'rejection' | 'win'; prompt: string } | null
}
export type Offer = {
  base?: number
  period?: 'year' | 'hour' | 'month'
  bonus?: number
  equity?: string
  pto_days?: number
  work_mode?: string
  start_date?: string
  deadline?: string
  benefits?: string
  notes?: string
  ask?: number
  reasons?: string
}
export type OfferView = { offer: Offer; yearly: number | null; range: PayRange | null; where: 'below' | 'typical' | 'above' | null }
export type VoiceStatus = {
  engine: 'auto' | 'browser'
  state: 'idle' | 'loading' | 'ready' | 'error' | 'missing'
  error: string | null
  downloaded: boolean
  characters: Record<string, { label: string; voice: string; choices: string[] }>
}
export type UpdateStatus = {
  current: string
  latest: { version: string; name: string; notes: string; published_at: string | null; url: string; asset: { name: string; url: string; size: number; sha256: string | null } | null } | null
  available: boolean
  dismissed: boolean
  checked_at: number | null
  error: string | null
  download: { state: 'idle' | 'downloading' | 'ready' | 'error'; done: number; total: number; error: string | null; path: string | null }
  page: string
  auto_check: boolean
  can_install: boolean
}
export type GhostHint = { level: 'likely' | 'maybe'; reasons: string[]; days: number | null }
export type CloseReason = 'rejected' | 'no_reply' | 'withdrew' | 'filled' | 'declined' | 'other'
export type InterviewKind = 'phone' | 'video' | 'onsite' | 'assessment' | 'other'
export type JobEventKind = 'interview' | 'followup' | 'thanks' | 'applied' | 'interviewing' | 'offer' | 'closed' | 'reopened' | 'heard_back'
export type JobEvent = { id: number; job_id: number; kind: JobEventKind; at: string; title: string; note: string; detail: string; done: boolean }
export type AgendaItem = JobEvent & { job_title: string; job_company: string }
export type Agenda = {
  items: AgendaItem[]
  quiet: { job_id: number; job_title: string; job_company: string; days: number }[]
  past_interviews: AgendaItem[]
  people: Person[]
}
export type Care = {
  reason: CloseReason
  label: string
  title: string
  body: string
  plan: string
  ask_plan: boolean
  steps: string[]
  reflect: boolean
  job: string
  count_line?: string
}
export type LegitSignal = { key: string; label: string; points: number; status: 'good' | 'bad' | 'neutral'; detail: string }
export type JobDetail = JobCard & {
  pay_compare: (PayRange & { where: 'below' | 'typical' | 'above'; pay: number }) | null
  events: JobEvent[]
  people: Person[]
  tailored: boolean
  description: string
  apply_url: string | null
  tags: string[] | null
  prefilter_score: number
  prefilter_notes: string[] | null
  match_detail: {
    score?: number
    verdict?: string
    why_fits?: string[]
    gaps?: string[]
    blockers?: string[]
    seniority_fit?: string
    rule_only?: boolean
    toward_goal?: number | null
    goal_note?: string
  } | null
  legit_detail: {
    label: string
    rule_score: number
    ai_score: number | null
    signals: LegitSignal[]
    review: {
      score: number
      verdict: string
      company_summary: string
      positives: string[]
      concerns: string[]
      research_notes: string[]
    } | null
    review_error: string | null
    researched_online: boolean
    disclaimer: string
  } | null
  notes: string | null
  stage_error: string | null
  brief: JobBrief
  brief_checks: { must_have: BriefCheck[]; nice_to_have: BriefCheck[] }
}
export type Quest = { key: string; kind?: string; title: string; description: string; progress: number; target: number; reward: number; done: boolean }
export type AchievementInfo = { key: string; title: string; description: string; icon: string; unlocked_at: string | null }
export type GameSummary = {
  xp: number
  level: number
  title: string
  level_floor: number
  level_ceiling: number
  streak: number
  best_streak: number
  rested_today: boolean
  quests: Quest[]
  applied_this_week: number
  achievements: AchievementInfo[]
  recent: { kind: string; xp: number; at: string; note: string | null }[]
  energy: Energy | null
  week: { xp: number; hunts: number; applications: number; interviews: number; quests: number; best_day: string | null }
  chest_opened: boolean
  bounties: Quest[]
  days: { date: string; label: string; state: 'active' | 'rest' | 'quiet' | 'future'; today: boolean }[]
  recap: string[]
  plans: { today: string | null; tomorrow: string | null }
}
export type SourceInfo = {
  key: string
  label: string
  description: string
  homepage: string
  needs_keys: string[]
  configured: boolean
  attribution: string | null
  min_interval_minutes: number
  unofficial: boolean
  status: { at: string; fetched: number; new: number; error: string | null; blocked_until: string | null } | null
}
export type Settings = {
  llm_provider: 'ollama' | 'claude'
  ollama_url: string
  ollama_model: string
  ollama_background_model: string
  ollama_measured_gb: Record<string, { total_gb: number; vram_gb: number; on_gpu: number; at: string }>
  ollama_num_ctx: number
  claude_model: string
  claude_web_research: boolean
  paused: boolean
  scan_interval_minutes: number
  ai_budget_per_scan: number
  min_match: number
  min_legit: number
  notifications: boolean
  tour_done: boolean
  sources: Record<string, boolean>
  watchlist: Record<string, string[]>
  adzuna_app_id: string
  adzuna_country: string
  usajobs_email: string
  realm_url: string
  realm_user: string
  realm_share_details: boolean
  avatar: string
  intro_done: boolean
  theme: string
  scrapers_ok: boolean
  squire_mode: 'review' | 'auto'
  squire_daily_cap: number
  squire_tailor: boolean
  squire_cover_letter: 'if_asked' | 'always' | 'never'
  squire_autopilot: boolean
  squire_autopilot_min_fit: number
  setback_plan: string
  google_jobs_monthly: number
  google_jobs_used: { month?: string; count?: number }
  voice_engine: 'auto' | 'browser'
  voices: Record<string, string>
  update_check: boolean
  update_seen: string
}

export type SquireField = { label: string; kind: string; required: boolean; value: string; source: string; note: string; options: string[] }
export type SquireStatus = 'queued' | 'working' | 'waiting_you' | 'needs_you' | 'submitted' | 'failed' | 'cancelled'
export type SquireApp = {
  id: number
  job_id: number
  status: SquireStatus
  mode: 'review' | 'auto'
  ats: string | null
  url: string | null
  message: string | null
  fields: SquireField[]
  learned: number
  has_screenshot: boolean
  created_at: string
  updated_at: string
  submitted_at: string | null
  job?: { id: number; title: string; company: string; match_score: number | null }
}
export type SquireCandidate = { id: number; title: string; company: string; match_score: number | null; ats: string; support: 'full' | 'assist' | 'none'; note: string }
export type SquireAnswer = { id: number; question: string; answer: string; uses: number }
export type SquireOverview = {
  facts: Record<string, string>
  fact_labels: Record<string, string>
  missing: string[]
  resume_file: string | null
  applications: SquireApp[]
  candidates: SquireCandidate[]
  answers: SquireAnswer[]
  submitted_today: number
  runner: { running: boolean; browser_open: boolean; current: number | null; error: string | null }
  settings: Pick<Settings, 'squire_mode' | 'squire_daily_cap' | 'squire_tailor' | 'squire_cover_letter' | 'squire_autopilot' | 'squire_autopilot_min_fit'>
}
export type SquireTarget = { url: string; ats: string; support: 'full' | 'assist' | 'none'; note: string }
export type SettingsResponse = { settings: Settings; secrets: Record<string, boolean>; sources: SourceInfo[] }
export type Reward = { xp_gained: number; level_up: { level: number; title: string } | null; quests: string[]; achievements: { title: string; icon: string }[] }

export type RealmStatus = { url: string; user: string; connected: boolean; builtin?: boolean; share_details: boolean; last_sync: { ok?: boolean; reason?: string; added?: number } }
export type RealmWeek = { xp: number; applications: number; hunts: number; interviews: number; quests: number }
export type RealmUser = {
  id: number
  username: string
  display_name: string
  avatar: string
  character_class: string
  level: number
  title: string
  xp: number
  streak: number
  best_streak: number
  achievements: number
  bio: string
  online: boolean
  week: RealmWeek
  badges?: { icon: string; title: string }[]
}
export type RealmMe = RealmUser & {
  discoverable: boolean
  share_activity: boolean
  party: { id: number; name: string } | null
  guild: { id: number; name: string; tag: string; emblem: string; role: string } | null
  friend_requests: number
}
export type RealmActivity = {
  id: number
  kind: string
  icon: string
  text: string
  created_at: string
  user: { username: string; display_name: string; avatar: string; level: number }
  cheers: number
  cheered: boolean
}
export type RealmMessage = { id: number; text: string; created_at: string; user: { username: string; display_name: string; avatar: string } }
export type RealmParty = {
  id: number
  name: string
  code: string
  leader: boolean
  goal_kind: 'applications' | 'hunts' | 'xp' | 'quests'
  goal_target: number
  progress: number
  week: string
  members: (RealmUser & { leader: boolean })[]
  max: number
  messages: RealmMessage[]
}
export type RealmGuildSummary = { id: number; name: string; tag: string; emblem: string; description: string; public: boolean; members: number; week_xp: number; max: number }
export type RealmGuild = RealmGuildSummary & {
  role: 'leader' | 'officer' | 'member'
  invite_code: string | null
  tiers: { name: string; icon: string; xp: number }[]
  week: string
  member_list: (RealmUser & { role: string })[]
  messages: RealmMessage[]
}
export type RealmFriends = { friends: (RealmUser & { friendship_id: number })[]; incoming: (RealmUser & { friendship_id: number })[]; outgoing: (RealmUser & { friendship_id: number })[] }
export type RealmBoard = { scope: string; metric: string; week: string; rows: (RealmUser & { rank: number; you: boolean })[] }

export type InterviewGrade = { score: number; verdict: string; strengths: string[]; improve: string[]; stronger_answer: string }
export type InterviewPrep = {
  id: number
  boss: { name: string; emoji: string; taunt: string }
  questions: { question: string; kind: string; why: string; tip: string; outline: string }[]
  answers: Record<string, { answer: string; grade: InterviewGrade; last?: InterviewGrade; at: string }>
  model: string | null
  hp: number
  hp_max: number
  defeated: boolean
  calls?: { at: string; mode: 'voice' | 'text'; seconds: number; results: { index: number; question: string; score: number | null }[] }[]
}

export type ForgeLine = { n: number; text: string; kind: string }
export type ForgeEdit = { n: number; before: string; after: string; on: boolean }
export type ForgeBlock = { kind: string; text: string }
export type ForgeIssue = { statement: string; reason: string }
export type TailoredResume = {
  id: number
  data: {
    /** inplace: their own Word file, reworded line by line; lines: their text/PDF resume's own lines, reworded the same way;
     *  rebuilt: a fresh layout following theirs (the fallback, and older results) */
    mode?: 'inplace' | 'lines' | 'rebuilt'
    source?: string
    lines?: ForgeLine[]
    edits?: ForgeEdit[]
    notice?: string
    headline?: string
    summary?: string
    skills?: string[]
    experience?: { title: string; company: string; dates: string; bullets: string[] }[]
    education?: string[]
    certifications?: string[]
    matched: string[]
    missing: string[]
  }
  checks: {
    figures: ForgeIssue[]
    facts?: ForgeIssue[]
    dropped_skills: string[]
    rejected?: { n: number; before: string; after: string; reason: string }[]
    ok: boolean
  }
  /** rebuilt: exactly what the Word file will contain */
  preview?: ForgeBlock[]
  /** inplace: why it needs re-forging (their Word file changed), or "" */
  stale?: string
  model: string | null
  created_at: string
}

export type BuilderBullet = { text: string; on: boolean; flag: string }
export type BuilderJob = { title: string; company: string; location: string; start: string; end: string; notes?: string; bullets: BuilderBullet[]; asked?: boolean }
export type BuilderSchool = { school: string; degree: string; year: string }
export type BuilderData = {
  contact: Contact
  target: string
  headline: string
  summary: string
  jobs: BuilderJob[]
  education: BuilderSchool[]
  certifications: string[]
  skills: string[]
  skill_ideas: string[]
}
export type BuilderInput = { kind: 'contact' | 'text' | 'choices' | 'skills' | 'summary' | 'done'; placeholder?: string; skip?: string; choices?: string[]; long?: boolean }
export type ResumeDraft = {
  id: number
  mode: 'new' | 'update'
  status: string
  data: BuilderData
  step: { name: string; job?: number; question?: string }
  chat: { who: 'frog' | 'you'; text: string }[]
  input: BuilderInput
  years: number | null
}
export type BuilderReply = { text?: string; choice?: string; contact?: Contact; skills?: string[] }

export type ScoutChangeKind =
  | 'avoid_skill'
  | 'avoid_title'
  | 'avoid_company'
  | 'avoid_level'
  | 'max_years'
  | 'note'
  | 'min_salary'
  | 'work_modes'
  | 'add_role'
  | 'remove_role'
  | 'add_location'
  | 'remove_location'
  | 'seniority'
  | 'path_focus'
  | 'path_goal'
export type ScoutChange = { kind: ScoutChangeKind; value: unknown; label: string; impact: number | null }
export type ScoutProposal = { changes: ScoutChange[]; status: 'proposed' | 'applied' | 'declined'; kept?: number[]; result?: { cleared: number } }
export type ScoutMessage = { id: number; who: 'you' | 'scout'; text: string; job_id: number | null; proposal: ScoutProposal | null; at: string }
export type ScoutLesson = { id: number; kind: ScoutChangeKind; value: unknown; label: string; said: string | null; created_at: string; skipped: number }
export type ScoutState = { name: string; ai: boolean; messages: ScoutMessage[]; lessons: ScoutLesson[]; skipped: number }

/** Who's using JobQuest. On the desktop app that's always its own person; a shared JobQuest asks everyone to sign in. */
export type Me = {
  host_mode: boolean
  signed_in: boolean
  house?: string // what the owner calls their shared JobQuest
  needs_setup: boolean
  role: 'owner' | 'member' | null
  name: string | null
  username: string | null
}
export type HostPerson = {
  id: number
  username: string
  display_name: string
  role: 'owner' | 'member'
  created_at: string
  last_seen: string | null
  disabled: boolean
  data_mb: number | null
}
export type Invite = { id: number; kind: 'join' | 'reset'; note: string; created_at: string; expires_at: string }
export type PeopleState = { people: HostPerson[]; invites: Invite[] }
export type InviteInfo = { kind: 'join' | 'reset'; from: string | null; username: string | null; expires_at: string }
export type ShareState = { running: boolean; enabled: boolean; forced?: boolean; public_urls: string[]; has_owner: boolean; restart_needed: boolean; port: number }
export type NewAccount = { username: string; password: string; display_name: string; code?: string }

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} }
  if (body instanceof FormData) init.body = body
  else if (body !== undefined) {
    init.body = JSON.stringify(body)
    init.headers = { 'Content-Type': 'application/json' }
  }
  const resp = await fetch(path, init)
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`
    try {
      const data = await resp.json()
      if (data.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      if (resp.status === 401 && data.signin) window.dispatchEvent(new Event('jq:signin')) // signed out (or the session ran out): back to the sign-in screen
    } catch {
      /* non-JSON error */
    }
    throw new Error(detail)
  }
  return resp.json() as Promise<T>
}

export const api = {
  me: () => request<Me>('GET', '/api/auth/me'),
  login: (username: string, password: string) => request<{ ok: boolean }>('POST', '/api/auth/login', { username, password }),
  logout: () => request<{ ok: boolean }>('POST', '/api/auth/logout'),
  setupOwner: (body: NewAccount) => request<{ ok: boolean }>('POST', '/api/auth/setup', body),
  inviteInfo: (code: string) => request<InviteInfo>('GET', `/api/auth/invite/${encodeURIComponent(code)}`),
  join: (body: NewAccount) => request<{ ok: boolean }>('POST', '/api/auth/join', body),
  resetPassword: (code: string, password: string) => request<{ ok: boolean }>('POST', '/api/auth/reset', { code, password }),
  changePassword: (old: string, next: string) => request<{ ok: boolean }>('POST', '/api/auth/password', { old, new: next }),
  hostPeople: () => request<PeopleState>('GET', '/api/host/people'),
  createInvite: (note: string, days = 7) => request<PeopleState & { link: string }>('POST', '/api/host/invites', { note, days }),
  cancelInvite: (id: number) => request<PeopleState>('DELETE', `/api/host/invites/${id}`),
  resetLink: (id: number) => request<{ link: string }>('POST', `/api/host/people/${id}/reset`),
  setPersonPaused: (id: number, disabled: boolean) => request<PeopleState>('PUT', `/api/host/people/${id}`, { disabled }),
  removePerson: (id: number) => request<PeopleState>('DELETE', `/api/host/people/${id}`),
  share: () => request<ShareState>('GET', '/api/host/share'),
  restart: () => request<{ ok: boolean }>('POST', '/api/host/restart'),
  setHouse: (name: string) => request<{ house: string }>('PUT', '/api/host/house', { name }),
  saveShare: (body: { enabled: boolean; public_urls: string[]; owner?: NewAccount }) => request<ShareState>('PUT', '/api/host/share', body),
  status: () => request<Status>('GET', '/api/status'),
  power: () => request<Power>('GET', '/api/power'),
  setPower: (changes: PowerChanges) => request<Power>('PUT', '/api/power', changes),
  profile: () => request<Profile>('GET', '/api/profile'),
  uploadResume: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<{ ok: boolean }>('POST', '/api/profile/resume', form)
  },
  reanalyze: () => request<{ ok: boolean }>('POST', '/api/profile/analyze'),
  preferenceDefaults: () => request<Preferences>('GET', '/api/profile/preferences/defaults'),
  savePreferences: (p: Preferences) => request<Preferences>('PUT', '/api/profile/preferences', p),
  settings: () => request<SettingsResponse>('GET', '/api/settings'),
  saveSettings: (changes: Partial<Settings>) => request<Settings>('PUT', '/api/settings', changes),
  saveSecret: (name: string, value: string | null) => request<{ ok: boolean }>('PUT', '/api/settings/secret', { name, value }),
  testLLM: (purpose: 'interactive' | 'background' = 'interactive') => request<LLMTest>('POST', `/api/llm/test?purpose=${purpose}`),
  ollamaStatus: () => request<OllamaStatus>('GET', '/api/ollama/status'),
  ollamaStart: () => request<OllamaStatus>('POST', '/api/ollama/start'),
  ollamaInstall: () => request<OllamaStatus['tasks']>('POST', '/api/ollama/install', { consent: true }),
  ollamaCancelInstall: () => request<OllamaStatus['tasks']>('DELETE', '/api/ollama/install'),
  ollamaModels: (refresh = false) => request<ModelAdvice>('GET', `/api/ollama/models${refresh ? '?refresh=true' : ''}`),
  ollamaPull: (items: { model: string; use_for: 'main' | 'background' }[]) => request<OllamaStatus['tasks']>('POST', '/api/ollama/pull', { items }),
  ollamaCancelPull: () => request<OllamaStatus['tasks']>('DELETE', '/api/ollama/pull'),
  scan: () => request<{ ok: boolean }>('POST', '/api/scan'),
  jobs: (view: 'feed' | 'tracker' | 'hidden' | 'rejected') => request<JobCard[]>('GET', `/api/jobs?view=${view}`),
  jobStats: () =>
    request<{ by_stage: Record<string, number>; by_status: Record<string, number>; unseen: number; total: number; journey: Record<'scouted' | 'reviewed' | 'passed' | 'claimed' | 'applied' | 'interviews' | 'offers', number> }>('GET', '/api/jobs/stats'),
  job: (id: number) => request<JobDetail>('GET', `/api/jobs/${id}`),
  setStatus: (id: number, status: UserStatus) => request<{ ok: boolean; reward: Reward }>('POST', `/api/jobs/${id}/status`, { status }),
  agenda: () => request<Agenda>('GET', '/api/tracker/agenda'),
  addInterview: (jobId: number, body: { at: string; kind: InterviewKind; with_whom?: string; note?: string }) =>
    request<{ event: JobEvent; moved: boolean; reward: Reward }>('POST', `/api/tracker/jobs/${jobId}/interview`, body),
  addReminder: (jobId: number, at: string, title = '') => request<JobEvent>('POST', `/api/tracker/jobs/${jobId}/reminder`, { at, title }),
  updateEvent: (id: number, changes: Partial<Pick<JobEvent, 'at' | 'title' | 'note' | 'detail' | 'done'>>) =>
    request<JobEvent>('PATCH', `/api/tracker/events/${id}`, changes),
  deleteEvent: (id: number) => request<{ ok: boolean }>('DELETE', `/api/tracker/events/${id}`),
  debrief: (id: number, feeling: 'great' | 'okay' | 'rough', note = '') =>
    request<{ event: JobEvent; reward: Reward }>('POST', `/api/tracker/events/${id}/debrief`, { feeling, note }),
  calendarUrl: (id: number) => `/api/tracker/events/${id}/calendar`,
  closeJob: (jobId: number, reason: CloseReason, note = '') => request<{ reward: Reward; care: Care }>('POST', `/api/tracker/jobs/${jobId}/close`, { reason, note }),
  people: () => request<Person[]>('GET', '/api/people'),
  peopleAt: (company: string) => request<Person[]>('GET', `/api/people/at?company=${encodeURIComponent(company)}`),
  addPerson: (p: PersonFields) => request<Person>('POST', '/api/people', p),
  updatePerson: (id: number, p: PersonFields) => request<Person>('PUT', `/api/people/${id}`, p),
  deletePerson: (id: number) => request<{ ok: boolean }>('DELETE', `/api/people/${id}`),
  personContacted: (id: number, checkBackDays: number | null) =>
    request<{ person: Person; reward: Reward }>('POST', `/api/people/${id}/contacted`, { check_back_days: checkBackDays }),
  draftToPerson: (id: number, ask: PersonAsk, jobId?: number) =>
    request<{ subject: string; body: string; ai: boolean }>('POST', `/api/people/${id}/draft`, { ask, job_id: jobId ?? null }),
  payRange: () => request<{ range: PayRange | null }>('GET', '/api/tracker/pay'),
  journal: () => request<{ entries: JournalEntry[]; today: JournalToday }>('GET', '/api/journal'),
  writeJournal: (body: { text: string; prompt: string; kind: JournalEntry['kind']; step?: number }) => request<JournalEntry>('POST', '/api/journal', body),
  editJournal: (id: number, text: string) => request<JournalEntry>('PUT', `/api/journal/${id}`, { text }),
  deleteJournal: (id: number) => request<{ ok: boolean }>('DELETE', `/api/journal/${id}`),
  offer: (jobId: number) => request<OfferView>('GET', `/api/tracker/jobs/${jobId}/offer`),
  saveOffer: (jobId: number, offer: Offer) => request<OfferView>('PUT', `/api/tracker/jobs/${jobId}/offer`, offer),
  compareOffers: () => request<{ job_id: number; title: string; company: string; match_score: number | null; offer: Offer; yearly: number | null }[]>('GET', '/api/tracker/offers'),
  counterOffer: (jobId: number) => request<{ subject: string; body: string; ai: boolean }>('POST', `/api/tracker/jobs/${jobId}/counter`),
  voice: () => request<VoiceStatus>('GET', '/api/voice'),
  prepareVoice: () => request<VoiceStatus>('POST', '/api/voice/prepare'),
  updates: () => request<UpdateStatus>('GET', '/api/updates'),
  checkUpdates: () => request<UpdateStatus>('POST', '/api/updates/check'),
  downloadUpdate: () => request<UpdateStatus>('POST', '/api/updates/download'),
  installUpdate: () => request<{ ok: boolean }>('POST', '/api/updates/install'),
  dismissUpdate: () => request<UpdateStatus>('POST', '/api/updates/dismiss'),
  numbers: () => request<Numbers>('GET', '/api/tracker/numbers'),
  readEmail: (text: string) => request<EmailRead>('POST', '/api/tracker/email/read', { text }),
  applyEmail: (body: { job_id: number; kind: Exclude<EmailKind, 'rejection'>; summary: string; interview_at?: string | null; interview_kind?: string; with_whom?: string; to_do?: string }) =>
    request<{ kind: string; moved?: boolean; reward?: Reward }>('POST', '/api/tracker/email/apply', body),
  keepWaiting: (jobId: number) => request<JobEvent>('POST', `/api/tracker/jobs/${jobId}/keep-waiting`),
  reflect: (jobId: number, text: string) => request<{ ok: boolean }>('POST', `/api/tracker/jobs/${jobId}/reflect`, { text }),
  setSetbackPlan: (plan: string) => request<{ plan: string }>('PUT', '/api/tracker/setback-plan', { plan }),
  setNotes: (id: number, notes: string) => request<{ ok: boolean }>('PUT', `/api/jobs/${id}/notes`, { notes }),
  makeBrief: (id: number) => request<{ brief: JobBrief }>('POST', `/api/jobs/${id}/brief`),
  decide: (id: number, action: 'claim' | 'pass' | 'undo', reason?: PassReason) =>
    request<{ ok: boolean; reward: Reward }>('POST', `/api/jobs/${id}/decide`, { action, reason: reason ?? null }),
  passReason: (id: number, reason: PassReason) => request<{ ok: boolean }>('POST', `/api/jobs/${id}/pass-reason`, { action: 'pass', reason }),
  huntInsights: () => request<{ pass_reasons: Partial<Record<PassReason, number>> }>('GET', '/api/jobs/hunt/insights'),
  setEnergy: (level: Energy) => request<GameSummary>('POST', '/api/game/energy', { level }),
  addManualJob: (body: { text: string; url: string | null; title: string | null; company: string | null }) =>
    request<{ id: number; existing: boolean }>('POST', '/api/jobs/manual', body),
  interview: (id: number) => request<{ prep: InterviewPrep | null }>('GET', `/api/jobs/${id}/interview`),
  makeInterview: (id: number) => request<{ prep: InterviewPrep }>('POST', `/api/jobs/${id}/interview`),
  interviewCallReact: (id: number, index: number, answer: string, earlier: string, allowFollowUp: boolean) =>
    request<{ reaction: string; follow_up: string }>('POST', `/api/jobs/${id}/interview/call/react`, { index, answer, earlier, allow_follow_up: allowFollowUp }),
  interviewCallHold: (seconds: number, warm = true) => request<{ held: boolean }>('POST', '/api/jobs/interview/call/hold', { seconds, warm }),
  interviewCallAsk: (id: number, question: string) => request<{ answer: string }>('POST', `/api/jobs/${id}/interview/call/ask`, { question }),
  interviewCallFinish: (id: number, body: { mode: 'voice' | 'text'; seconds: number; transcript: { who: string; text: string; at: number }[]; results: { index: number; question: string; score: number | null }[] }) =>
    request<{ prep: InterviewPrep; reward: Reward }>('POST', `/api/jobs/${id}/interview/call/finish`, body),
  answerInterview: (id: number, index: number, answer: string, spoken = false) =>
    request<{ prep: InterviewPrep; grade: InterviewGrade; damage: number; defeated_now: boolean }>('POST', `/api/jobs/${id}/interview/answer`, { index, answer, spoken }),
  followup: (id: number, kind: 'followup' | 'thanks' = 'followup') =>
    request<{ subject: string; body: string; days: number | null; ai: boolean }>('POST', `/api/jobs/${id}/followup?kind=${kind}`),
  followupSent: (id: number, kind: 'followup' | 'thanks' = 'followup') => request<{ ok: boolean; reward: Reward }>('POST', `/api/jobs/${id}/followup/sent?kind=${kind}`),
  tailored: (id: number) => request<{ resume: TailoredResume | null }>('GET', `/api/jobs/${id}/resume`),
  makeTailored: (id: number) => request<{ resume: TailoredResume }>('POST', `/api/jobs/${id}/resume`),
  tailoredText: (id: number) => request<{ text: string }>('GET', `/api/jobs/${id}/resume/text`),
  tailoredDocxUrl: (id: number) => `/api/jobs/${id}/resume/docx`,
  setTailoredEdit: (id: number, n: number, on: boolean) => request<{ resume: TailoredResume }>('POST', `/api/jobs/${id}/resume/edit`, { n, on }),
  recheck: (id: number) => request<{ ok: boolean }>('POST', `/api/jobs/${id}/recheck`),
  letters: (jobId: number) => request<CoverLetter[]>('GET', `/api/jobs/${jobId}/letters`),
  createLetter: (jobId: number, options: LetterOptions) => request<CoverLetter>('POST', `/api/jobs/${jobId}/letters`, options),
  saveLetter: (id: number, content: string) => request<CoverLetter>('PUT', `/api/letters/${id}`, { content }),
  checkLetter: (id: number) => request<CoverLetter>('POST', `/api/letters/${id}/check`),
  deleteLetter: (id: number) => request<{ ok: boolean }>('DELETE', `/api/letters/${id}`),
  letterDocxUrl: (id: number) => `/api/letters/${id}/docx`,
  squire: () => request<SquireOverview>('GET', '/api/squire'),
  squireFacts: (changes: Record<string, string>) => request<{ facts: Record<string, string>; missing: string[] }>('PUT', '/api/squire/facts', changes),
  squireResumeFile: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<{ resume_file: string }>('POST', '/api/squire/resume-file', form)
  },
  squireTarget: (jobId: number) => request<SquireTarget>('GET', `/api/squire/target/${jobId}`),
  squireApply: (jobId: number, mode?: 'review' | 'auto') => request<SquireApp>('POST', `/api/squire/apply/${jobId}`, mode ? { mode } : {}),
  squireCancel: (appId: number) => request<SquireApp>('POST', `/api/squire/applications/${appId}/cancel`),
  squireSubmitted: (appId: number) => request<SquireApp>('POST', `/api/squire/applications/${appId}/submitted`),
  squireScreenshotUrl: (appId: number) => `/api/squire/applications/${appId}/screenshot`,
  squireAddAnswer: (question: string, answer: string) => request<{ answers: SquireAnswer[] }>('POST', '/api/squire/answers', { question, answer }),
  squireEditAnswer: (id: number, question: string, answer: string) => request<{ answers: SquireAnswer[] }>('PUT', `/api/squire/answers/${id}`, { question, answer }),
  squireDeleteAnswer: (id: number) => request<{ answers: SquireAnswer[] }>('DELETE', `/api/squire/answers/${id}`),
  builder: () => request<{ draft: ResumeDraft | null; ai: boolean }>('GET', '/api/builder'),
  builderStart: (mode: 'new' | 'update') => request<{ draft: ResumeDraft }>('POST', '/api/builder/start', { mode }),
  builderReply: (body: BuilderReply) => request<{ draft: ResumeDraft }>('POST', '/api/builder/reply', body),
  builderEdit: (data: Omit<BuilderData, 'target' | 'skill_ideas'>) => request<{ draft: ResumeDraft }>('PUT', '/api/builder/data', data),
  builderDiscard: () => request<{ draft: null }>('DELETE', '/api/builder'),
  builderUse: () => request<{ ok: boolean; filename: string }>('POST', '/api/builder/use'),
  builderDocxUrl: '/api/builder/docx',
  scout: () => request<ScoutState>('GET', '/api/scout'),
  scoutChat: (text: string, jobId?: number | null) => request<ScoutState>('POST', '/api/scout/chat', { text, job_id: jobId ?? null }),
  scoutDecide: (id: number, action: 'apply' | 'decline', keep?: number[]) => request<ScoutState>('POST', `/api/scout/proposals/${id}`, { action, keep }),
  scoutAddLesson: (kind: ScoutChangeKind, value: unknown) => request<ScoutState>('POST', '/api/scout/lessons', { kind, value }),
  scoutForget: (id: number) => request<ScoutState>('DELETE', `/api/scout/lessons/${id}`),
  scoutClearChat: () => request<ScoutState>('DELETE', '/api/scout/chat'),
  makePath: (goal: string, focus: PathFocus) => request<{ path: CareerPath }>('POST', '/api/profile/path', { goal, focus }),
  setPathFocus: (focus: PathFocus) => request<{ path: CareerPath }>('PUT', '/api/profile/path/focus', { focus }),
  pathStep: (index: number, done: boolean) => request<{ path: CareerPath; reward: Reward }>('POST', '/api/profile/path/step', { index, done }),
  clearPath: () => request<{ path: null }>('DELETE', '/api/profile/path'),
  saveContact: (contact: Contact) => request<Contact>('PUT', '/api/profile/contact', contact),
  desktop: () => request<DesktopInfo>('GET', '/api/desktop'),
  pointToTray: () => request<TrayPointer>('POST', '/api/desktop/point-to-tray'),
  openTaskbarSettings: () => request<{ ok: boolean }>('POST', '/api/desktop/taskbar-settings'),
  createShortcut: () => request<{ ok: boolean; path: string }>('POST', '/api/desktop/shortcut'),
  testNotification: () => request<{ ok: boolean }>('POST', '/api/notify/test'),
  autostart: () => request<{ supported: boolean; enabled: boolean }>('GET', '/api/autostart'),
  setAutostart: (enabled: boolean) => request<{ supported: boolean; enabled: boolean }>('PUT', '/api/autostart', { enabled }),
  game: () => request<GameSummary>('GET', '/api/game'),
  realmStatus: () => request<RealmStatus>('GET', '/api/realm/status'),
  realmProbe: (url: string) => request<{ ok: boolean; url: string; version: string }>('POST', '/api/realm/probe', { url }),
  realmAuth: (action: 'login' | 'register', body: { url: string; username: string; password: string; display_name?: string }) =>
    request<{ ok: boolean; user: RealmUser }>('POST', `/api/realm/auth/${action}`, body),
  realmLogout: () => request<{ ok: boolean }>('POST', '/api/realm/logout'),
  realmPrefs: (share_details: boolean) => request<RealmStatus>('PUT', '/api/realm/prefs', { share_details }),
  realmSync: () => request<{ ok: boolean; added?: number; reason?: string }>('POST', '/api/realm/sync'),
  /** A call to the realm itself, passed through the local backend (which adds the session token). */
  realm: <T,>(method: 'GET' | 'POST' | 'PATCH' | 'DELETE', path: string, body?: unknown) => request<T>(method, `/api/realm/v1/${path}`, body),
  rest: () => request<Reward>('POST', '/api/game/rest'),
  planTomorrow: (text: string) => request<GameSummary['plans']>('POST', '/api/game/plan', { text }),
  openChest: () => request<{ already: boolean; rarity: string; xp: number; tip: string }>('POST', '/api/game/chest'),
}

let errorReports = 0

/** Fire-and-forget: send a browser error to the backend log. Capped so a loop can't flood it. */
export function reportClientError(kind: string, message: string, stack?: string) {
  if (errorReports++ >= 20) return
  fetch('/api/client-error', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      kind: kind.slice(0, 40),
      message: String(message).slice(0, 2000),
      stack: (stack ?? '').slice(0, 12000),
      url: window.location.href.slice(0, 500),
    }),
  }).catch(() => {
    /* server unreachable; nothing more we can do */
  })
}

export function formatSalary(j: { salary_min: number | null; salary_max: number | null; salary_text: string | null }): string | null {
  const k = (n: number) => (n >= 1000 ? `$${Math.round(n / 1000)}k` : `$${n}`)
  if (j.salary_min && j.salary_max && j.salary_min !== j.salary_max) return `${k(j.salary_min)} – ${k(j.salary_max)}`
  if (j.salary_min || j.salary_max) return k((j.salary_min || j.salary_max)!)
  return j.salary_text
}

export function timeAgo(iso: string | null): string {
  if (!iso) return ''
  const then = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z').getTime()
  const mins = Math.round((Date.now() - then) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.round(mins / 60)
  if (hrs < 48) return `${hrs}h ago`
  return `${Math.round(hrs / 24)}d ago`
}

const CURRENCY: Record<string, string> = { USD: '$', GBP: '£', EUR: '€', CAD: 'C$', AUD: 'A$' }

/** "$85k – $110k /yr", "$24 – $28 /hr", or null when the posting doesn't say. */
/** A plain word for a fit score. */
export function fitWord(score: number | null | undefined) {
  const s = score ?? 0
  return s >= 85 ? 'Great fit' : s >= 70 ? 'Good fit' : s >= 55 ? 'Possible fit' : 'Long shot'
}

export function formatPay(pay: Pay | null | undefined): string | null {
  if (!pay) return null
  const sym = CURRENCY[pay.currency] ?? (pay.currency ? pay.currency + ' ' : '$')
  const hourly = pay.period === 'hour'
  const fmt = (n: number) => (hourly || n < 1000 ? `${sym}${Math.round(n * 100) / 100}` : `${sym}${Math.round(n / 1000)}k`)
  const per = hourly ? ' /hr' : pay.period === 'month' ? ' /mo' : ' /yr'
  if (pay.min && pay.max && pay.max !== pay.min) return `${fmt(pay.min)} – ${fmt(pay.max)}${per}`
  if (pay.min || pay.max) return `${fmt((pay.min || pay.max)!)}${per}`
  return pay.text || null
}

export const WORK_MODE: Record<string, { icon: 'globe' | 'shuffle' | 'building' | 'pin'; label: string }> = {
  remote: { icon: 'globe', label: 'Remote' },
  hybrid: { icon: 'shuffle', label: 'Hybrid' },
  onsite: { icon: 'building', label: 'On-site' },
  unclear: { icon: 'pin', label: 'Not stated' },
}

export const SENIORITY_LABEL: Record<string, string> = {
  entry: 'Entry level', junior: 'Junior', mid: 'Mid level', senior: 'Senior', lead: 'Lead', principal: 'Principal',
}
