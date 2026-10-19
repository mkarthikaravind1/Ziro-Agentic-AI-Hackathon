import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, BadgeCheck, CheckCircle2, Clock3, Download, FileSearch, Hourglass, RefreshCw, Route, SkipForward, Stamp } from 'lucide-react'
import { api } from '../api.js'
import { boardName, clock, when } from '../format.js'
import { Empty, Notice, PageHead, Pill, Sheet, Skeleton, Spinner, Tick } from '../components/ui.jsx'

const TONE = { applied: 'ok', awaiting: 'wait', attention: 'bad', skipped: '' }
const STATS = [
  { id: 'applied', label: 'Applied and verified', icon: BadgeCheck, tone: 'ok' },
  { id: 'awaiting', label: 'Waiting for you', icon: Hourglass, tone: 'wait' },
  { id: 'attention', label: 'Needs attention', icon: AlertTriangle, tone: 'bad' },
  { id: 'skipped', label: 'Skipped', icon: SkipForward, tone: 'neutral' },
]

function Row({ row, onTrace, onAction, busy }) {
  const otp = row.status.startsWith('Waiting for you: enter the OTP')
  const recheck = row.bucket === 'attention' && row.action_id
  return (
    <article className={`card ${row.bucket === 'skipped' ? 'flat' : `accent-${TONE[row.bucket] || 'bad'}`}`}>
      <div className="card-head">
        <div style={{ minWidth: 0 }}>
          <div className="card-title">{row.title}</div>
          <div className="card-sub">{row.company} · {row.sources.map(boardName).join(' + ')}</div>
        </div>
        <Pill tone={TONE[row.bucket]}>{row.status}</Pill>
      </div>
      {row.receipt_id && (
        <div className="ticket">
          <span className="seal"><Stamp size={19} aria-hidden="true" /></span>
          <div style={{ minWidth: 0 }}>
            <small>Receipt verified</small>
            <div className="rcpt">{row.receipt_id}</div>
          </div>
        </div>
      )}
      <p className="small muted">{row.reason}</p>
      <div className="row">
        <button className="btn ghost" onClick={() => onTrace(row)}><Route size={16} aria-hidden="true" /> Full trace</button>
        {otp && <button className="btn soft" disabled={busy} onClick={() => onAction(row, 'reconcile')}>I’ve entered the code</button>}
        {recheck && (
          <button className="btn soft" disabled={busy} onClick={() => onAction(row, row.status.startsWith('Submitted') ? 'verify' : 'reconcile')}>
            <RefreshCw size={15} aria-hidden="true" /> Check again
          </button>
        )}
      </div>
    </article>
  )
}

function Step({ n, ok, title, children }) {
  return (
    <div className="trace-step">
      <span className={`dot ${ok ? 'ok' : ''}`}>{ok ? <CheckCircle2 size={17} /> : n}</span>
      <div style={{ minWidth: 0 }}>
        <h4>{title}</h4>
        {children}
      </div>
    </div>
  )
}

