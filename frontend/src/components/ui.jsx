import { useEffect, useState } from 'react'
import { AlertTriangle, Check, CheckCircle2, HelpCircle, Info, Monitor, Moon, Sun, X, XCircle } from 'lucide-react'

export function Pill({ tone = '', icon: Icon, children }) {
  return <span className={`pill ${tone}`}>{Icon && <Icon size={13} strokeWidth={2.5} aria-hidden="true" />}{children}</span>
}

const NOTICE_ICON = { bad: XCircle, ok: CheckCircle2, wait: AlertTriangle, info: Info }

export function Notice({ tone = 'info', title, items, children }) {
  if (!title && !items?.length && !children) return null
  const Icon = NOTICE_ICON[tone] || Info
  return (
    <div className={`notice ${tone}`} role={tone === 'bad' ? 'alert' : 'status'}>
      <Icon size={18} aria-hidden="true" />
      <div>
        {title && <strong>{title}</strong>}
        {items?.length > 0 && <ul>{items.map((m, i) => <li key={i}>{m}</li>)}</ul>}
        {children}
      </div>
    </div>
  )
}

export function Tick({ ok }) {
  if (ok === true) return <span className="tick ok" aria-label="passed"><Check size={13} strokeWidth={3} /></span>
  if (ok === false) return <span className="tick bad" aria-label="failed"><X size={13} strokeWidth={3} /></span>
  return <span className="tick wait" aria-label="not decided"><HelpCircle size={13} strokeWidth={2.5} /></span>
}

export function PageHead({ icon: Icon, tone = '', title, lead, children }) {
  return (
    <div className="page-head">
      {Icon && <span className={`icon-badge ${tone}`}><Icon size={22} aria-hidden="true" /></span>}
      <div style={{ flex: 1, minWidth: 0 }}>
        <h2>{title}</h2>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {children}
    </div>
  )
}

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="empty">
      {Icon && <Icon size={30} aria-hidden="true" />}
      <b>{title}</b>
      {children}
    </div>
  )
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
        <div className="sheet-grip" aria-hidden="true" />
        <div className="row" style={{ marginBottom: 6 }}>
          <h2 style={{ fontSize: 20 }}>{title}</h2>
          <span className="spacer" />
          <button className="btn" onClick={onClose} aria-label="Close"><X size={16} /> Close</button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Spinner({ label }) {
  return (
    <span className="row small muted" role="status" style={{ fontWeight: 600 }}>
      <span className="spinner" aria-hidden="true" /> {label}
    </span>
  )
}

export function Skeleton({ cards = 2 }) {
  return Array.from({ length: cards }, (_, i) => (
    <div key={i} className="skeleton" aria-hidden="true">
      <i style={{ width: '45%', height: 16 }} /><i style={{ width: '70%' }} /><i style={{ width: '90%' }} /><i style={{ width: '35%' }} />
    </div>
  ))
}

const THEME_KEY = 'proofapply.theme'
const MODES = [
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
  { id: 'system', label: 'Auto', icon: Monitor },
]

export function ThemeSwitch({ compact = false }) {
  const [mode, setMode] = useState(() => {
    try { return localStorage.getItem(THEME_KEY) || 'system' } catch { return 'system' }
  })
  useEffect(() => {
    const root = document.documentElement
    if (mode === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', mode)
    try { mode === 'system' ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, mode) } catch { /* storage unavailable */ }
  }, [mode])
  return (
    <div className="seg" role="group" aria-label="Colour theme">
      {MODES.map(({ id, label, icon: Icon }) => (
        <button key={id} aria-pressed={mode === id} onClick={() => setMode(id)} title={`${label} theme`} aria-label={`${label} theme`}>
          <Icon size={15} aria-hidden="true" />{!compact && label}
        </button>
      ))}
    </div>
  )
}
