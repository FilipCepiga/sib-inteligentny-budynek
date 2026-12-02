import { ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, serverNow } from '../api'
import { fmtDuration, useTick } from '../format'
import { Icon } from './Icon'

// ---------------------------------------------------------------- ładowanie danych
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const fnRef = useRef(fn)
  fnRef.current = fn
  const seq = useRef(0)
  const reload = useCallback(async () => {
    const my = ++seq.current
    try {
      const d = await fnRef.current()
      if (my === seq.current) {
        setData(d)
        setError(null)
      }
    } catch (e) {
      if (my === seq.current) setError(e instanceof Error ? e.message : String(e))
    } finally {
      if (my === seq.current) setLoading(false)
    }
  }, [])
  useEffect(() => {
    setLoading(true)
    reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { data, error, loading, reload, setData }
}

/** Wywołanie odroczone – wiele zdarzeń w krótkim czasie daje jedno odświeżenie. */
export function useDebounced(fn: () => void, ms = 400) {
  const t = useRef<number | undefined>()
  const fnRef = useRef(fn)
  fnRef.current = fn
  useEffect(() => () => window.clearTimeout(t.current), [])
  return useCallback(() => {
    window.clearTimeout(t.current)
    t.current = window.setTimeout(() => fnRef.current(), ms)
  }, [ms])
}

// ---------------------------------------------------------------- komunikaty
type ToastKind = 'info' | 'ok' | 'error' | 'warn'
interface ToastItem {
  id: number
  kind: ToastKind
  text: string
}
let toastId = 0
const toastListeners = new Set<(t: ToastItem) => void>()
export function toast(text: string, kind: ToastKind = 'info') {
  const item = { id: ++toastId, kind, text }
  toastListeners.forEach((l) => l(item))
}
export function toastError(e: unknown) {
  toast(e instanceof ApiError || e instanceof Error ? e.message : String(e), 'error')
}

export function ToastHost() {
  const [items, setItems] = useState<ToastItem[]>([])
  useEffect(() => {
    const l = (t: ToastItem) => {
      setItems((xs) => [...xs.slice(-3), t])
      setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== t.id)), t.kind === 'error' ? 7000 : 4000)
    }
    toastListeners.add(l)
    return () => {
      toastListeners.delete(l)
    }
  }, [])
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`} onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))}>
          {t.text}
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- okno modalne
export function Modal(props: {
  title: ReactNode
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  width?: number
  tone?: 'alarm' | 'default'
}) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && props.onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  })
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && props.onClose()}>
      <div className="modal" style={{ maxWidth: props.width ?? 640 }} role="dialog" aria-modal="true">
        <div className={`modal-head ${props.tone === 'alarm' ? 'modal-head-alarm' : ''}`}>
          <div className="modal-title">{props.title}</div>
          <button className="icon-btn" onClick={props.onClose} aria-label="Zamknij">
            <Icon name="x" size={14} strokeWidth={2.4} />
          </button>
        </div>
        <div className="modal-body">{props.children}</div>
        {props.footer && <div className="modal-foot">{props.footer}</div>}
      </div>
    </div>
  )
}

export function confirmDialog(text: string) {
  return window.confirm(text)
}

// ---------------------------------------------------------------- drobne elementy
export function Chip(props: { tone?: string; children: ReactNode; title?: string }) {
  return (
    <span className={`chip chip-${props.tone ?? 'default'}`} title={props.title}>
      {props.children}
    </span>
  )
}

export function Field(props: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{props.label}</span>
      {props.children}
      {props.hint && <span className="field-hint">{props.hint}</span>}
    </label>
  )
}

export function Empty(props: { children: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon"><Icon name="search" size={22} /></span>
      {props.children}
    </div>
  )
}

export function ErrorBox(props: { children: ReactNode }) {
  return <div className="error-box">{props.children}</div>
}

export const stateTone = (s: string) =>
  ({
    ZGŁOSZONY: 'red',
    POTWIERDZONY: 'orange',
    PRZEKAZANY: 'purple',
    ZAMKNIĘTY: 'gray',
    AKTYWNE: 'green',
    NIEDOSTĘPNE: 'red',
    NIESPRAWDZONE: 'gray',
    W_SERWISIE: 'blue',
    NORMALNY: 'green',
    ALARM: 'red',
    MANUALNY: 'orange',
    BRAK_ŁĄCZNOŚCI: 'gray',
    AUTOMATYCZNY: 'blue',
  })[s] ?? 'default'

/** Licznik czasu na reakcję (US-2: czerwony przez ostatnie 30 s). */
export function Countdown(props: { deadline: string; big?: boolean }) {
  useTick(500)
  const left = (Date.parse(props.deadline) - serverNow()) / 1000
  const cls = left <= 0 ? 'countdown expired' : left <= 30 ? 'countdown urgent' : 'countdown'
  return (
    <span className={`${cls} ${props.big ? 'countdown-big' : ''}`}>{left <= 0 ? 'czas minął' : fmtDuration(left)}</span>
  )
}

/** Prosty wykres przebiegu wartości (np. temperatury z ostatnich 2 h). */
export function Sparkline(props: { points: { time: string; value: number }[]; height?: number; unit?: string }) {
  const h = props.height ?? 48
  const w = 260
  const pts = props.points
  if (pts.length < 2) return <div className="muted small">Za mało odczytów do wykresu.</div>
  const t0 = Date.parse(pts[0].time)
  const t1 = Date.parse(pts[pts.length - 1].time)
  const vs = pts.map((p) => p.value)
  let lo = Math.min(...vs)
  let hi = Math.max(...vs)
  if (hi - lo < 1) {
    const mid = (hi + lo) / 2
    lo = mid - 0.5
    hi = mid + 0.5
  }
  const x = (t: string) => ((Date.parse(t) - t0) / Math.max(1, t1 - t0)) * (w - 4) + 2
  const y = (v: number) => h - 4 - ((v - lo) / (hi - lo)) * (h - 8)
  const d = pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.time).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  return (
    <div className="sparkline">
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" width="100%" height={h}>
        <path d={d} fill="none" stroke="var(--blue)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="sparkline-scale">
        <span>
          {lo.toFixed(1)}–{hi.toFixed(1)}
          {props.unit ? ' ' + props.unit : ''}
        </span>
      </div>
    </div>
  )
}
