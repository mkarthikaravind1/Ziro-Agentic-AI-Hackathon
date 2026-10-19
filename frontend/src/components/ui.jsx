import { useEffect } from 'react'

export const inr = (n) => (n == null ? '—' : `₹${Number(n).toLocaleString('en-IN')}`)

export function when(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export const boardName = (postingId) =>
  postingId?.startsWith('board-a') ? 'InternHub' : postingId?.startsWith('board-b') ? 'CampusCareers' : postingId

export function Pill({ tone = '', children }) {
  return <span className={`pill ${tone}`}>{children}</span>
}

export function Notice({ tone = 'info', title, items, children }) {
  if (!title && !items?.length && !children) return null
  return (
    <div className={`notice ${tone}`} role={tone === 'bad' ? 'alert' : 'status'}>
      {title && <strong>{title}</strong>}
      {items?.length > 0 && <ul>{items.map((m, i) => <li key={i}>{m}</li>)}</ul>}
      {children}
    </div>
  )
}

export function Mark({ ok }) {
  if (ok === true) return <span className="mark-ok" aria-label="passed">✓</span>
  if (ok === false) return <span className="mark-bad" aria-label="failed">✕</span>
  return <span className="mark-wait" aria-label="unknown">?</span>
}

export function Sheet({ title, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [onClose])
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="row">
          <h2 style={{ margin: 0 }}>{title}</h2>
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Close</button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Spinner({ label }) {
  return (
    <span className="row small muted" role="status">
      <span className="spinner" aria-hidden="true" /> {label}
    </span>
  )
}

export const Icons = {
  check: (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3.5 8.5l3 3 6-6.5" />
    </svg>
  ),
  profile: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
    </svg>
  ),
  search: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" />
    </svg>
  ),
  approve: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <rect x="4" y="3.5" width="16" height="17" rx="2.5" /><path d="M8.5 12.5l2.5 2.5 4.5-5" />
    </svg>
  ),
  results: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M5 20V11M12 20V5M19 20v-6" />
    </svg>
  ),
}
