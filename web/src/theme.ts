// Motyw interfejsu: automatyczny (wg ustawień systemu), jasny albo ciemny.
import { useEffect, useState } from 'react'

export type ThemePref = 'auto' | 'light' | 'dark'
const KEY = 'sib.theme'
const media = window.matchMedia('(prefers-color-scheme: dark)')

export function getThemePref(): ThemePref {
  const v = localStorage.getItem(KEY)
  return v === 'light' || v === 'dark' ? v : 'auto'
}

export function applyTheme(pref: ThemePref = getThemePref()) {
  const dark = pref === 'dark' || (pref === 'auto' && media.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#000000' : '#f5f5f7')
}

export function useTheme() {
  const [pref, setPref] = useState<ThemePref>(getThemePref)
  useEffect(() => {
    applyTheme(pref)
    localStorage.setItem(KEY, pref)
    const f = () => applyTheme(pref)
    media.addEventListener('change', f)
    return () => media.removeEventListener('change', f)
  }, [pref])
  const next = () => setPref((p) => (p === 'auto' ? 'light' : p === 'light' ? 'dark' : 'auto'))
  return { pref, next }
}

/** Dopasowanie do zapytania o szerokość ekranu. */
export function useMedia(query: string) {
  const [m, setM] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const f = () => setM(mq.matches)
    mq.addEventListener('change', f)
    return () => mq.removeEventListener('change', f)
  }, [query])
  return m
}
