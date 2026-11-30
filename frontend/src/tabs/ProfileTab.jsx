import { useEffect, useRef, useState } from 'react'
import { FileUp, MapPin, Quote, ShieldCheck, Sparkles, UserRound, Wallet } from 'lucide-react'
import { api } from '../api.js'
import { inr, initials } from '../format.js'
import { Notice, PageHead, Pill, Spinner } from '../components/ui.jsx'

const CITY_SUGGESTIONS = ['Bengaluru', 'Hyderabad', 'Chennai', 'Mumbai', 'Pune', 'Delhi', 'Remote', 'Singapore']
const DEMO_DEFAULTS = {
  cv_url: 'https://example.com/cv/ananya-rao-demo.pdf',
  locations: ['Bengaluru', 'Hyderabad', 'Mumbai', 'Remote', 'Singapore'],
  stipend_floor: 15000,
  weekly_cap: 15,
}

function formFromProfile(p) {
  const d = p.data
  const demo = d.cv_filename === 'demo_cv.pdf' && !p.confirmed ? DEMO_DEFAULTS : {}
  return {
    name: d.name, email: d.email, phone: d.phone,
    cv_url: d.cv_url || demo.cv_url || '',
    skills: d.skills,
    extra: p.cv_facts.filter((f) => f.source === 'student').map((f) => f.value).join(', '),
    locations: d.locations.length ? d.locations : demo.locations || [],
    stipend_floor: d.stipend_floor ?? demo.stipend_floor ?? '',
    weekly_cap: d.weekly_cap ?? 15,
  }
}

const PROMISES = [
  { icon: Quote, title: 'Shows its evidence', text: 'Every skill and decision links back to a line in your CV or the posting.' },
  { icon: ShieldCheck, title: 'Asks before it acts', text: 'Nothing is sent until you approve the exact content.' },
  { icon: Sparkles, title: 'Proves what happened', text: '“Applied” only after the board’s receipt is checked.' },
]

