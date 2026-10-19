import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { Icons } from './components/ui.jsx'
import ProfileTab from './tabs/ProfileTab.jsx'
import MatchesTab from './tabs/MatchesTab.jsx'
import ApproveTab from './tabs/ApproveTab.jsx'
import ResultsTab from './tabs/ResultsTab.jsx'

const TABS = [
  { id: 'profile', label: 'Profile', icon: Icons.profile },
  { id: 'matches', label: 'Matches', icon: Icons.search },
  { id: 'approve', label: 'Approve', icon: Icons.approve },
  { id: 'results', label: 'Results', icon: Icons.results },
]
const STORE_KEY = 'proofapply.profileId'

function readStored() {
  try { return localStorage.getItem(STORE_KEY) } catch { return null }
}
function writeStored(id) {
  try { id ? localStorage.setItem(STORE_KEY, id) : localStorage.removeItem(STORE_KEY) } catch { /* storage unavailable */ }
}

export default function App() {
  const [profileId, setProfileId] = useState(readStored)
  const [profile, setProfile] = useState(null)
  const [tab, setTab] = useState('profile')
  const [jobs, setJobs] = useState([])
  const [badges, setBadges] = useState({})
  const [toasts, setToasts] = useState([])
  const [version, setVersion] = useState(0)

  const toast = useCallback((text, tone = '') => {
    const id = Math.random()
    setToasts((t) => [...t, { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500)
  }, [])

  const refresh = useCallback(() => setVersion((v) => v + 1), [])

  const adoptProfile = useCallback((p) => {
    setProfile(p)
    setProfileId(p?.profile_id ?? null)
    writeStored(p?.profile_id)
  }, [])

  useEffect(() => {
    if (!profileId) return
    api.profile(profileId).then((p) => {
      setProfile(p)
      if (p.confirmed) setTab((t) => (t === 'profile' ? 'matches' : t))
    }).catch(() => adoptProfile(null))
  }, [profileId, adoptProfile])

  useEffect(() => {
    api.jobs().then(setJobs).catch(() => {})
    if (!profile?.confirmed) return
    Promise.all([api.questions(profile.profile_id, 'open'), api.approvals(profile.profile_id)])
      .then(([qs, aps]) => setBadges({
        matches: qs.filter((x) => x.question_key.startsWith('skill:')).length,
        approve: aps.filter((a) => a.status === 'pending' || a.status === 'blocked').length,
      }))
      .catch(() => {})
  }, [profile, version])

  const ctx = { profile, jobs, toast, refresh, go: setTab, version }

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" style={{ color: 'var(--brand-ink)' }}>{Icons.check}</span>
            ProofApply
          </div>
          {profile && (
            <div className="who">
              <strong>{profile.data.name}</strong>
              {profile.confirmed ? `Profile v${profile.version} · cap ${profile.data.weekly_cap}/week` : 'Profile not confirmed'}
            </div>
          )}
        </div>
      </header>
      <main className="shell">
        <p className="tagline">Shows its evidence. Asks before it acts. Proves what happened.</p>
        <nav className="tabs" role="tablist" aria-label="Sections">
          {TABS.map((t) => (
            <button key={t.id} className="tab" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
              {t.icon}
              <span>{t.label}</span>
              {badges[t.id] > 0 && <span className="count" aria-label={`${badges[t.id]} waiting`}>{badges[t.id]}</span>}
            </button>
          ))}
        </nav>
        {tab === 'profile' && <ProfileTab {...ctx} onProfile={adoptProfile} />}
        {tab === 'matches' && <MatchesTab {...ctx} />}
        {tab === 'approve' && <ApproveTab {...ctx} />}
        {tab === 'results' && <ResultsTab {...ctx} />}
      </main>
      <div className="toast-area" aria-live="polite">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.tone}`}>{t.text}</div>)}
      </div>
    </>
  )
}
