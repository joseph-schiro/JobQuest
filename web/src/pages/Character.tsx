import { useState } from 'react'
import { api, type GameSummary, type Profile } from '../api'
import { CharacterSheet } from '../components/CharacterSheet'
import { classIcon } from '../components/Hud'
import { Icon } from '../components/Icon'
import { PathPanel } from '../components/PathPanel'
import { PreferencesForm } from '../components/PreferencesForm'
import { useToast } from '../components/Toasts'
import { sfx } from '../game/sfx'
import { AVATARS } from './Tavern'

type Tab = 'sheet' | 'path' | 'prefs'

/** Profile: what JobQuest knows about you, where you want to go, and what you're looking for. */
export function Character({ profile, avatar, onChanged, onSettings, game }: { profile: Profile; game: GameSummary | null; avatar: string; theme: string; onChanged: () => void; onSettings: () => void }) {
  const [tab, setTab] = useState<Tab>(() => (window.location.hash === '#path' ? 'path' : 'sheet'))
  const toast = useToast()

  const upload = async (file?: File) => {
    if (!file) return
    try {
      await api.uploadResume(file)
      toast('Resume received', 'Reading it now. This takes a minute or two.')
      onChanged()
    } catch (e) {
      toast('Upload failed', (e as Error).message)
    }
  }

  return (
    <div className="profile-page">
      <header className="page-head">
        <div>
          <h1>Profile</h1>
          <p>What JobQuest knows about you, where you want to go, and what you’re looking for.</p>
        </div>
        <button className="btn sm ghost" onClick={onSettings}>
          <Icon name="gear" size={16} /> Settings
        </button>
      </header>

      <div className="seg profile-tabs" role="tablist">
        {(
          [
            ['sheet', 'About you'],
            ['path', 'Your path'],
            ['prefs', 'Job preferences'],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>

      {profile.analysis_status === 'running' && (
        <div className="info-box row">
          <span className="spinner" /> {profile.analysis_progress ?? 'Reading your resume…'}
        </div>
      )}
      {profile.analysis_status === 'error' && <div className="error-box">The last read of your resume failed: {profile.analysis_error}</div>}

      {tab === 'path' && profile.analysis && <PathPanel path={profile.analysis.path ?? null} currentClass={profile.analysis.sheet.character_class} onChanged={() => onChanged()} />}
      {tab === 'path' && !profile.analysis && <div className="info-box">Upload your resume first, then JobQuest can plan a path with you.</div>}

      {tab === 'sheet' && (
        <>
          <section className="panel resume-row">
            <div>
              <strong>Your resume</strong>
              <div className="faint small">{profile.resume_filename ?? 'None uploaded yet'}</div>
            </div>
            <span className="spacer" />
            <label className="btn sm">
              Upload a new one
              <input type="file" hidden accept=".pdf,.docx,.txt,.md" onChange={(e) => upload(e.target.files?.[0])} />
            </label>
            <button className="btn sm ghost" disabled={profile.analysis_status === 'running'} onClick={() => api.reanalyze().then(onChanged)}>
              Read it again
            </button>
          </section>

          {profile.analysis && (
            <>
              <CharacterSheet analysis={profile.analysis} game={game} />
              {!profile.analysis.path && (
                <section className="panel path-teaser">
                  <div>
                    <strong>Want to head somewhere new?</strong>
                    <p className="muted small" style={{ margin: '2px 0 0' }}>
                      Data, code, security, anything: JobQuest can map the road from where you are and lean your job search that way.
                    </p>
                  </div>
                  <button className="btn" onClick={() => setTab('path')}>
                    Choose your path
                  </button>
                </section>
              )}
              <details className="more">
                <summary>
                  Your avatar <Icon name="chevron" size={16} />
                </summary>
                <div className="emblems" style={{ padding: '8px 0' }}>
                  <button
                    type="button"
                    className={!avatar ? 'on' : ''}
                    title={`From your profile (${profile.analysis.sheet.character_class})`}
                    onClick={() => api.saveSettings({ avatar: '' }).then(onChanged)}
                  >
                    {classIcon(profile.analysis.sheet.character_class)}
                  </button>
                  {AVATARS.map((a) => (
                    <button
                      type="button"
                      key={a}
                      className={avatar === a ? 'on' : ''}
                      onClick={() => {
                        sfx.click()
                        api.saveSettings({ avatar: a }).then(onChanged)
                      }}
                    >
                      {a}
                    </button>
                  ))}
                </div>
              </details>
            </>
          )}
        </>
      )}

      {tab === 'prefs' && profile.preferences && (
        <PreferencesForm
          initial={profile.preferences}
          analysis={profile.analysis}
          submitLabel="Save preferences"
          onSubmit={async (p) => {
            await api.savePreferences(p)
            toast('Preferences saved', 'The next search uses them.')
            onChanged()
          }}
        />
      )}
    </div>
  )
}
