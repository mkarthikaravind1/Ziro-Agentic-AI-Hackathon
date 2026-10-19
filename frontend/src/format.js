export const inr = (n) => (n == null ? '—' : `₹${Number(n).toLocaleString('en-IN')}`)

export function when(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function clock(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export const boardName = (postingId) =>
  postingId?.startsWith('board-a') ? 'InternHub' : postingId?.startsWith('board-b') ? 'CampusCareers' : postingId

export const initials = (name = '') => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('')
