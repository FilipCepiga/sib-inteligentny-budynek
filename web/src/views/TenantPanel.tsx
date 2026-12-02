// Panel najemcy (Rys. 16) – lista pomieszczeń lokalu (US-1) i karta pomieszczenia (UC-11).
import { useState } from 'react'
import { get } from '../api'
import { ModeControl } from '../components/ModeControl'
import { Empty, useDebounced, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { fmtTime, sensorValue } from '../format'
import type { RoomState, RoomSummary, User } from '../types'

export function TenantPanel(props: { user: User }) {
  const rooms = useLoad(() => get<RoomSummary[]>('/rooms'), [])
  const [roomId, setRoomId] = useState<number | null>(null)
  const reloadSoon = useDebounced(rooms.reload, 800)
  useEvents((m) => {
    if (m.type === 'room.changed' || (m.type === 'reading.new' && m.data.kind === 'TEMPERATURA' && m.data.changed)) reloadSoon()
  })

  return (
    <div className="tenant">
      {roomId === null ? (
        <>
          <div className="tenant-head">
            <div className="tenant-unit">{props.user.unit ? `${props.user.unit.number} · ${props.user.unit.name}` : 'Brak przypisanego lokalu'}</div>
            <div className="muted small">Pomieszczenia Twojego lokalu</div>
          </div>
          {rooms.data?.length === 0 && <Empty>Lokal nie ma pomieszczeń w aktywnej konfiguracji.</Empty>}
          <div className="tenant-list">
            {(rooms.data ?? []).map((r) => (
              <button key={r.roomId} className="tenant-room" onClick={() => setRoomId(r.roomId)}>
                <div>
                  <div className="strong">{r.name}</div>
                  <div className="muted small">{r.number}</div>
                </div>
                <div className="tenant-room-right">
                  <div className="tenant-temp">{r.temperature !== null ? `${r.temperature.toFixed(1)}°` : '—'}</div>
                  <span className={`mode-badge ${r.mode === 'MANUALNY' ? 'manual' : ''}`}>{r.mode === 'MANUALNY' ? 'Manualny' : 'Auto'}</span>
                </div>
              </button>
            ))}
          </div>
        </>
      ) : (
        <RoomCard roomId={roomId} onBack={() => { setRoomId(null); rooms.reload() }} />
      )}
    </div>
  )
}

function RoomCard(props: { roomId: number; onBack: () => void }) {
  const { data: s, setData, reload } = useLoad(() => get<RoomState>(`/rooms/${props.roomId}/state`), [props.roomId])
  const reloadSoon = useDebounced(reload, 800)
  useEvents((m) => m.data?.roomId === props.roomId && reloadSoon())
  if (!s) return <div className="muted pad">Wczytywanie…</div>
  const temp = s.sensors.find((x) => x.type === 'TEMPERATURA')
  return (
    <div className="tenant-card">
      <button className="link back" onClick={props.onBack}>‹ Pomieszczenia</button>
      <div className="tenant-card-title">{s.name}</div>
      <div className="muted small">{s.number} · {s.floor.name}</div>
      <div className="tenant-readouts">
        <div>
          <div className="muted small">Teraz</div>
          <div className="big-number">{temp?.value != null ? `${temp.value.toFixed(1)}°` : '—'}</div>
          <div className="muted small">{temp?.measuredAt ? `pomiar ${fmtTime(temp.measuredAt)}` : ''}</div>
        </div>
        <div>
          <div className="muted small">Zadana</div>
          <div className="big-number">{s.heating?.setpoint != null ? `${s.heating.setpoint.toFixed(1)}°` : '—'}</div>
          <div className="muted small">{s.heating ? `zawór ${s.heating.valveOpening}%` : ''}</div>
        </div>
        <div>
          <div className="muted small">Światło</div>
          <div className="big-number">{s.lighting ? (s.lighting.on ? `${s.lighting.brightness}%` : 'wył.') : '—'}</div>
          <div className="muted small">{sensorValue('RUCH', s.sensors.find((x) => x.type === 'RUCH')?.value)}</div>
        </div>
      </div>
      <ModeControl state={s} onApplied={(r) => setData(r.room)} />
    </div>
  )
}
