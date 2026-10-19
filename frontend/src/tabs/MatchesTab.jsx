import { useCallback, useEffect, useState } from 'react'
import { ArrowRight, Copy, Layers, MapPin, Search, SearchX, Sparkles, Wallet } from 'lucide-react'
import { api } from '../api.js'
import { boardName, inr, when } from '../format.js'
import QuestionCard from '../components/QuestionCard.jsx'
import { Empty, Notice, PageHead, Pill, Skeleton, Tick } from '../components/ui.jsx'

const SKILL_STATUS = {
  supported: ['ok', 'In your CV'],
  student_confirmed: ['ok', 'You confirmed'],
  student_declined: ['bad', 'You said no'],
  possible: ['wait', 'Possibly, needs you'],
  missing: ['bad', 'Not in your CV'],
}

function display(v) {
  if (Array.isArray(v)) return v.join(', ')
  if (typeof v === 'boolean') return v ? 'yes' : 'no'
  if (typeof v === 'number') return v.toLocaleString('en-IN')
  return v ?? '—'
}

function Evidence({ decision }) {
  const ev = decision.evidence
  return (
    <details style={{ marginTop: 6 }}>
      <summary>Why? See the evidence</summary>
      <ul className="checks">
        {ev.checks.map((c) => (
          <li key={c.check}>
            <Tick ok={c.passed} />
            <div>
              <strong style={{ textTransform: 'capitalize' }}>{c.check}</strong>: {display(c.actual.value)}{' '}
              <span className="muted">(needs {display(c.expected)})</span>
              <div className="small muted">
                <a href={c.actual.source_url} target="_blank" rel="noreferrer">{c.actual.source_url?.replace(/^https?:\/\//, '')}</a>
                {' '}· read {when(c.actual.retrieved_at)}
              </div>
            </div>
          </li>
        ))}
      </ul>
      {ev.skills.length > 0 && <div className="small muted" style={{ margin: '12px 0 4px', fontWeight: 700 }}>Required skills</div>}
      <ul className="checks">
        {ev.skills.map((s) => {
          const [tone, label] = SKILL_STATUS[s.status] || ['', s.status]
          return (
            <li key={s.skill}>
              <Tick ok={tone === 'ok' ? true : tone === 'bad' ? false : undefined} />
              <div>
                <strong>{s.skill}</strong> <Pill tone={tone}>{label}</Pill>
                {s.quote && <div className="quote">“{s.quote}”</div>}
                {s.explanation && <div className="small muted">{s.explanation}</div>}
              </div>
            </li>
          )
        })}
      </ul>
      <div className="small muted">Decided by {decision.decided_by} · <span className="mono">{decision.decision_id}</span></div>
    </details>
  )
}

function JobCard({ decision, job, row, tone, onPrepare, busy }) {
  if (!job) return null
  const merged = job.sources.length > 1
  const mode = job.work_mode && job.work_mode !== job.location ? ` · ${job.work_mode}` : ''
  const score = decision.evidence.score ?? 0
  const status = row && row.bucket !== 'skipped' && row.status !== 'Ready for review' ? row.status : null
  return (
    <article className={`card accent-${tone}`}>
      <div className="card-head">
        <div style={{ minWidth: 0 }}>
          <div className="card-title">{job.title}</div>
          <div className="card-sub">{job.company}</div>
        </div>
        {tone === 'ok' && <span className="fit" style={{ '--v': score }} title={`Fit score ${score} of 100`}><b>{score}</b></span>}
      </div>
      <div className="row small muted" style={{ marginTop: 8, gap: 14 }}>
        <span className="row" style={{ gap: 4 }}><MapPin size={14} />{job.location}{mode}</span>
        <span className="row" style={{ gap: 4 }}><Wallet size={14} />{inr(job.stipend_monthly)}/month</span>
      </div>
      <div className="row small" style={{ marginTop: 8 }}>
        {job.sources.map((s) => <Pill key={s} tone="info" icon={Layers}>{boardName(s)}</Pill>)}
        {merged && <Pill tone="brand" icon={Copy}>Posted twice, counted once</Pill>}
        {status && <Pill tone={row.bucket === 'applied' ? 'ok' : 'wait'}>{status}</Pill>}
      </div>
      <p style={{ marginTop: 10 }}>{decision.reason}</p>
      <Evidence decision={decision} />
      {onPrepare && row?.status === 'Ready for review' && (
        <button className="btn primary" style={{ marginTop: 10 }} disabled={busy} onClick={() => onPrepare(decision.job_id)}>
          Prepare application <ArrowRight size={16} aria-hidden="true" />
        </button>
      )}
    </article>
  )
}

export default function MatchesTab({ profile, jobs, toast, refresh, go, version }) {
  const [decisions, setDecisions] = useState(null)
  const [questions, setQuestions] = useState([])
  const [rows, setRows] = useState({})
  const [step, setStep] = useState(0)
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
  useEffect(() => { load().catch(() => setDecisions([])) }, [load, version])

  if (!pid) {
    return (
      <Empty icon={Search} title="Confirm your profile first">
        <p>Matching only uses a profile you have checked.</p>
        <button className="btn soft" onClick={() => go('profile')}>Go to profile</button>
      </Empty>
    )
  }

  const run = async () => {
    setError(null)
    setSummary(null)
    try {
      setStep(1)
      const r = await api.retrieve()
      setStep(2)
      const m = await api.match(pid)
      setSummary({ r, m })
      refresh()
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setStep(0)
    }
  }

  const prepare = async (jobId) => {
    setBusy(true)
    try {
      const ap = await api.prepare(pid, jobId)
      toast(ap.status === 'blocked' ? 'Prepared. The form asks something only you can answer.' : 'Application prepared. Review it before anything is sent.')
      refresh()
      go('approve')
    } catch (e) {
      toast(e.messages?.join('; ') || String(e), 'bad')
    } finally {
      setBusy(false)
    }
  }

  const byJob = Object.fromEntries(jobs.map((j) => [j.job_id, j]))
  const group = (o) => (decisions || []).filter((d) => d.outcome === o).sort((a, b) => (b.evidence.score ?? 0) - (a.evidence.score ?? 0))
  const matched = group('matched'), uncertain = group('uncertain'), skipped = group('skipped')

  return (
    <section>
      <PageHead icon={Search} title="Matches" lead="Reads both boards, merges duplicate postings, and checks each one against your profile. Every decision keeps its evidence." />
      <button className="btn primary lg block" onClick={run} disabled={!!step}>
        <Sparkles size={18} aria-hidden="true" /> {decisions?.length ? 'Search again' : 'Find internships'}
      </button>

      {(step > 0 || summary) && (
        <div className="card">
          <ul className="progress">
            <li>{step === 1 ? <span className="spinner" /> : <Tick ok />}
              {summary ? `Read ${summary.r.postings_read} postings from ${summary.r.sources.length} boards` : 'Reading InternHub and CampusCareers'}</li>
            {(step === 2 || summary) && <li>{step === 2 ? <span className="spinner" /> : <Tick ok />}
              {summary ? `${summary.r.unique_jobs} unique roles · ${summary.r.duplicates.length} cross-posting merged` : 'Checking every posting against your profile'}</li>}
            {summary && <li><Tick ok />{summary.m.counts.matched} fit · {summary.m.counts.uncertain} need your answer · {summary.m.counts.skipped} skipped</li>}
          </ul>
          {summary && <Notice tone="info">{summary.m.cap_note}</Notice>}
        </div>
      )}
      <Notice tone="bad">{error}</Notice>

      {decisions === null && <Skeleton cards={3} />}

      {questions.length > 0 && <h3>Needs your answer <span className="n">{questions.length}</span></h3>}
      {questions.map((q) => <QuestionCard key={q.question_id} question={q} toast={toast} onAnswered={() => { refresh(); load() }} />)}

      {matched.length > 0 && <h3>Strong matches <span className="n">{matched.length}</span></h3>}
      {matched.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} row={rows[d.job_id]} tone="ok" onPrepare={prepare} busy={busy} />)}

      {uncertain.length > 0 && <h3>Not sure yet <span className="n">{uncertain.length}</span></h3>}
      {uncertain.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} row={rows[d.job_id]} tone="wait" />)}

      {skipped.length > 0 && (
        <details style={{ marginTop: 22 }}>
          <summary>Skipped with reasons ({skipped.length})</summary>
          {skipped.map((d) => <JobCard key={d.decision_id} decision={d} job={byJob[d.job_id]} tone="bad" />)}
        </details>
      )}
      {decisions?.length === 0 && !step && (
        <Empty icon={SearchX} title="No search yet">
          <p>Run a search to see which internships genuinely fit.</p>
        </Empty>
      )}
    </section>
  )
}
