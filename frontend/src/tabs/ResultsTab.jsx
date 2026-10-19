import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, BadgeCheck, FileSearch, Hourglass, RefreshCw, Route, SkipForward, Stamp } from 'lucide-react'
import { api } from '../api.js'
import { boardName } from '../format.js'
import TraceView from '../components/TraceView.jsx'
import { Empty, Notice, PageHead, Pill, Sheet, Skeleton, Spinner } from '../components/ui.jsx'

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
          {trace.data ? <TraceView data={trace.data} /> : <Skeleton cards={2} />}
        </Sheet>
      )}
    </section>
  )
}
