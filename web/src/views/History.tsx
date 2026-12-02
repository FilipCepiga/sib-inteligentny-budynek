// UC-06 Przeglądaj historię zdarzeń.
import { useEffect, useState } from 'react'
import { get, qs } from '../api'
import { Chip, Empty, toastError } from '../components/ui'
import { useEvents } from '../events'
import { EVENT_LABEL, fmtDateTime } from '../format'
import type { HistoryEvent, Role } from '../types'
import { AlarmDialog } from './AlarmDialog'

const TONE: Record<string, string> = { ALARM: 'red', DZIAŁANIE_UŻYTKOWNIKA: 'blue', KONFIGURACJA: 'purple', ŁĄCZNOŚĆ: 'gray' }

export function History(props: { role: Role }) {
  const [filters, setFilters] = useState({ from: '', to: '', type: '', q: '' })
  const [items, setItems] = useState<HistoryEvent[]>([])
  const [total, setTotal] = useState(0)
  const [busy, setBusy] = useState(false)
  const [newCount, setNewCount] = useState(0)
  const [alarmId, setAlarmId] = useState<string | null>(null)

  async function load(offset = 0) {
    setBusy(true)
    try {
      const r = await get<{ total: number; items: HistoryEvent[] }>(`/events${qs({ ...filters, offset, limit: 100 })}`)
      setTotal(r.total)
      setItems((xs) => (offset ? [...xs, ...r.items] : r.items))
      if (!offset) setNewCount(0)
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    const t = setTimeout(() => load(0), 250)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filters])

  useEvents((m) => m.type === 'history.new' && setNewCount((n) => n + 1))

  const set = (k: keyof typeof filters) => (e: { target: { value: string } }) => setFilters((f) => ({ ...f, [k]: e.target.value }))

  return (
    <div className="page">
      <div className="page-head">
        <h2>Historia zdarzeń</h2>
        <span className="muted">Alarmy i ich obsługa, działania użytkowników, zmiany konfiguracji, łączność urządzeń.</span>
      </div>
      <div className="filters">
        <label>Od <input type="date" value={filters.from} onChange={set('from')} /></label>
        <label>Do <input type="date" value={filters.to} onChange={set('to')} /></label>
        <label>
          Rodzaj
          <select value={filters.type} onChange={set('type')}>
            <option value="">wszystkie</option>
            {Object.entries(EVENT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="grow">Szukaj <input placeholder="opis, lokalizacja, użytkownik" value={filters.q} onChange={set('q')} /></label>
        {newCount > 0 && <button className="btn btn-sm" onClick={() => load(0)}>Nowe wpisy: {newCount} – odśwież</button>}
      </div>
      {items.length === 0 && !busy ? (
        <Empty>Brak wpisów dla wybranych filtrów.</Empty>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th style={{ width: 150 }}>Czas</th>
              <th style={{ width: 160 }}>Rodzaj</th>
              <th style={{ width: 220 }}>Lokalizacja</th>
              <th>Opis</th>
              <th style={{ width: 120 }}>Autor</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.eventId}>
                <td className="nowrap">{fmtDateTime(e.time, true)}</td>
                <td><Chip tone={TONE[e.type]}>{EVENT_LABEL[e.type] ?? e.type}</Chip></td>
                <td className="small">{e.location || '—'}</td>
                <td>
                  {e.description}
                  {e.alarmId && (
                    <button className="link" onClick={() => setAlarmId(e.alarmId)}> [{e.alarmId}]</button>
                  )}
                </td>
                <td className="small">{e.user ?? <span className="muted">system</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="pager">
        <span className="muted small">Wyświetlono {items.length} z {total}</span>
        {items.length < total && <button className="btn btn-sm" disabled={busy} onClick={() => load(items.length)}>Wczytaj więcej</button>}
      </div>
      {alarmId && <AlarmDialog alarmId={alarmId} role={props.role} onClose={() => setAlarmId(null)} />}
    </div>
  )
}
