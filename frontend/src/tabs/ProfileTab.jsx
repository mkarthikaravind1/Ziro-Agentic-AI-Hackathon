import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { Notice, Pill, Spinner, inr } from '../components/ui.jsx'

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

export default function ProfileTab({ profile, onProfile, toast, refresh, go }) {
  const [busy, setBusy] = useState('')
  const [errors, setErrors] = useState([])
  const [editing, setEditing] = useState(false)
  const fileRef = useRef(null)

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
        <h2>Start with your CV</h2>
        <p className="lead">ProofApply reads your CV and only ever uses skills it can quote from it. You confirm everything before it is used.</p>
        <div className="card stack">
          <input ref={fileRef} type="file" accept="application/pdf" className="sr-only" id="cv-file"
            onChange={(e) => e.target.files[0] && start(() => api.uploadCv(e.target.files[0]), 'Reading your CV…')} />
          <button className="btn primary block" disabled={!!busy} onClick={() => fileRef.current.click()}>Upload CV (PDF)</button>
          <button className="btn block" disabled={!!busy}
            onClick={() => start(api.demoProfile, 'Loading the demo CV…')}>Use the demo CV (synthetic student)</button>
          {busy && <Spinner label={busy} />}
          <Notice tone="bad" items={errors} />
          <p className="small muted">Demo data only. The demo CV belongs to a fictional student, Ananya Rao.</p>
        </div>
      </section>
    )
  }

  if (profile.confirmed && !editing) {
    const d = profile.data
    return (
      <section>
        <h2>Your profile <Pill tone="ok">Confirmed · v{profile.version}</Pill></h2>
        <div className="card">
          <dl className="kv">
            <dt>Name</dt><dd>{d.name}</dd>
            <dt>Email</dt><dd>{d.email}</dd>
            <dt>CV</dt><dd><a href={d.cv_url} target="_blank" rel="noreferrer">{d.cv_filename}</a></dd>
            <dt>Locations</dt><dd>{d.locations.join(', ')}</dd>
            <dt>Stipend floor</dt><dd>{inr(d.stipend_floor)} / month</dd>
            <dt>Weekly cap</dt><dd>{d.weekly_cap} applications</dd>
            <dt>Profile ID</dt><dd className="mono">{profile.profile_id}</dd>
          </dl>
          <div className="row" style={{ marginTop: 6 }}>
            {d.skills.map((s) => <Pill key={s}>{s}</Pill>)}
          </div>
          {Object.keys(profile.answers).length > 0 && (
            <details style={{ marginTop: 8 }}>
              <summary>Answers you gave the agent ({Object.keys(profile.answers).length})</summary>
              <dl className="kv">
                {Object.entries(profile.answers).map(([k, a]) => [
                  <dt key={k + 'k'}>{k.replace(/^(skill|form):/, '')}</dt>, <dd key={k + 'v'}>{a.answer}</dd>,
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

  return <ConfirmForm profile={profile} onProfile={onProfile} toast={toast} refresh={refresh}
    done={() => { setEditing(false); go('matches') }} />
}

function ConfirmForm({ profile, onProfile, toast, refresh, done }) {
  const [form, setForm] = useState(() => formFromProfile(profile))
  const [city, setCity] = useState('')
  const [errors, setErrors] = useState([])
  const [saving, setSaving] = useState(false)
  useEffect(() => setForm(formFromProfile(profile)), [profile])

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }))
  const toggle = (k, v) => set(k, form[k].includes(v) ? form[k].filter((x) => x !== v) : [...form[k], v])
  const cvSkills = profile.cv_facts.filter((f) => f.kind === 'skill' && f.source === 'cv')
  const cities = [...new Set([...CITY_SUGGESTIONS, ...form.locations])]

  const submit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setErrors([])
    try {
      const p = await api.confirmProfile(profile.profile_id, {
        name: form.name, email: form.email, phone: form.phone, cv_url: form.cv_url,
        skills: form.skills.filter((s) => cvSkills.some((f) => f.value === s)),
        extra_skills: form.extra.split(',').map((s) => s.trim()).filter(Boolean),
        locations: form.locations,
        stipend_floor: form.stipend_floor === '' ? null : Number(form.stipend_floor),
        weekly_cap: Number(form.weekly_cap),
      })
      onProfile(p)
      refresh()
      toast(`Profile confirmed (version ${p.version}).`)
      done()
    } catch (err) {
      setErrors(err.messages || [String(err)])
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <h2>Check what we read from your CV</h2>
      <p className="lead">Only skills you keep selected here are used in matching and cover notes. Tap “Where is this from?” to see each quote.</p>

      <div className="card stack">
        <div className="grid-2">
          <label className="field">Name<input value={form.name} onChange={(e) => set('name', e.target.value)} /></label>
          <label className="field">Email<input type="email" value={form.email} onChange={(e) => set('email', e.target.value)} /></label>
          <label className="field">Phone<input value={form.phone} onChange={(e) => set('phone', e.target.value)} /></label>
          <label className="field">Link to your approved CV<input type="url" value={form.cv_url}
            placeholder="https://…" onChange={(e) => set('cv_url', e.target.value)} /></label>
        </div>
      </div>

      <h3>Skills found in your CV ({form.skills.filter((s) => cvSkills.some((f) => f.value === s)).length}/{cvSkills.length})</h3>
      <div className="card">
        <div className="row">
          {cvSkills.map((f) => (
            <button type="button" key={f.fact_id} className="chip" aria-pressed={form.skills.includes(f.value)}
              onClick={() => toggle('skills', f.value)}>{f.value}</button>
          ))}
        </div>
        <details style={{ marginTop: 10 }}>
          <summary>Where is this from?</summary>
          {cvSkills.map((f) => (
            <div key={f.fact_id} className="small" style={{ margin: '6px 0' }}>
              <strong>{f.value}</strong> <span className="muted">· {f.section.toLowerCase()}</span>
              <div className="quote">“{f.quote}”</div>
            </div>
          ))}
        </details>
        <label className="field" style={{ marginTop: 10 }}>
          Skills you have that are not in your CV (comma separated; marked as declared by you)
          <input value={form.extra} placeholder="e.g. Terraform" onChange={(e) => set('extra', e.target.value)} />
        </label>
      </div>

      <h3>Where and how much</h3>
      <div className="card stack">
        <div className="row">
          {cities.map((c) => (
            <button type="button" key={c} className="chip" aria-pressed={form.locations.includes(c)}
              onClick={() => toggle('locations', c)}>{c}</button>
          ))}
        </div>
        <div className="row">
          <input aria-label="Add a city" placeholder="Add a city" value={city} onChange={(e) => setCity(e.target.value)}
            style={{ flex: 1, minWidth: 0, border: '1px solid var(--line)', borderRadius: 10, padding: '8px 10px', background: 'var(--surface)' }} />
          <button type="button" className="btn" disabled={!city.trim()}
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

      <Notice tone="bad" title={errors.length ? 'Please fix these:' : null} items={errors} />
      <button className="btn primary block" disabled={saving} type="submit">
        {saving ? 'Saving…' : 'Confirm profile'}
      </button>
    </form>
  )
}
