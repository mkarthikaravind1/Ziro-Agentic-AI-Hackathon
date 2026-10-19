import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import QuestionCard from '../components/QuestionCard.jsx'
import { Mark, Notice, Pill, Spinner, boardName, inr, when } from '../components/ui.jsx'

const SKILL_STATUS = {
  supported: ['ok', 'In your CV'],
  student_confirmed: ['ok', 'You confirmed'],
  student_declined: ['bad', 'You said no'],
  possible: ['wait', 'Possibly — needs you'],
  missing: ['bad', 'Not in your CV'],
}

function display(v) {
  if (Array.isArray(v)) return v.join(', ')
  if (typeof v === 'boolean') return v ? 'yes' : 'no'
  return v ?? '—'
}

function Evidence({ decision }) {
  const ev = decision.evidence
  return (
    <details style={{ marginTop: 8 }}>
      <summary>Why? Show the evidence</summary>
      <ul className="checks">
        {ev.checks.map((c) => (
          <li key={c.check}>
            <Mark ok={c.passed} />
            <div>
              <strong>{c.check}</strong>: {display(c.actual.value)} <span className="muted">(needs {display(c.expected)})</span>
              <div className="small muted">
                from <a href={c.actual.source_url} target="_blank" rel="noreferrer">{c.actual.source_url?.replace(/^https?:\/\//, '')}</a>
                {' '}· read {when(c.actual.retrieved_at)}
              </div>
            </div>
          </li>
        ))}
      </ul>
      {ev.skills.length > 0 && <div className="small muted" style={{ marginTop: 8 }}>Required skills</div>}
      <ul className="checks">
        {ev.skills.map((s) => {
          const [tone, label] = SKILL_STATUS[s.status] || ['', s.status]
          return (
            <li key={s.skill}>
              <Mark ok={tone === 'ok' ? true : tone === 'bad' ? false : undefined} />
              <div>
                <strong>{s.skill}</strong> <Pill tone={tone}>{label}</Pill>
                {s.quote && <div className="quote">“{s.quote}”</div>}
                {s.explanation && <div className="small muted">{s.explanation}</div>}
              </div>
            </li>
          )
        })}
      </ul>
      <div className="small muted">Decided by {decision.decided_by} · {decision.decision_id}</div>
    </details>
  )
}

function JobCard({ decision, job, row, tone, onPrepare, busy }) {
  if (!job) return null
  const merged = job.sources.length > 1
  return (
    <article className={`card accent-${tone}`}>
      <div className="card-head">
        <div>
          <div className="card-title">{job.title}</div>
          <div className="card-sub">
            {job.company} · {job.location}{job.work_mode && job.work_mode !== job.location ? ` (${job.work_mode})` : ''} · {inr(job.stipend_monthly)}/mo
          </div>
        </div>
        {row && row.bucket !== 'skipped' && row.status !== 'Ready for review' && <Pill tone={row.bucket === 'applied' ? 'ok' : 'wait'}>{row.status}</Pill>}
      </div>
      <div className="row small" style={{ marginTop: 6 }}>
        {job.sources.map((s) => <Pill key={s} tone="info">{boardName(s)}</Pill>)}
        {merged && <span className="muted">Posted on {job.sources.length} boards — counted once</span>}
      </div>
      <p>{decision.reason}</p>
      <Evidence decision={decision} />
      {onPrepare && row?.status === 'Ready for review' && (
        <button className="btn primary" style={{ marginTop: 8 }} disabled={busy} onClick={() => onPrepare(decision.job_id)}>
          Prepare application
        </button>
      )}
    </article>
  )
}

export default function MatchesTab({ profile, jobs, toast, refresh, go, version }) {
  const [decisions, setDecisions] = useState([])
  const [questions, setQuestions] = useState([])
  const [rows, setRows] = useState({})
  const [step, setStep] = useState('')
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const pid = profile?.confirmed ? profile.profile_id : null
  const load = useCallback(async () => {
    if (!pid) return
    const [ds, qs, rep] = await Promise.all([api.decisions(pid), api.questions(pid, 'open'), api.report(pid)])
    setDecisions(ds)
    setQuestions(qs.filter((q) => q.question_key.startsWith('skill:')))
    setRows(Object.fromEntries(rep.rows.map((r) => [r.job_id, r])))
  }, [pid])
  useEffect(() => { load().catch(() => {}) }, [load, version])

  if (!pid) {
    return <div className="empty">Confirm your profile first. <button className="btn ghost" onClick={() => go('profile')}>Go to profile</button></div>
  }

  const run = async () => {
    setError(null)
    setSummary(null)
    try {
      setStep('Reading InternHub and CampusCareers…')
      const r = await api.retrieve()
      setStep('Checking every posting against your confirmed profile…')
      const m = await api.match(pid)
      setSummary({ r, m })
      refresh()
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setStep('')
    }
  }

  const prepare = async (jobId) => {
    setBusy(true)
    try {
      const ap = await api.prepare(pid, jobId)
      toast(ap.status === 'blocked' ? 'Prepared, but the form asks something only you can answer.' : 'Application prepared. Review it before anything is sent.')
      refresh()
      go('approve')
    } catch (e) {
      toast(e.messages?.join('; ') || String(e), 'bad')
    } finally {
      setBusy(false)
    }
  }

  const byJob = Object.fromEntries(jobs.map((j) => [j.job_id, j]))
  const group = (o) => decisions.filter((d) => d.outcome === o).sort((a, b) => (b.evidence.score ?? 0) - (a.evidence.score ?? 0))
  const matched = group('matched'), uncertain = group('uncertain'), skipped = group('skipped')

  return (
    <section>
      <h2>Matches</h2>
      <p className="lead">The agent reads both boards, removes duplicate postings, and checks each one against your profile. Every decision keeps its evidence.</p>
      <button className="btn primary block" onClick={run} disabled={!!step}>
        {decisions.length ? 'Search again' : 'Find internships'}
      </button>
      {step && <div className="card"><Spinner label={step} /></div>}
      <Notice tone="bad">{error}</Notice>
      {summary && (
        <div className="card">
          <ul className="progress">
            <li><Mark ok /> Read {summary.r.postings_read} postings from {summary.r.sources.length} boards</li>
            <li><Mark ok /> {summary.r.unique_jobs} unique roles ({summary.r.duplicates.length} cross-posting merged)</li>
            <li><Mark ok /> {summary.m.counts.matched} fit · {summary.m.counts.uncertain} need your answer · {summary.m.counts.skipped} skipped</li>
          </ul>
          <Notice tone="info">{summary.m.cap_note}</Notice>
        </div>
      )}

      {questions.length > 0 && <h3>Needs your answer</h3>}
      {questions.map((q) => <QuestionCard key={q.question_id} question={q} toast={toast} onAnswered={() => { refresh(); load() }} />)}

      {matched.length > 0 && <h3>Strong matches ({matched.length})</h3>}
      {matched.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} row={rows[d.job_id]} tone="ok" onPrepare={prepare} busy={busy} />)}

      {uncertain.length > 0 && <h3>Not sure yet ({uncertain.length})</h3>}
      {uncertain.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} row={rows[d.job_id]} tone="wait" />)}

      {skipped.length > 0 && (
        <details style={{ marginTop: 16 }}>
          <summary>Skipped ({skipped.length}) — with reasons</summary>
          {skipped.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} tone="bad" />)}
        </details>
      )}
      {!decisions.length && !step && <div className="empty">No search yet. Tap “Find internships”.</div>}
    </section>
  )
}