export default function ProfileTab({ profile, onProfile, refresh, toast, go }) {
  const [busy, setBusy] = useState('')
  const [errors, setErrors] = useState([])
  const [editing, setEditing] = useState(false)
  const fileRef = useRef(null)
  const [demoOnly, setDemoOnly] = useState(false)
  useEffect(() => { api.config().then((c) => setDemoOnly(c.demo_only)).catch(() => {}) }, [])

  const start = async (load, label) => {
    setBusy(label)
    setErrors([])
    try {
      onProfile(await load())
      setEditing(true)
    } catch (e) {
      setErrors(e.messages || [String(e)])
    } finally {
      setBusy('')
    }
  }

  if (!profile) {
    return (
      <section>
        <div className="hero">
          <h2>Internship applications you can trust</h2>
          <p>Upload your CV once. ProofApply finds roles that really fit, writes honest cover notes and proves each application was received.</p>
        </div>
        <div className="promises">
          {PROMISES.map(({ icon: Icon, title, text }) => (
            <div key={title} className="promise">
              <span className="icon-badge" style={{ width: 34, height: 34, borderRadius: 11 }}><Icon size={17} aria-hidden="true" /></span>
              <div><b>{title}</b><span className="muted">{text}</span></div>
            </div>
          ))}
        </div>
        <div className="card stack">
          <input ref={fileRef} type="file" accept="application/pdf" className="sr-only" id="cv-file"
            onChange={(e) => e.target.files[0] && start(() => api.uploadCv(e.target.files[0]), 'Reading your CV…')} />
          {!demoOnly && (
            <button className="btn primary lg block" disabled={!!busy} onClick={() => fileRef.current.click()}>
              <FileUp size={18} aria-hidden="true" /> Upload your CV (PDF)
            </button>
          )}
          <button className={`btn lg block ${demoOnly ? 'primary' : ''}`} disabled={!!busy} onClick={() => start(api.demoProfile, 'Loading the demo CV…')}>
            <UserRound size={18} aria-hidden="true" /> Try the demo student
          </button>
          {busy && <Spinner label={busy} />}
          <Notice tone="bad" items={errors} />
          <p className="small muted" style={{ textAlign: 'center' }}>{demoOnly ? 'Public demo: CV upload is off. ' : ''}Demo data only. The demo CV belongs to a fictional student, Ananya Rao.</p>
        </div>
      </section>
    )
  }

  if (profile.confirmed && !editing) {
    const d = profile.data
    return (
      <section>
        <PageHead icon={UserRound} title="Your profile" lead="This confirmed version is what the agent uses for matching and cover notes.">
          <Pill tone="ok">v{profile.version} confirmed</Pill>
        </PageHead>
        <div className="card">
          <div className="row" style={{ gap: 12 }}>
            <span className="avatar" style={{ width: 52, height: 52, fontSize: 18, borderRadius: 16 }}>{initials(d.name)}</span>
            <div>
              <div className="card-title">{d.name}</div>
              <div className="card-sub">{d.email} · {d.phone}</div>
            </div>
          </div>
          <hr className="divider" />
          <dl className="kv">
            <dt><MapPin size={14} style={{ verticalAlign: -2 }} /> Locations</dt><dd>{d.locations.join(', ')}</dd>
            <dt><Wallet size={14} style={{ verticalAlign: -2 }} /> Stipend floor</dt><dd>{inr(d.stipend_floor)} per month</dd>
            <dt>Weekly cap</dt><dd>{d.weekly_cap} applications</dd>
            <dt>CV</dt><dd><a href={d.cv_url} target="_blank" rel="noreferrer">{d.cv_filename}</a></dd>
            <dt>Profile ID</dt><dd className="mono">{profile.profile_id}</dd>
          </dl>
          <div className="row" style={{ marginTop: 10 }}>
            {d.skills.map((s) => <Pill key={s} tone="brand">{s}</Pill>)}
          </div>
          {Object.keys(profile.answers).length > 0 && (
            <details style={{ marginTop: 10 }}>
              <summary>Answers you gave the agent ({Object.keys(profile.answers).length})</summary>
              <dl className="kv">
                {Object.entries(profile.answers).map(([k, a]) => [
                  <dt key={k + 'k'}>{k.replace(/^(skill|form):/, '').replace(/_/g, ' ')}</dt>, <dd key={k + 'v'}>{a.answer}</dd>,
                ])}
              </dl>
            </details>
          )}
        </div>
        <div className="row">
          <button className="btn primary" onClick={() => go('matches')}>Find internships</button>
          <button className="btn" onClick={() => setEditing(true)}>Edit profile</button>
          <button className="btn ghost" onClick={() => { onProfile(null); refresh() }}>Start over</button>
        </div>
      </section>
    )
  }

  return <ConfirmForm demoOnly={demoOnly} profile={profile} onProfile={onProfile} toast={toast} refresh={refresh}
    done={() => { setEditing(false); go('matches') }} />
}

