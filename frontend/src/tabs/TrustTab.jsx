import { useCallback, useEffect, useState } from 'react'
import { FileDown, FlaskConical, PlayCircle, Route, Timer } from 'lucide-react'
import { api } from '../api.js'
import { when } from '../format.js'
import TraceView from '../components/TraceView.jsx'
import { Notice, PageHead, Pill, Sheet, Skeleton, Spinner, Tick } from '../components/ui.jsx'

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  URL.revokeObjectURL(url)
}

function keyIds(ev = {}) {
  const ids = []
  for (const a of ev.applications || []) ids.push(a.receipt_id)
  for (const k of ['receipt_id', 'action_id', 'question_id', 'idempotency_key']) if (ev[k]) ids.push(ev[k])
  return ids.filter(Boolean)
}

function TestCard({ test, running, onRun, onTrace }) {
  const r = test.result
  const busy = running.includes(test.tc)
  return (
    <article className={`card ${r ? (r.passed ? 'accent-ok' : 'accent-bad') : ''}`}>
      <div className="card-head">
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: 8 }}>
            <Pill tone="brand">{test.tc}</Pill>
            {r && <Pill tone={r.passed ? 'ok' : 'bad'}>{r.passed ? 'Pass' : 'Fail'}</Pill>}
            {r && <span className="small muted row" style={{ gap: 4 }}><Timer size={13} />{(r.duration_ms / 1000).toFixed(1)} s</span>}
          </div>
          <div className="card-title" style={{ marginTop: 8 }}>{test.title}</div>
        </div>
        <button className="btn soft" disabled={running.length > 0} onClick={() => onRun([test.tc])}>
          <PlayCircle size={16} aria-hidden="true" /> {r ? 'Run again' : 'Run'}
        </button>
      </div>

      {busy && <div style={{ marginTop: 10 }}><Spinner label={test.tc === 'TC4' ? 'Running… waiting out the board’s slow confirmation' : 'Running…'} /></div>}

      <dl className="kv">
        <dt>Input</dt><dd>{test.input}</dd>
        <dt>Expected</dt><dd>{test.expected}</dd>
        {r && <><dt>Actual</dt><dd><strong>{r.actual}</strong></dd></>}
      </dl>

      {r && (
        <>
          <ul className="checks">
            {r.checks.map((c, i) => (
              <li key={i}>
                <Tick ok={c.passed} />
                <div>
                  {c.check}
                  {c.detail != null && c.detail !== '' && (
                    <div className="small muted mono">{typeof c.detail === 'string' ? c.detail : JSON.stringify(c.detail)}</div>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {keyIds(r.evidence).length > 0 && (
            <div className="row small" style={{ marginTop: 8 }}>
              {keyIds(r.evidence).map((id) => <span key={id} className="pill mono">{id}</span>)}
            </div>
          )}
          <div className="row small muted" style={{ marginTop: 10 }}>
            <span>Run <span className="mono">{r.batch_id}</span> · {when(r.started_at)}</span>
            <span className="spacer" />
            {r.trace_job_id && (
              <button className="btn ghost" onClick={() => onTrace(r)}><Route size={16} aria-hidden="true" /> Show trace</button>
            )}
          </div>
        </>
      )}
    </article>
  )
}

export default function TrustTab({ toast }) {
  const [tests, setTests] = useState(null)
  const [running, setRunning] = useState([])
  const [error, setError] = useState(null)
  const [trace, setTrace] = useState(null)

  const load = useCallback(() => api.trustLatest().then(setTests), [])
  useEffect(() => { load().catch((e) => setError(e.message)) }, [load])

  const run = async (which) => {
    setRunning(which)
    setError(null)
    try {
      const batch = await api.trustRun(which)
      const passed = batch.results.filter((r) => r.passed).length
      toast(`${passed} of ${batch.results.length} passed (run ${batch.batch_id})`, passed === batch.results.length ? '' : 'bad')
      await load()
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setRunning([])
    }
  }

  const openTrace = async (r) => {
    setTrace({ title: `${r.tc} trace`, data: null })
    try {
      setTrace({ title: `${r.tc} trace`, data: await api.trace(r.trace_job_id, r.profile_id) })
    } catch (e) {
      setTrace(null)
      toast(e.message, 'bad')
    }
  }

  const results = (tests || []).map((t) => t.result).filter(Boolean)
  const allPassed = results.length === 4 && results.every((r) => r.passed)

  return (
    <section>
      <PageHead icon={FlaskConical} title="Trust Challenge"
        lead="Runs the four official test cases against the real agent and the mock board. Each run uses its own synthetic student, so your data isn’t touched." />

      <div className="row">
        <button className="btn primary lg" disabled={running.length > 0} onClick={() => run(['TC1', 'TC2', 'TC3', 'TC4'])}>
          <PlayCircle size={18} aria-hidden="true" /> Run all four
        </button>
        <button className="btn" disabled={!results.length}
          onClick={async () => download('proofapply-test-results.md', await api.trustMarkdown(), 'text/markdown')}>
          <FileDown size={16} aria-hidden="true" /> Summary (.md)
        </button>
        <button className="btn" disabled={!results.length}
          onClick={() => download('proofapply-test-results.json', JSON.stringify(results, null, 2), 'application/json')}>
          <FileDown size={16} aria-hidden="true" /> Results (.json)
        </button>
      </div>
      {running.length > 1 && <div className="card"><Spinner label="Running all four test cases. TC4 deliberately waits for a slow board, about 10 seconds." /></div>}
      {allPassed && !running.length && <Notice tone="ok" title="All four official test cases pass">Every result above comes from a real run, with IDs you can trace.</Notice>}
      <Notice tone="bad">{error}</Notice>

      {tests === null ? <Skeleton cards={4} /> : tests.map((t) => (
        <TestCard key={t.tc} test={t} running={running} onRun={run} onTrace={openTrace} />
      ))}

      {trace && (
        <Sheet title={trace.title} onClose={() => setTrace(null)}>
          {trace.data ? <TraceView data={trace.data} /> : <Skeleton cards={2} />}
        </Sheet>
      )}
    </section>
  )
}
