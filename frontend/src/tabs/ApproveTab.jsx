import { Fragment, useCallback, useEffect, useState } from 'react'
import { ClipboardCheck, Fingerprint, Inbox, PenLine, Send, ShieldCheck, ShieldAlert, Trash2 } from 'lucide-react'
import { api } from '../api.js'
import QuestionCard from '../components/QuestionCard.jsx'
import { Empty, Notice, PageHead, Pill, Skeleton, Spinner, Tick } from '../components/ui.jsx'

const COVER_FIELDS = ['cover_note', 'cover_letter', 'message', 'why_hire']
const humanize = (k) => ({ full_name: 'Full name', cv_url: 'CV link', work_auth_sg: 'Work authorisation (Singapore)' }[k]
  || k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()))

async function sendApproval(ap) {
  if (ap.status === 'pending') await api.approve(ap.approval_id, ap.payload_hash)
  const result = await api.execute(ap.approval_id)
  if (result.state === 'submitted') {
    const v = await api.verifyAction(result.action_id).catch((e) => ({ state: 'pending', reason: e.message }))
    return { ...result, verification: v }
  }
  return result
}

function describe(result) {
  const v = result.verification
  if (v?.state === 'verified') return ['ok', `Applied and verified. Receipt ${v.receipt_id} (${v.method.replaceAll('_', ' ')}).`]
  if (result.state === 'submitted') return ['wait', `Submitted. Verification: ${v?.state}. ${v?.reason}`]
  if (result.state === 'action_required') return ['wait', result.message]
  if (result.outcome === 'already_done') return ['info', result.message]
  return ['bad', result.message]
}

function HighlightedNote({ text, citations }) {
  const [open, setOpen] = useState(null)
  if (!citations?.length) return <div className="note">{text}</div>
  const names = citations.map((c) => c.skill).sort((a, b) => b.length - a.length)
  const re = new RegExp(`(?<![A-Za-z0-9])(${names.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})(?![A-Za-z0-9])`, 'gi')
  const parts = text.split(re)
  const cite = open && citations.find((c) => c.skill.toLowerCase() === open.toLowerCase())
  return (
    <>
      <div className="note">
        {parts.map((p, i) => (i % 2 === 1
          ? <mark key={i} role="button" tabIndex={0} onClick={() => setOpen(p)} onKeyDown={(e) => e.key === 'Enter' && setOpen(p)}>{p}</mark>
          : <Fragment key={i}>{p}</Fragment>))}
      </div>
      {cite
        ? <div className="quote"><strong>{cite.skill}</strong> · {cite.source === 'cv' ? 'from your CV' : 'confirmed by you'}: “{cite.quote}”</div>
        : <div className="small muted" style={{ marginTop: 6 }}>Highlighted skills are backed by your CV. Tap one to see the line.</div>}
    </>
  )
}

function FirewallPanel({ draft, edited }) {
  if (edited) {
    const bad = edited.unsupported || []
    return (
      <Notice tone={bad.length ? 'wait' : 'ok'} title={bad.length ? 'You edited the note' : 'Your edit passes the Truth Firewall'}>
        {bad.length > 0 && <p>It now mentions {bad.join(', ')}, which your CV doesn’t show. It will be sent as you wrote it.</p>}
      </Notice>
    )
  }
  if (!draft) return null
  const fw = draft.firewall
  return (
    <div className={`firewall ${fw.final.passed ? '' : 'failed'}`}>
      <div className="row">
        {fw.final.passed ? <ShieldCheck size={18} style={{ color: 'var(--ok)' }} /> : <ShieldAlert size={18} style={{ color: 'var(--bad)' }} />}
        <strong>Truth Firewall</strong>
        <Pill tone={fw.final.passed ? 'ok' : 'bad'}>{fw.final.passed ? 'Passed' : 'Failed'}</Pill>
        <span className="spacer" />
        <span className="small muted">{draft.generated_by === 'template' ? 'Built from CV quotes' : `Drafted by ${draft.generated_by.replace('llm:', '')}`}</span>
      </div>
      <ul className="checks" style={{ marginTop: 10 }}>
        <li><Tick ok /><div>Every skill mentioned is in your CV ({fw.final.skills_mentioned.length} checked)</div></li>
        <li><Tick ok /><div>Every number appears in your CV</div></li>
        <li><Tick ok={fw.claim_check === 'ran' ? true : undefined} /><div>Second check for unbacked claims: {fw.claim_check === 'ran' ? 'done' : fw.claim_check}</div></li>
      </ul>
      {fw.removed_sentences.length > 0 && (
        <details>
          <summary>Removed {fw.removed_sentences.length} sentence{fw.removed_sentences.length > 1 ? 's' : ''} before you saw it</summary>
          {fw.removed_sentences.map((r, i) => (
            <div key={i} className="small" style={{ margin: '8px 0' }}>
              <s className="muted">{r.sentence}</s>
              <div style={{ color: 'var(--bad)', fontWeight: 600 }}>{r.reasons.join('; ')}</div>
            </div>
          ))}
        </details>
      )}
      {fw.action === 'fell_back_to_template' && <p className="small muted">Too little survived the checks, so a note built only from CV quotes is used.</p>}
    </div>
  )
}