function ConfirmForm({ demoOnly, profile, onProfile, toast, refresh, done }) {
  const [form, setForm] = useState(() => formFromProfile(profile))
  const [city, setCity] = useState('')
  const [errors, setErrors] = useState([])
  const [saving, setSaving] = useState(false)
  const [showQuote, setShowQuote] = useState(null)
  useEffect(() => setForm(formFromProfile(profile)), [profile])

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }))
  const toggle = (k, v) => set(k, form[k].includes(v) ? form[k].filter((x) => x !== v) : [...form[k], v])
  const cvSkills = profile.cv_facts.filter((f) => f.kind === 'skill' && f.source === 'cv')
  const cities = [...new Set([...CITY_SUGGESTIONS, ...form.locations])]
  const selected = form.skills.filter((s) => cvSkills.some((f) => f.value === s))
  const quoted = cvSkills.find((f) => f.value === showQuote)

  const submit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setErrors([])
    try {
      const p = await api.confirmProfile(profile.profile_id, {
        name: form.name, email: form.email, phone: form.phone, cv_url: form.cv_url,
        skills: selected,
        extra_skills: form.extra.split(',').map((s) => s.trim()).filter(Boolean),
        locations: form.locations,
        stipend_floor: form.stipend_floor === '' ? null : Number(form.stipend_floor),
        weekly_cap: Number(form.weekly_cap),
      })
      onProfile(p)
      refresh()
      toast(`Profile confirmed (version ${p.version})`)
      done()
    } catch (err) {
      setErrors(err.messages || [String(err)])
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <PageHead icon={FileUp} title="Check what we read" lead="Only skills you keep selected are used. Tapping a skill keeps or drops it and shows the CV line it came from." />

      <h3>About you</h3>
      {demoOnly && <p className="small muted">Public demo: these details are fixed to the fictional student.</p>}
      <div className="card">
        <div className="grid-2">
          <label className="field">Name<input readOnly={demoOnly} value={form.name} onChange={(e) => set('name', e.target.value)} /></label>
          <label className="field">Email<input readOnly={demoOnly} type="email" value={form.email} onChange={(e) => set('email', e.target.value)} /></label>
          <label className="field">Phone<input readOnly={demoOnly} value={form.phone} onChange={(e) => set('phone', e.target.value)} /></label>
          <label className="field">Link to your approved CV<input readOnly={demoOnly} type="url" value={form.cv_url}
            placeholder="https://drive.google.com/…" onChange={(e) => set('cv_url', e.target.value)} /></label>
        </div>
      </div>

      <h3>Skills found in your CV <span className="n">{selected.length}/{cvSkills.length}</span></h3>
      <div className="card">
        <div className="row">
          {cvSkills.map((f) => (
            <button type="button" key={f.fact_id} className="chip" aria-pressed={form.skills.includes(f.value)}
              onClick={() => { toggle('skills', f.value); setShowQuote(f.value) }}>{f.value}</button>
          ))}
        </div>
        {quoted
          ? <div className="quote"><strong>{quoted.value}</strong> · from your {quoted.section.toLowerCase()} section: “{quoted.quote}”</div>
          : <p className="small muted" style={{ marginTop: 10 }}>Every chip is backed by a quote from your CV.</p>}
        <label className="field" style={{ marginTop: 12 }}>
          Skills you have that are not in your CV (comma separated, marked as declared by you)
          <input value={form.extra} placeholder="Terraform, Figma" onChange={(e) => set('extra', e.target.value)} />
        </label>
      </div>

      <h3>Where and how much</h3>
      <div className="card stack">
        <div className="row">
          {cities.map((c) => (
            <button type="button" key={c} className="chip" aria-pressed={form.locations.includes(c)}
              onClick={() => toggle('locations', c)}><MapPin size={13} aria-hidden="true" />{c}</button>
          ))}
        </div>
        <div className="row">
          <input className="input" aria-label="Add a city" placeholder="Add another city" value={city}
            onChange={(e) => setCity(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
          <button type="button" className="btn soft" disabled={!city.trim()}
            onClick={() => { set('locations', [...new Set([...form.locations, city.trim()])]); setCity('') }}>Add</button>
        </div>
        <div className="grid-2">
          <label className="field">Minimum stipend (₹ per month)
            <input type="number" min="0" step="500" value={form.stipend_floor} onChange={(e) => set('stipend_floor', e.target.value)} />
          </label>
          <label className="field">Most applications per week
            <input type="number" min="1" max="50" value={form.weekly_cap} onChange={(e) => set('weekly_cap', e.target.value)} />
          </label>
        </div>
      </div>

      <Notice tone="bad" title={errors.length ? 'Fix these to continue' : null} items={errors} />
      <button className="btn primary lg block" disabled={saving} type="submit" style={{ marginTop: 8 }}>
        {saving ? 'Saving…' : 'Confirm profile'}
      </button>
    </form>
  )
}
