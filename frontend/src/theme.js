import { useEffect, useState } from 'react'

const THEME_KEY = 'proofapply.theme'

function stored() {
  try { return localStorage.getItem(THEME_KEY) || 'system' } catch { return 'system' }
}

export function useTheme() {
  const [mode, setMode] = useState(stored)
  useEffect(() => {
    const root = document.documentElement
    if (mode === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', mode)
    try { mode === 'system' ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, mode) } catch { /* storage unavailable */ }
  }, [mode])
  return [mode, setMode]
}