function ApprovalCard({ ap, job, questions, toast, refresh }) {
  const [draft, setDraft] = useState(null)
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => { if (ap.draft_id) api.draft(ap.draft_id).then(setDraft).catch(() => {}) }, [ap.draft_id])

  const coverKey = Object.keys(ap.payload).find((k) => COVER_FIELDS.includes(k))
  const fields = Object.keys(ap.field_sources).filter((k) => k !== coverKey)
  const blocked = ap.status === 'blocked'

  const act = async (label, fn) => {
    setBusy(label)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setBusy('')
    }
  }

  const send = () => act('Submitting to the board, then checking the receipt…', async () => {
    const r = await sendApproval(ap)
    setResult(r)
    const [tone, msg] = describe(r)
    toast(msg, tone === 'bad' ? 'bad' : '')
    refresh()
  })

  return (
    <article className={`card accent-${blocked ? 'wait' : 'ok'}`}>
      <div className="card-head">
        <div style={{ minWidth: 0 }}>
          <div className="card-title">{job?.title}</div>
          <div className="card-sub">{job?.company}</div>
        </div>
        <Pill tone={blocked ? 'wait' : ap.status === 'approved' ? 'ok' : 'brand'}>
          {blocked ? 'Needs your answer' : ap.status === 'approved' ? 'Approved' : 'Ready to review'}
        </Pill>
      </div>

      <div className="small muted" style={{ margin: '14px 0 6px', fontWeight: 700 }}>Will be sent to</div>
      <div className="dest"><span className="method">{ap.method.toUpperCase()}</span><span className="mono">{ap.destination}</span></div>

      <dl className="kv">
        {fields.map((k) => (
          <Fragment key={k}>
            <dt>{humanize(k)}</dt>
            <dd>
              {ap.payload[k] ?? <span style={{ color: 'var(--bad)', fontWeight: 700 }}>Not filled</span>}
              <div className="small muted">{ap.field_sources[k].source}</div>
            </dd>
          </Fragment>
        ))}
      </dl>

      {questions.map((q) => <QuestionCard key={q.question_id} question={q} toast={toast} onAnswered={refresh} />)}

      {coverKey && !editing && (
        <>
          <div className="small muted" style={{ margin: '12px 0 6px', fontWeight: 700 }}>{humanize(coverKey)}</div>
          <HighlightedNote text={ap.payload[coverKey]} citations={draft?.citations} />
          <FirewallPanel draft={ap.draft_id ? draft : null} edited={!ap.draft_id ? ap.field_sources[coverKey]?.firewall : null} />
        </>
      )}
      {editing && (
        <div className="stack" style={{ marginTop: 12 }}>
          <label className="field">Edit the cover note<textarea value={text} onChange={(e) => setText(e.target.value)} /></label>
          <div className="row">
            <button className="btn primary" disabled={!!busy} onClick={() => act('Saving…', async () => {
              await api.edit(ap.approval_id, text)
              setEditing(false)
              toast('Saved as a new version. Approve the new version to send it.')
              refresh()
            })}>Save as new version</button>
            <button className="btn" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </div>
      )}

      <div className="row small muted" style={{ marginTop: 12, gap: 6 }}>
        <Fingerprint size={15} aria-hidden="true" />
        Fingerprint <span className="mono">{ap.payload_hash.slice(0, 12)}</span>. Approving locks exactly this content and destination.
      </div>
      {busy && <div style={{ marginTop: 10 }}><Spinner label={busy} /></div>}
      <Notice tone="bad">{error}</Notice>
      {result && <Notice tone={describe(result)[0]}>{describe(result)[1]}</Notice>}

      {!result && !editing && !blocked && (
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" disabled={!!busy} onClick={send}>
            <Send size={16} aria-hidden="true" /> {ap.status === 'approved' ? 'Send now' : 'Approve and send'}
          </button>
          {ap.status === 'pending' && (
            <>
              <button className="btn" disabled={!!busy} onClick={() => { setText(ap.payload[coverKey] || ''); setEditing(true) }}>
                <PenLine size={16} aria-hidden="true" /> Edit note
              </button>
              <button className="btn danger" disabled={!!busy} onClick={() => act('Saving…', async () => {
                await api.reject(ap.approval_id)
                toast('Not sent. Marked as rejected by you.')
                refresh()
              })}><Trash2 size={16} aria-hidden="true" /> Don’t send</button>
            </>
          )}
        </div>
      )}
    </article>
  )
}

