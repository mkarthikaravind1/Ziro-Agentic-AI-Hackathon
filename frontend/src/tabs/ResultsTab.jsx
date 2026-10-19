import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import { Mark, Notice, Pill, Sheet, Spinner, boardName, when } from '../components/ui.jsx'

const TONE = { applied: 'ok', awaiting: 'wait', attention: 'bad', skipped: '' }
const STAT_LABEL = { applied: 'Applied & verified', awaiting: 'Waiting for you', attention: 'Needs attention', skipped: 'Skipped' }

function Row({ row, onTrace, onAction, busy }) {
  const otp = row.status.startsWith('Waiting for you: enter the OTP')
  const recheck = row.bucket === 'attention' && row.action_id
  return (
    <article className={`card accent-${TONE[row.bucket] || 'bad'}`} style={row.bucket === 'skipped' ? { borderLeftColor: 'var(--line)' } : undefined}>
      <div className="card-head">
        <div>
          <div className="card-title">{row.title}</div>
          <div className="card-sub">{row.company} · {row.sources.map(boardName).join(' + ')}</div>
        </div>
        <Pill tone={TONE[row.bucket]}>{row.status}</Pill>
      </div>
      {row.receipt_id && <p>Receipt <strong className="mono">{row.receipt_id}</strong></p>}
      <p className="small">{row.reason}</p>
      <div className="row">
        <button className="btn ghost" onClick={() => onTrace(row)}>Show full trace</button>
        {otp && <button className="btn" disabled={busy} onClick={() => onAction(row, 'reconcile')}>I’ve entered the code</button>}
        {recheck && <button className="btn" disabled={busy} onClick={() => onAction(row, row.status.startsWith('Submitted') ? 'verify' : 'reconcile')}>Check again</button>}
      </div>
    </article>
  )
}

function Trace({ data }) {
  const { job, decisions, drafts, approvals, action, verifications, timeline } = data
  const decision = decisions.at(-1)
  const approval = approvals.at(-1)
  const verification = verifications.at(-1)
  const download = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const a = Object.assign(document.createElement('a'), { href: url, download: `proofapply-trace-${job.job_id}.json` })
    a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <>
      <p className="small muted">Profile {data.profile.profile_id} v{data.profile.version} · CV sha256 {data.profile.cv_sha256.slice(0, 12)}…</p>

      <h3>1 · Where the posting came from</h3>
      {job.postings.map((p) => (
        <div key={p.posting_id} className="small" style={{ margin: '4px 0' }}>
          <Pill tone="info">{boardName(p.posting_id)}</Pill> <a href={p.url} target="_blank" rel="noreferrer">{p.url}</a>
          <div className="muted">read {when(p.retrieved_at)} · {p.role}{p.role === 'duplicate' ? ' (merged, not applied separately)' : ''}</div>
        </div>
      ))}
      {job.postings.length > 1 && <div className="quote">{job.postings[0].reason}</div>}

      {decision && (
        <>
          <h3>2 · Decision</h3>
          <p><Pill tone={decision.outcome === 'matched' ? 'ok' : decision.outcome === 'uncertain' ? 'wait' : 'bad'}>{decision.outcome}</Pill> {decision.reason}</p>
          <ul className="checks">
            {decision.evidence.checks.map((c) => <li key={c.check}><Mark ok={c.passed} /><div>{c.check}</div></li>)}
          </ul>
        </>
      )}

      {drafts.at(-1) && (
        <>
          <h3>3 · Cover note and Truth Firewall</h3>
          <p className="small">
            {drafts.at(-1).generated_by} · firewall <strong>{drafts.at(-1).firewall.final.passed ? 'passed' : 'failed'}</strong>
            {' '}· {drafts.at(-1).firewall.removed_sentences.length} sentence(s) removed · skills cited: {drafts.at(-1).citations.map((c) => c.skill).join(', ')}
          </p>
        </>
      )}

      {approval && (
        <>
          <h3>4 · Approval</h3>
          <dl className="kv">
            <dt>Status</dt><dd>{approval.status} {approval.decided_at && `· ${when(approval.decided_at)}`}</dd>
            <dt>Destination</dt><dd className="mono">{approval.destination}</dd>
            <dt>Fingerprint</dt><dd className="mono">{approval.payload_hash}</dd>
          </dl>
        </>
      )}

      {action && (
        <>
          <h3>5 · Submission</h3>
          <dl className="kv">
            <dt>State</dt><dd>{action.state} · {action.attempts} attempt(s)</dd>
            <dt>Idempotency key</dt><dd className="mono">{action.idempotency_key}</dd>
            {action.board_application_id && <><dt>Board application</dt><dd className="mono">{action.board_application_id}</dd></>}
          </dl>
          <ul className="checks">
            {(action.detail.log || []).map((e, i) => (
              <li key={i}><span className="muted">•</span><div><strong>{e.event}</strong>{e.result && ` → ${e.result}`}{e.reason && ` — ${e.reason}`} <span className="small muted">{when(e.at)}</span></div></li>
            ))}
          </ul>
        </>
      )}

      {verification && (
        <>
          <h3>6 · Independent verification</h3>
          <p><Pill tone={verification.state === 'verified' ? 'ok' : verification.state === 'failed' ? 'bad' : 'wait'}>{verification.state}</Pill>
            {verification.receipt_id && <> <strong className="mono">{verification.receipt_id}</strong></>} {verification.method && `via ${verification.method.replaceAll('_', ' ')}`}</p>
          <p className="small">{verification.evidence.reason}</p>
          {verification.evidence.inbox?.subject && <div className="quote">Email: “{verification.evidence.inbox.subject}” · {when(verification.evidence.inbox.sent_at)}</div>}
        </>
      )}

      <h3>Timeline ({timeline.length} events)</h3>
      <ol className="timeline">
        {timeline.map((e, i) => (
          <li key={i}><span className="when">{when(e.at)}</span> <strong>{e.kind}</strong> <span className="muted small">{e.entity} {e.entity_id}</span></li>
        ))}
      </ol>
      <button className="btn block" style={{ marginTop: 12 }} onClick={download}>Download trace (JSON)</button>
    </>
  )
}

