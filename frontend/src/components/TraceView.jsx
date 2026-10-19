import { CheckCircle2, Clock3, Download } from 'lucide-react'
import { boardName, clock, when } from '../format.js'
import { Pill, Tick } from './ui.jsx'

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

export default function TraceView({ data }) {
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