export default function ApproveTab({ profile, jobs, toast, refresh, go, version }) {
  const [items, setItems] = useState(null)
  const [questions, setQuestions] = useState([])
  const [bulk, setBulk] = useState('')

  const pid = profile?.confirmed ? profile.profile_id : null
  const load = useCallback(async () => {
    if (!pid) return
    const [aps, qs, rep] = await Promise.all([api.approvals(pid), api.questions(pid, 'open'), api.report(pid)])
    const sent = new Set(rep.rows.filter((r) => r.action_id).map((r) => r.approval_id))
    setItems(aps.filter((a) => ['pending', 'blocked', 'approved'].includes(a.status) && !sent.has(a.approval_id)))
    setQuestions(qs.filter((q) => q.question_key.startsWith('form:')))
  }, [pid])
  useEffect(() => { load().catch(() => setItems([])) }, [load, version])

  if (!pid) return <Empty icon={ClipboardCheck} title="Confirm your profile first" />

  const byJob = Object.fromEntries(jobs.map((j) => [j.job_id, j]))
  const ready = (items || []).filter((a) => a.status === 'pending')

  const sendAll = async () => {
    let ok = 0
    for (const [i, ap] of ready.entries()) {
      setBulk(`Sending ${i + 1} of ${ready.length}: ${byJob[ap.job_id]?.company}…`)
      try {
        const r = await sendApproval(ap)
        if (r.verification?.state === 'verified') ok++
      } catch (e) {
        toast(`${byJob[ap.job_id]?.company}: ${e.messages?.join('; ') || e}`, 'bad')
      }
    }
    setBulk('')
    toast(`${ok} of ${ready.length} applied and verified`)
    refresh()
    go('results')
  }

  return (
    <section>
      <PageHead icon={ClipboardCheck} title="Approve" lead="Nothing is sent until you approve it. You see exactly where it goes and what it says." />
      {ready.length > 1 && (
        <button className="btn primary lg block" disabled={!!bulk} onClick={sendAll}>
          <Send size={18} aria-hidden="true" /> Approve and send all {ready.length} below
        </button>
      )}
      {bulk && <div className="card"><Spinner label={bulk} /></div>}
      {items === null && <Skeleton cards={2} />}
      {(items || []).map((ap) => (
        <ApprovalCard key={ap.approval_id} ap={ap} job={byJob[ap.job_id]} toast={toast} refresh={refresh}
          questions={ap.status === 'blocked' ? questions.filter((q) => ap.blocked_on.includes(q.question_id)) : []} />
      ))}
      {items?.length === 0 && (
        <Empty icon={Inbox} title="Nothing waiting for approval">
          <p>Prepare an application from a strong match.</p>
          <button className="btn soft" onClick={() => go('matches')}>Open matches</button>
        </Empty>
      )}
    </section>
  )
}