export default function ResultsTab({ profile, toast, refresh, go, version }) {
  const [report, setReport] = useState(null)
  const [trace, setTrace] = useState(null)
  const [busy, setBusy] = useState('')

  const pid = profile?.confirmed ? profile.profile_id : null
  const load = useCallback(async () => { if (pid) setReport(await api.report(pid)) }, [pid])
  useEffect(() => { load().catch(() => {}) }, [load, version])

  if (!pid) return <div className="empty">Confirm your profile first.</div>
  if (!report) return <div className="card"><Spinner label="Loading results…" /></div>

  const openTrace = async (row) => {
    setTrace({ row, data: null })
    try {
      setTrace({ row, data: await api.trace(row.job_id, pid) })
    } catch (e) {
      setTrace(null)
      toast(e.message, 'bad')
    }
  }

  const onAction = async (row, kind) => {
    setBusy(row.job_id)
    try {
      const r = kind === 'verify' ? await api.verifyAction(row.action_id) : await api.reconcile(row.action_id)
      if (kind === 'reconcile' && r.state === 'submitted') await api.verifyAction(row.action_id)
      toast(r.message || r.reason || `Now ${r.state}`)
    } catch (e) {
      toast(e.messages?.join('; ') || String(e), 'bad')
    } finally {
      setBusy('')
      refresh()
    }
  }

  const verifyAll = async () => {
    setBusy('all')
    try {
      const vs = await api.verifyAll(pid)
      toast(`${vs.filter((v) => v.state === 'verified').length} of ${vs.length} submitted applications verified.`)
    } catch (e) {
      toast(e.message, 'bad')
    } finally {
      setBusy('')
      refresh()
    }
  }

  const buckets = ['applied', 'awaiting', 'attention', 'skipped']
  return (
    <section>
      <h2>Results</h2>
      <p className="lead">“Applied” only appears after the board’s receipt is checked separately from sending. Failed and pending items stay visible.</p>
      <div className="stats">
        {buckets.map((b) => <div key={b} className="stat"><b>{report.counts[b]}</b><span>{STAT_LABEL[b]}</span></div>)}
      </div>
      <div className="row small muted">
        Weekly cap: {report.cap_used} of {report.weekly_cap} used
        <span className="spacer" />
        <button className="btn" disabled={!!busy} onClick={verifyAll}>Re-check receipts</button>
      </div>
      {busy === 'all' && <Spinner label="Checking receipts with the board…" />}
      {report.counts.awaiting > 0 && (
        <Notice tone="wait">Some items wait for you. <button className="btn ghost" onClick={() => go('approve')}>Open approvals</button></Notice>
      )}
      {buckets.map((b) => {
        const rows = report.rows.filter((r) => r.bucket === b)
        if (!rows.length) return null
        const list = rows.map((r) => <Row key={r.job_id} row={r} onTrace={openTrace} onAction={onAction} busy={!!busy} />)
        return b === 'skipped'
          ? <details key={b} style={{ marginTop: 16 }}><summary>{report.titles[b]} ({rows.length})</summary>{list}</details>
          : <div key={b}><h3>{report.titles[b]} ({rows.length})</h3>{list}</div>
      })}
      {trace && (
        <Sheet title={`Trace · ${trace.row.title}`} onClose={() => setTrace(null)}>
          {trace.data ? <Trace data={trace.data} /> : <Spinner label="Loading trace…" />}
        </Sheet>
      )}
    </section>
  )
}
