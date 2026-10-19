import { useState } from 'react'
import { MessageCircleQuestion } from 'lucide-react'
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
      toast?.(`Saved “${value}”. The agent reuses your answer and never guesses it.`)
      onAnswered?.(result)
    } catch (e) {
      setError(e.messages?.join('; ') || String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card accent-wait">
      <div className="row" style={{ gap: 10, alignItems: 'flex-start', flexWrap: 'nowrap' }}>
        <span className="icon-badge wait" style={{ width: 36, height: 36, borderRadius: 12 }}>
          <MessageCircleQuestion size={18} aria-hidden="true" />
        </span>
        <div style={{ flex: 1 }}>
          <div className="small" style={{ color: 'var(--wait)', fontWeight: 700 }}>Only you can answer this. The agent won’t guess.</div>
          <p style={{ fontWeight: 700, margin: '4px 0 10px' }}>{question.label}</p>
          <div className="row">
            {(question.options || ['Yes', 'No']).map((o, i) => (
              <button key={o} className={`btn ${i === 0 ? 'soft' : ''}`} disabled={busy} onClick={() => answer(o)}>{o}</button>
            ))}
          </div>
        </div>
      </div>
      <Notice tone="bad">{error}</Notice>
    </div>
  )
}
