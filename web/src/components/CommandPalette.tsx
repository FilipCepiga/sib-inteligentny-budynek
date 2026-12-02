// Szybkie wyszukiwanie (⌘K / Ctrl+K): przejście do ekranu, pomieszczenia albo aktywnego alarmu.
import { useEffect, useMemo, useRef, useState } from 'react'
import { get, qs } from '../api'
import type { Alarm, RoomSummary } from '../types'
import { Icon, type IconName } from './Icon'

export interface PaletteNav {
  path: string
  label: string
  icon: IconName
}

interface Item {
  key: string
  group: string
  icon: IconName
  title: string
  sub?: string
  href: string
}

export function CommandPalette(props: { nav: PaletteNav[]; staff: boolean; onClose: () => void }) {
  const [q, setQ] = useState('')
  const [rooms, setRooms] = useState<RoomSummary[]>([])
  const [alarms, setAlarms] = useState<Alarm[]>([])
  const [sel, setSel] = useState(0)
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (props.staff) get<Alarm[]>('/alarms').then(setAlarms).catch(() => undefined)
  }, [props.staff])

  useEffect(() => {
    if (!props.staff || !q.trim()) return setRooms([])
    const t = setTimeout(() => get<RoomSummary[]>(`/rooms${qs({ q })}`).then(setRooms).catch(() => setRooms([])), 150)
    return () => clearTimeout(t)
  }, [q, props.staff])

  const items = useMemo<Item[]>(() => {
    const needle = q.trim().toLowerCase()
    const out: Item[] = []
    for (const n of props.nav) {
      if (!needle || n.label.toLowerCase().includes(needle))
        out.push({ key: 'n' + n.path, group: 'Przejdź do', icon: n.icon, title: n.label, href: `#/${n.path}` })
    }
    for (const a of alarms) {
      const text = `${a.typeLabel} ${a.location} ${a.alarmId}`.toLowerCase()
      if (!needle || text.includes(needle))
        out.push({ key: 'a' + a.alarmId, group: 'Aktywne alarmy', icon: 'alert', title: `${a.typeLabel} · ${a.location}`, sub: `${a.alarmId} · ${a.state}`, href: `#/konsola?alarm=${encodeURIComponent(a.alarmId)}` })
    }
    for (const r of rooms.slice(0, 10)) {
      out.push({
        key: 'r' + r.roomId,
        group: 'Pomieszczenia',
        icon: 'door',
        title: `${r.number} ${r.name}`,
        sub: `${r.floor.name} · ${r.unit ? r.unit.number + ' ' + r.unit.name : 'część wspólna'}`,
        href: `#/konsola?room=${r.roomId}&floor=${r.floorId}`,
      })
    }
    return out
  }, [q, props.nav, alarms, rooms])

  useEffect(() => setSel(0), [q])
  useEffect(() => {
    listRef.current?.querySelector('.palette-item.on')?.scrollIntoView({ block: 'nearest' })
  }, [sel])

  function go(it?: Item) {
    if (!it) return
    location.hash = it.href
    props.onClose()
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSel((s) => Math.min(items.length - 1, s + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSel((s) => Math.max(0, s - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      go(items[sel])
    } else if (e.key === 'Escape') props.onClose()
  }

  let lastGroup = ''
  return (
    <div className="modal-backdrop palette-backdrop" onMouseDown={(e) => e.target === e.currentTarget && props.onClose()}>
      <div className="modal palette" role="dialog" aria-modal="true" aria-label="Szybkie wyszukiwanie">
        <div className="palette-input">
          <Icon name="search" size={20} />
          <input
            autoFocus
            placeholder={props.staff ? 'Szukaj ekranu, pomieszczenia, lokalu lub alarmu…' : 'Szukaj…'}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={onKey}
          />
          <span className="kbd">esc</span>
        </div>
        <div className="palette-list" ref={listRef}>
          {items.length === 0 && <div className="muted pad">Brak wyników.</div>}
          {items.map((it, i) => {
            const head = it.group !== lastGroup ? <div className="palette-group">{it.group}</div> : null
            lastGroup = it.group
            return (
              <div key={it.key}>
                {head}
                <button className={`palette-item ${i === sel ? 'on' : ''}`} onMouseEnter={() => setSel(i)} onClick={() => go(it)}>
                  <Icon name={it.icon} />
                  <span className="grow">
                    {it.title}
                    {it.sub && <span className="muted small"> · {it.sub}</span>}
                  </span>
                  {i === sel && <Icon name="arrowRight" size={16} />}
                </button>
              </div>
            )
          })}
        </div>
        <div className="palette-foot">
          <span><span className="kbd">↑</span> <span className="kbd">↓</span> wybór</span>
          <span><span className="kbd">↵</span> otwórz</span>
        </div>
      </div>
    </div>
  )
}
