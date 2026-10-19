import { useState } from 'react'
import { api } from '../api.js'
import { Notice } from './ui.jsx'

export default function QuestionCard({ question, onAnswered, toast }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const answer = async (value) => {
    setBusy(true)
    setError(null)
    try {
      const result = await api.answer(question.question_id, value)
      toast?.(`Saved your answer: ${value}. The agent will reuse it and never guess it.`)
      onAnswered?.(result)
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card accent-wait">
      <div className="small muted">The agent needs you — it will not guess this</div>
      <p style={{ fontWeight: 600 }}>{question.label}</p>
      <div className="row">
        {(question.options || ['Yes', 'No']).map((o) => (
          <button key={o} className="btn" disabled={busy} onClick={() => answer(o)}>{o}</button>
        ))}
      </div>
      <Notice tone="bad">{error}</Notice>
    </div>
  )
}
