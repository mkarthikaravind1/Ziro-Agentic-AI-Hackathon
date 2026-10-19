import { useCallback, useEffect, useState } from 'react'
import { BadgeCheck, CheckCircle2, ClipboardCheck, FlaskConical, Search, ShieldCheck, UserRound, XCircle } from 'lucide-react'
import { api } from './api.js'
import { initials } from './format.js'
import { useTheme } from './theme.js'
import { ThemeSwitch } from './components/ui.jsx'
import ProfileTab from './tabs/ProfileTab.jsx'
import MatchesTab from './tabs/MatchesTab.jsx'
import ApproveTab from './tabs/ApproveTab.jsx'
import ResultsTab from './tabs/ResultsTab.jsx'
import TrustTab from './tabs/TrustTab.jsx'

const TABS = [
  { id: 'profile', label: 'Profile', icon: UserRound },
  { id: 'matches', label: 'Matches', icon: Search },
  { id: 'approve', label: 'Approve', icon: ClipboardCheck },
  { id: 'results', label: 'Results', icon: BadgeCheck },
  { id: 'trust', label: 'Trust', icon: FlaskConical },
]
const STORE_KEY = 'proofapply.profileId'

function readStored() {
  try { return localStorage.getItem(STORE_KEY) } catch { return null }
}
function writeStored(id) {
  try { id ? localStorage.setItem(STORE_KEY, id) : localStorage.removeItem(STORE_KEY) } catch { /* storage unavailable */ }
}

function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark"><ShieldCheck size={19} strokeWidth={2.4} aria-hidden="true" /></span>
      <div>ProofApply<small>Internships, with proof</small></div>
    </div>
  )
}

function Stepper({ progress, tab }) {
  return (
    <div className="stepper" aria-label="Progress">
      {TABS.filter((t) => t.id !== 'trust').map((t) => {
        const state = progress[t.id] ? 'done' : tab === t.id ? 'current' : ''
        return (
          <div key={t.id} className={`step ${state}`}>
            <div className="bar"><i /></div>
            <span>{t.label}</span>
          </div>
        )
      })}
    </div>
  )
}

export default function App() {
  const [profileId, setProfileId] = useState(readStored)
  const [profile, setProfile] = useState(null)
  const [tab, setTab] = useState('profile')
  const [jobs, setJobs] = useState([])
  const [badges, setBadges] = useState({})
  const [progress, setProgress] = useState({})
  const [toasts, setToasts] = useState([])
  const [version, setVersion] = useState(0)
  const [theme, setTheme] = useTheme()

  const toast = useCallback((text, tone = '') => {
    const id = Math.random()
    setToasts((t) => [...t, { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000)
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
    if (!profile?.confirmed) {
      setProgress({})
      setBadges({})
      return
    }
    Promise.all([api.questions(profile.profile_id, 'open'), api.approvals(profile.profile_id), api.report(profile.profile_id)])
      .then(([qs, aps, rep]) => {
        setBadges({
          matches: qs.filter((x) => x.question_key.startsWith('skill:')).length,
          approve: aps.filter((a) => a.status === 'pending' || a.status === 'blocked').length,
        })
        setProgress({
          profile: true,
          matches: rep.rows.length > 0,
          approve: aps.some((a) => a.status === 'approved'),
          results: rep.counts.applied > 0,
        })
      })
      .catch(() => {})
  }, [profile, version])

  const ctx = { profile, jobs, toast, refresh, go: setTab, version }
  const nav = (cls) => TABS.map((t, i) => (
    <button key={t.id} className={cls} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
      {cls === 'navbtn'
        ? <t.icon size={21} aria-hidden="true" />
        : <span className={`num ${progress[t.id] && tab !== t.id ? 'done' : ''}`}>
            {t.id === 'trust' ? <t.icon size={15} /> : progress[t.id] && tab !== t.id ? <CheckCircle2 size={15} /> : i + 1}
          </span>}
      <span>{t.label}</span>
      {badges[t.id] > 0 && <span className="count" aria-label={`${badges[t.id]} waiting`}>{badges[t.id]}</span>}
    </button>
  ))

  return (
    <div className="app">
      <aside className="sidebar">
        <Brand />
        <nav className="sidenav" role="tablist" aria-label="Steps">{nav('')}</nav>
        <div className="side-foot">
          {profile && (
            <div className="profile-mini">
              <span className="avatar">{initials(profile.data.name)}</span>
              <div className="who">
                <strong>{profile.data.name}</strong>
                {profile.confirmed ? `Profile v${profile.version} · ${profile.data.weekly_cap}/week` : 'Not confirmed yet'}
              </div>
            </div>
          )}
          <ThemeSwitch mode={theme} setMode={setTheme} />
        </div>
      </aside>

      <header className="mobilebar">
        <Brand />
        <ThemeSwitch mode={theme} setMode={setTheme} compact />
      </header>

      <main className="page">
        <Stepper progress={progress} tab={tab} />
        {tab === 'profile' && <ProfileTab {...ctx} onProfile={adoptProfile} />}
        {tab === 'matches' && <MatchesTab {...ctx} />}
        {tab === 'approve' && <ApproveTab {...ctx} />}
        {tab === 'results' && <ResultsTab {...ctx} />}
        {tab === 'trust' && <TrustTab {...ctx} />}
      </main>

      <nav className="bottomnav" role="tablist" aria-label="Sections">{nav('navbtn')}</nav>

      <div className="toast-area" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.tone}`}>
            {t.tone === 'bad' ? <XCircle size={18} /> : <CheckCircle2 size={18} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
