// Konsola operatora (Rys. 12) – UC-01 Wyświetl stan pomieszczeń, US-2 sygnalizacja nowego alarmu.
import { useEffect, useMemo, useRef, useState } from 'react'
import { get, qs, setServerTime } from '../api'
import { FloorPlan } from '../components/FloorPlan'
import { Icon } from '../components/Icon'
import { Chip, Countdown, Empty, stateTone, useDebounced, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { fmtTime, STATUS_LABEL, useTick } from '../format'
import type { Alarm, Building, Floor, Role, RoomSummary } from '../types'
import { AlarmDialog } from './AlarmDialog'
import { RoomPanel } from './RoomPanel'

// Sygnał dźwiękowy alarmu (Web Audio – bez plików).
let audio: AudioContext | null = null
function beep() {
  try {
    audio = audio ?? new AudioContext()
    if (audio.state === 'suspended') audio.resume()
    const t = audio.currentTime
    for (const [i, f] of [880, 660].entries()) {
      const o = audio.createOscillator()
      const g = audio.createGain()
      o.frequency.value = f
      g.gain.setValueAtTime(0.0001, t + i * 0.22)
      g.gain.exponentialRampToValueAtTime(0.18, t + i * 0.22 + 0.02)
      g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.22 + 0.2)
      o.connect(g).connect(audio.destination)
      o.start(t + i * 0.22)
      o.stop(t + i * 0.22 + 0.21)
    }
  } catch {
    /* przeglądarka bez dźwięku */
  }
}