function Trace({ data }) {
  const { job, decisions, drafts, approvals, action, verifications, timeline } = data
  const decision = decisions.at(-1)
  const draft = drafts.at(-1)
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
      <p className="small muted">Profile <span className="mono">{data.profile.profile_id}</span> v{data.profile.version} · CV fingerprint <span className="mono">{data.profile.cv_sha256.slice(0, 12)}</span></p>

      <Step n={1} ok title="Where the posting came from">
        {job.postings.map((p) => (
          <div key={p.posting_id} className="small" style={{ margin: '4px 0' }}>
            <Pill tone="info">{boardName(p.posting_id)}</Pill> <a href={p.url} target="_blank" rel="noreferrer" className="mono">{p.url.replace(/^https?:\/\//, '')}</a>
            <div className="muted">read {when(p.retrieved_at)} · {p.role === 'duplicate' ? 'duplicate, merged and not applied separately' : 'primary'}</div>
          </div>
        ))}
        {job.postings.length > 1 && <div className="quote">{job.postings[0].reason}</div>}
      </Step>

      {decision && (
        <Step n={2} ok={decision.outcome === 'matched'} title="Decision">
          <p className="small"><Pill tone={decision.outcome === 'matched' ? 'ok' : decision.outcome === 'uncertain' ? 'wait' : 'bad'}>{decision.outcome}</Pill> {decision.reason}</p>
          <ul className="checks">{decision.evidence.checks.map((c) => <li key={c.check}><Tick ok={c.passed} /><div className="small">{c.check}</div></li>)}</ul>
        </Step>
      )}

      {draft && (
        <Step n={3} ok={draft.firewall.final.passed} title="Cover note and Truth Firewall">
          <p className="small">
            {draft.generated_by.replace('llm:', 'Drafted by ')} · firewall {draft.firewall.final.passed ? 'passed' : 'failed'}
            {' '}· {draft.firewall.removed_sentences.length} sentence(s) removed · cites {draft.citations.map((c) => c.skill).join(', ')}
          </p>
        </Step>
      )}

      {approval && (
        <Step n={4} ok={approval.status === 'approved'} title="Your approval">
          <dl className="kv small">
            <dt>Status</dt><dd>{approval.status}{approval.decided_at && ` · ${when(approval.decided_at)}`}</dd>
            <dt>Sent to</dt><dd className="mono">{approval.destination}</dd>
            <dt>Fingerprint</dt><dd className="mono">{approval.payload_hash}</dd>
          </dl>
        </Step>
      )}

      {action && (
        <Step n={5} ok={action.state === 'submitted'} title="Submission">
          <dl className="kv small">
            <dt>State</dt><dd>{action.state} · {action.attempts} attempt(s)</dd>
            <dt>Once-only key</dt><dd className="mono">{action.idempotency_key}</dd>
            {action.board_application_id && <><dt>Board ID</dt><dd className="mono">{action.board_application_id}</dd></>}
          </dl>
          <div className="row small">
            {(action.detail.log || []).map((e, i) => (
              <Pill key={i} tone={e.event.includes('timeout') ? 'wait' : e.event.includes('reconciled') || e.event.includes('submitted') ? 'ok' : ''}>
                {e.event.replace('action.', '').replace('history.checked', `history: ${e.result}`)}
              </Pill>
            ))}
          </div>
        </Step>
      )}

      {verification && (
        <Step n={6} ok={verification.state === 'verified'} title="Independent verification">
          <p className="small">
            <Pill tone={verification.state === 'verified' ? 'ok' : verification.state === 'failed' ? 'bad' : 'wait'}>{verification.state}</Pill>
            {verification.receipt_id && <> <strong className="mono">{verification.receipt_id}</strong></>}
            {verification.method && ` via ${verification.method.replaceAll('_', ' ')}`}
          </p>
          <p className="small muted">{verification.evidence.reason}</p>
          {verification.evidence.inbox?.subject && <div className="quote">Email: “{verification.evidence.inbox.subject}” · {when(verification.evidence.inbox.sent_at)}</div>}
        </Step>
      )}

      <h3><Clock3 size={15} /> Event log <span className="n">{timeline.length}</span></h3>
      <ol className="timeline">
        {timeline.map((e, i) => (
          <li key={i}><span className="when">{clock(e.at)}</span><span><strong>{e.kind}</strong> <span className="muted small">{e.entity_id}</span></span></li>
        ))}
      </ol>
      <button className="btn block" style={{ marginTop: 14 }} onClick={download}><Download size={16} aria-hidden="true" /> Download trace (JSON)</button>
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

  if (!pid) return <Empty icon={BadgeCheck} title="Confirm your profile first" />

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
      toast(`${vs.filter((v) => v.state === 'verified').length} of ${vs.length} submitted applications verified`)
    } catch (e) {
      toast(e.message, 'bad')
    } finally {
      setBusy('')
      refresh()
    }
  }

  return (
    <section>
      <PageHead icon={BadgeCheck} tone="ok" title="Results" lead="“Applied” appears only after the board’s receipt is checked, separately from sending. Failed and pending items stay visible." />
      {!report ? <Skeleton cards={3} /> : (
        <>
          <div className="stats">
            {STATS.map(({ id, label, icon: Icon, tone }) => (
              <div key={id} className={`stat ${tone}`}>
                <span className="ico"><Icon size={17} aria-hidden="true" /></span>
                <b>{report.counts[id]}</b><span>{label}</span>
              </div>
            ))}
          </div>
          <div className="row small muted">
            <span>Weekly cap: <strong style={{ color: 'var(--ink)' }}>{report.cap_used} of {report.weekly_cap}</strong> used</span>
            <span className="spacer" />
            <button className="btn soft" disabled={!!busy} onClick={verifyAll}><RefreshCw size={15} aria-hidden="true" /> Re-check receipts</button>
          </div>
          {busy === 'all' && <Spinner label="Checking receipts with the board…" />}
          {report.counts.awaiting > 0 && (
            <Notice tone="wait">{report.counts.awaiting} item{report.counts.awaiting > 1 ? 's wait' : ' waits'} for you. <button className="btn ghost" onClick={() => go('approve')}>Open approvals</button></Notice>
          )}
          {['applied', 'awaiting', 'attention', 'skipped'].map((b) => {
            const rows = report.rows.filter((r) => r.bucket === b)
            if (!rows.length) return null
            const list = rows.map((r) => <Row key={r.job_id} row={r} onTrace={openTrace} onAction={onAction} busy={!!busy} />)
            return b === 'skipped'
              ? <details key={b} style={{ marginTop: 22 }}><summary>{report.titles[b]} ({rows.length})</summary>{list}</details>
              : <div key={b}><h3>{report.titles[b]} <span className="n">{rows.length}</span></h3>{list}</div>
          })}
          {report.rows.length === 0 && <Empty icon={FileSearch} title="No results yet"><p>Find matches and approve an application first.</p></Empty>}
        </>
      )}
      {trace && (
        <Sheet title={trace.row.title} onClose={() => setTrace(null)}>
          {trace.data ? <Trace data={trace.data} /> : <Skeleton cards={2} />}
        </Sheet>
      )}
    </section>
  )
}
