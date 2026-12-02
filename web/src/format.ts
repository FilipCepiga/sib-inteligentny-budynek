// Formatowanie dat, etykiety typów wyliczeniowych (rozdz. 2.2).
import { useEffect, useState } from 'react'
import { serverNow } from './api'

const pad = (n: number) => String(n).padStart(2, '0')

/** Czas w strefie budynku – serwer podaje go z przesunięciem ISO, więc wyświetlamy „zegar ścienny” z łańcucha. */
function wall(iso: string) {
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})/)
  return m ? { y: m[1], mo: m[2], d: m[3], h: m[4], mi: m[5], s: m[6] } : null
}

export function fmtTime(iso?: string | null, seconds = false) {
  if (!iso) return '—'
  const w = wall(iso)
  if (!w) return iso
  return seconds ? `${w.h}:${w.mi}:${w.s}` : `${w.h}:${w.mi}`
}

export function fmtDateTime(iso?: string | null, seconds = false) {
  if (!iso) return '—'
  const w = wall(iso)
  if (!w) return iso
  return `${w.d}.${w.mo}.${w.y} ${w.h}:${w.mi}${seconds ? ':' + w.s : ''}`
}

export function fmtDuration(s: number) {
  s = Math.max(0, Math.round(s))
  if (s >= 3600) return `${Math.floor(s / 3600)} h ${pad(Math.floor((s % 3600) / 60))} min`
  return `${pad(Math.floor(s / 60))}:${pad(s % 60)}`
}

export function ago(iso?: string | null) {
  if (!iso) return '—'
  const s = Math.round((serverNow() - Date.parse(iso)) / 1000)
  if (s < 5) return 'przed chwilą'
  if (s < 60) return `${s} s temu`
  if (s < 3600) return `${Math.floor(s / 60)} min temu`
  return fmtDateTime(iso)
}

/** Odświeżanie co sekundę (liczniki czasu reakcji). */
export function useTick(ms = 1000) {
  const [, set] = useState(0)
  useEffect(() => {
    const id = setInterval(() => set((x) => x + 1), ms)
    return () => clearInterval(id)
  }, [ms])
}

export const ALARM_LABEL: Record<string, string> = {
  DYM: 'Dym',
  RUCH_POZA_GODZINAMI: 'Ruch poza godzinami',
  UTRATA_ŁĄCZNOŚCI: 'Utrata łączności',
}

export const KIND_LABEL: Record<string, string> = {
  TEMPERATURA: 'Czujnik temperatury',
  RUCH: 'Czujnik ruchu',
  DYM: 'Czujnik dymu',
  OŚWIETLENIE: 'Sterownik oświetlenia',
  OGRZEWANIE: 'Sterownik ogrzewania',
}

export const KIND_SHORT: Record<string, string> = {
  TEMPERATURA: 'T',
  RUCH: 'R',
  DYM: 'D',
  OŚWIETLENIE: 'Ś',
  OGRZEWANIE: 'G',
}

export const CONN_LABEL: Record<string, string> = {
  NIESPRAWDZONE: 'niesprawdzone',
  AKTYWNE: 'aktywne',
  NIEDOSTĘPNE: 'niedostępne',
  W_SERWISIE: 'w serwisie',
}

export const STATUS_LABEL: Record<string, string> = {
  NORMALNY: 'Normalny',
  ALARM: 'Alarm',
  MANUALNY: 'Tryb manualny',
  BRAK_ŁĄCZNOŚCI: 'Brak łączności',
}

export const EVENT_LABEL: Record<string, string> = {
  ALARM: 'Alarm',
  DZIAŁANIE_UŻYTKOWNIKA: 'Działanie użytkownika',
  KONFIGURACJA: 'Konfiguracja',
  ŁĄCZNOŚĆ: 'Łączność',
}

export const SERVICE_LABEL: Record<string, string> = {
  OCHRONA: 'Ochrona',
  STRAŻ_POŻARNA: 'Straż pożarna',
  SERWIS: 'Serwis',
}

export const ROLE_LABEL: Record<string, string> = {
  OPERATOR: 'Operator',
  ADMINISTRATOR: 'Administrator',
  NAJEMCA: 'Najemca',
}

export const CHANNEL_LABEL: Record<string, string> = { SMS: 'SMS', EMAIL: 'E-mail', TELEFON: 'Telefon' }

export function sensorValue(type: string, value: number | null | undefined, unit?: string | null) {
  if (value === null || value === undefined) return '—'
  if (type === 'RUCH') return value >= 1 ? 'wykryto ruch' : 'brak ruchu'
  if (type === 'DYM') return value >= 1 ? 'DYM' : 'brak dymu'
  return `${value.toFixed(1)}${unit ? ' ' + unit : ''}`
}