export function Console(props: { role: Role; focus?: URLSearchParams; nonce?: number }) {
  const building = useLoad(() => get<Building>('/building'), [])
  const [floorId, setFloorId] = useState<number | null>(null)
  const floor = useLoad(() => (floorId ? get<Floor>(`/floors/${floorId}`) : Promise.resolve(null)), [floorId])
  const alarms = useLoad(() => get<Alarm[]>('/alarms'), [])
  const [roomId, setRoomId] = useState<number | null>(null)
  const [alarmId, setAlarmId] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [results, setResults] = useState<RoomSummary[] | null>(null)
  const [mutedUntil, setMutedUntil] = useState(0)
  const [flash, setFlash] = useState<Set<string>>(new Set())
  useTick(1000)

  useEffect(() => {
    if (building.data) {
      setServerTime(building.data.serverTime)
      if (floorId === null && building.data.floors.length) setFloorId(building.data.floors[0].floorId)
    }
  }, [building.data, floorId])

  // przejście z pulpitu lub wyszukiwarki ⌘K: #/konsola?room=…&floor=… albo ?alarm=…
  const focusRoom = props.focus?.get('room')
  const focusFloor = props.focus?.get('floor')
  const focusAlarm = props.focus?.get('alarm')
  useEffect(() => {
    if (focusRoom) {
      if (focusFloor) setFloorId(+focusFloor)
      setRoomId(+focusRoom)
    }
    if (focusAlarm) setAlarmId(focusAlarm)
  }, [focusRoom, focusFloor, focusAlarm, props.nonce])
  useEffect(() => {
    if (!focusAlarm || !alarms.data) return
    const a = alarms.data.find((x) => x.alarmId === focusAlarm)
    if (a?.roomId) {
      if (a.floorId) setFloorId(a.floorId)
      setRoomId(a.roomId)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusAlarm, props.nonce, !!alarms.data])

  const reloadFloor = useDebounced(floor.reload, 400)
  const reloadAll = useDebounced(() => {
    floor.reload()
    alarms.reload()
    building.reload()
  }, 300)

  useEvents((m) => {
    switch (m.type) {
      case 'reading.new':
        if (m.data.kind === 'TEMPERATURA' && m.data.changed && floor.data) {
          floor.setData({
            ...floor.data,
            rooms: floor.data.rooms.map((r) => (r.roomId === m.data.roomId ? { ...r, temperature: m.data.value } : r)),
          })
        } else if (m.data.changed && (m.data.kind === 'DYM' || m.data.kind === 'RUCH')) reloadFloor()
        break
      case 'alarm.raised':
        setFlash((s) => new Set(s).add(m.data.alarmId))
        reloadAll()
        break
      case 'alarm.stateChanged':
      case 'config.activated':
      case 'clock.changed':
        reloadAll()
        break
      case 'room.changed':
      case 'device.connection':
        reloadFloor()
        break
    }
  })

  // US-2: sygnał powtarza się do potwierdzenia, można go wyciszyć na 60 s
  const unconfirmed = (alarms.data ?? []).filter((a) => a.state === 'ZGŁOSZONY')
  const unconfirmedRef = useRef(0)
  unconfirmedRef.current = unconfirmed.length
  const mutedRef = useRef(0)
  mutedRef.current = mutedUntil
  useEffect(() => {
    const id = setInterval(() => {
      if (unconfirmedRef.current > 0 && Date.now() > mutedRef.current) beep()
    }, 2500)
    return () => clearInterval(id)
  }, [])

  // fallback – okresowe odświeżenie, gdy kanał zdarzeń był chwilowo przerwany
  useEffect(() => {
    const id = setInterval(() => {
      floor.reload()
      alarms.reload()
    }, 20000)
    return () => clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!q.trim()) return setResults(null)
    const t = setTimeout(() => get<RoomSummary[]>(`/rooms${qs({ q })}`).then(setResults).catch(() => setResults([])), 250)
    return () => clearTimeout(t)
  }, [q])

  const alarmFloors = useMemo(() => new Set((alarms.data ?? []).map((a) => a.floorId)), [alarms.data])
  const floors = building.data?.floors ?? []

  function selectRoom(r: RoomSummary) {
    if (r.floorId !== floorId) setFloorId(r.floorId)
    setRoomId(r.roomId)
    setQ('')
  }

  function openAlarm(a: Alarm) {
    setAlarmId(a.alarmId)
    setFlash((s) => {
      const n = new Set(s)
      n.delete(a.alarmId)
      return n
    })
    if (a.roomId) {
      if (a.floorId && a.floorId !== floorId) setFloorId(a.floorId)
      setRoomId(a.roomId)
    }
  }

  return (
    <div className="console">
      <div className="console-toolbar">
        <span className="console-title">Konsola</span>
        <div className="tabs" role="tablist">
          {floors.map((f) => (
            <button key={f.floorId} role="tab" aria-selected={f.floorId === floorId} className={f.floorId === floorId ? 'tab on' : 'tab'} onClick={() => setFloorId(f.floorId)}>
              {f.name}
              {alarmFloors.has(f.floorId) && <span className="tab-dot" title="Alarm na kondygnacji" />}
            </button>
          ))}
        </div>
        <div className="search">
          <Icon name="search" size={15} />
          <input placeholder="Szukaj pomieszczenia lub lokalu…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Wyszukaj pomieszczenie" />
          {results && (
            <div className="search-results">
              {results.length === 0 && <div className="muted small pad">Brak wyników.</div>}
              {results.slice(0, 12).map((r) => (
                <button key={r.roomId} onClick={() => selectRoom(r)}>
                  <strong>{r.number}</strong> {r.name} <span className="muted">· {r.floor.name} · {r.unit ? r.unit.number + ' ' + r.unit.name : 'część wspólna'}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="legend">
          {(['NORMALNY', 'ALARM', 'MANUALNY', 'BRAK_ŁĄCZNOŚCI'] as const).map((s) => (
            <span key={s} className={`legend-item lg-${s === 'BRAK_ŁĄCZNOŚCI' ? 'offline' : s.toLowerCase()}`}>{STATUS_LABEL[s]}</span>
          ))}
        </div>
      </div>

      <div className={`console-main ${roomId ? 'with-panel' : ''}`}>
        <div className="plan-wrap">
          {floor.data ? (
            <FloorPlan floor={floor.data} selectedRoomId={roomId} onSelectRoom={(r) => setRoomId(r.roomId)} showDevices />
          ) : (
            floor.error ? <Empty>{floor.error}</Empty> : <div className="skeleton skeleton-plan" />
          )}
        </div>
        {roomId && <RoomPanel roomId={roomId} role={props.role} onClose={() => setRoomId(null)} onOpenAlarm={setAlarmId} />}
      </div>

      <div className="alarm-list">
        <div className="alarm-list-head">
          <strong>Aktywne alarmy</strong>
          <span className={`count-badge ${unconfirmed.length ? 'red' : ''}`}>{(alarms.data ?? []).length}</span>
          <span className="grow" />
          {unconfirmed.length > 0 && (
            <button className="btn btn-sm" onClick={() => setMutedUntil(Date.now() + 60000)} disabled={Date.now() < mutedUntil}>
              {Date.now() < mutedUntil ? `Wyciszono (${Math.ceil((mutedUntil - Date.now()) / 1000)} s)` : '🔇 Wycisz na 60 s'}
            </button>
          )}
        </div>
        {(alarms.data ?? []).length === 0 ? (
          <div className="muted small pad" style={{ padding: '14px 16px' }}>Brak aktywnych alarmów – wszystkie pomieszczenia w normie.</div>
        ) : (
          <table className="table compact alarms">
            <thead>
              <tr>
                <th>Rodzaj</th>
                <th>Lokalizacja</th>
                <th>Wykryto</th>
                <th>Stan</th>
                <th>Czas na reakcję</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {(alarms.data ?? []).map((a) => (
                <tr key={a.alarmId} className={`${a.state === 'ZGŁOSZONY' ? 'alarm-new' : ''} ${flash.has(a.alarmId) ? 'alarm-flash' : ''}`} onClick={() => openAlarm(a)}>
                  <td>
                    <strong className={a.type === 'DYM' ? 'error-text' : ''}>{a.typeLabel}</strong>
                  </td>
                  <td>{a.location}</td>
                  <td>{fmtTime(a.detectedAt, true)}</td>
                  <td>
                    <Chip tone={stateTone(a.state)}>{a.state}</Chip>
                  </td>
                  <td>{a.state === 'ZGŁOSZONY' ? <Countdown deadline={a.reactionDeadline} /> : <span className="muted small">{a.autoNotified ? 'powiadomiono automatycznie' : '—'}</span>}</td>
                  <td>
                    <button className="btn btn-sm">Otwórz <Icon name="chevronRight" size={14} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {alarmId && <AlarmDialog alarmId={alarmId} role={props.role} onClose={() => { setAlarmId(null); alarms.reload() }} />}
    </div>
  )
}
