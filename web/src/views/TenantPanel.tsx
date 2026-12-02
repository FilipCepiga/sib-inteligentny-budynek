// Panel najemcy (Rys. 16) – kafelki pomieszczeń lokalu (US-1) i karta pomieszczenia (UC-11).
import { useState } from 'react'
import { get } from '../api'
import { Icon } from '../components/Icon'
import { ModeControl } from '../components/ModeControl'
import { Empty, useDebounced, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { fmtDateTime, fmtTime, sensorValue } from '../format'
import type { RoomState, RoomSummary, User } from '../types'

export function TenantPanel(props: { user: User }) {
  const rooms = useLoad(() => get<RoomSummary[]>('/rooms'), [])
  const [roomId, setRoomId] = useState<number | null>(null)
  const reloadSoon = useDebounced(rooms.reload, 800)
  useEvents((m) => {
    if (m.type === 'room.changed' || (m.type === 'reading.new' && m.data.kind === 'TEMPERATURA' && m.data.changed)) reloadSoon()
  })

  const rs = rooms.data ?? []
  const temps = rs.map((r) => r.temperature).filter((t): t is number => t !== null)
  const avg = temps.length ? temps.reduce((a, b) => a + b, 0) / temps.length : null
  const manual = rs.filter((r) => r.mode === 'MANUALNY').length

  if (roomId !== null) return (
    <div className="tenant">
      <RoomCard roomId={roomId} onBack={() => { setRoomId(null); rooms.reload() }} />
    </div>
  )

  return (
    <div className="tenant">
      <div className="tenant-head">
        <div className="muted">{props.user.unit ? `Lokal ${props.user.unit.number}` : 'Brak przypisanego lokalu'}</div>
        <div className="tenant-unit">{props.user.unit?.name ?? 'Mój lokal'}</div>
        {rs.length > 0 && (
          <div className="tenant-summary">
            <span className="summary-pill"><Icon name="thermometer" size={15} />{avg !== null ? `${avg.toFixed(1)}° średnio` : 'brak odczytów'}</span>
            <span className="summary-pill"><Icon name="door" size={15} />{rs.length} pomieszczeń</span>
            {manual > 0 && <span className="summary-pill"><Icon name="hand" size={15} />{manual} w trybie ręcznym</span>}
          </div>
        )}
      </div>
      {rooms.data?.length === 0 && <Empty>Lokal nie ma pomieszczeń w aktywnej konfiguracji.</Empty>}
      <div className="tenant-list">
        {!rooms.data && [0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 150, borderRadius: 20 }} />)}
        {rs.map((r) => {
          const alarm = r.status === 'ALARM'
          const isManual = r.mode === 'MANUALNY'
          return (
            <button key={r.roomId} className={`tenant-room ${alarm ? 'alarm' : isManual ? 'manual' : ''}`} onClick={() => setRoomId(r.roomId)}>
              <div className="tenant-room-top">
                <span className="tile-icon"><Icon name={alarm ? 'alert' : isManual ? 'hand' : 'thermometer'} size={18} /></span>
                <span className={`mode-badge ${isManual ? 'manual' : ''}`}>{alarm ? 'Alarm' : isManual ? 'Ręczny' : 'Auto'}</span>
              </div>
              <div className="tenant-temp">{r.temperature !== null ? `${r.temperature.toFixed(1)}°` : '—'}</div>
              <div className="tenant-room-name">{r.name}</div>
              <div className="muted small">{r.number}{r.status === 'BRAK_ŁĄCZNOŚCI' ? ' · brak łączności' : ''}</div>
            </button>
          )
        })}
      </div>
    </div>
  )
}

function RoomCard(props: { roomId: number; onBack: () => void }) {
  const { data: s, setData, reload } = useLoad(() => get<RoomState>(`/rooms/${props.roomId}/state`), [props.roomId])
  const reloadSoon = useDebounced(reload, 800)
  useEvents((m) => m.data?.roomId === props.roomId && reloadSoon())
  if (!s) return (
    <div className="tenant-card">
      <div className="skeleton skeleton-line" style={{ width: 120 }} />
      <div className="skeleton" style={{ height: 190, width: 190, borderRadius: '50%', margin: '30px auto' }} />
    </div>
  )
  const temp = s.sensors.find((x) => x.type === 'TEMPERATURA')
  const t = temp?.value ?? null
  // wypełnienie pierścienia: skala 14–28 °C
  const p = t === null ? 0 : Math.max(0, Math.min(100, ((t - 14) / 14) * 100))
  return (
    <div className="tenant-card">
      <button className="link back" onClick={props.onBack}><Icon name="chevronLeft" size={18} /> Pomieszczenia</button>
      <div className="tenant-card-title">{s.name}</div>
      <div className="muted">{s.number} · {s.floor.name}</div>

      <div className="tenant-hero">
        <div className={`temp-ring ${s.mode === 'MANUALNY' ? 'manual' : ''}`} style={{ ['--p' as string]: `${p}%` }}>
          <div>
            <div className="temp-ring-value">{t !== null ? `${t.toFixed(1)}°` : '—'}</div>
            <div className="temp-ring-sub">{temp?.measuredAt ? `pomiar ${fmtTime(temp.measuredAt)}` : 'brak pomiaru'}</div>
          </div>
        </div>
      </div>

      {s.status === 'ALARM' && <div className="error-box">W pomieszczeniu trwa alarm – obsługuje go operator budynku.</div>}
      {s.mode === 'MANUALNY' && s.manualUntil && <div className="warn-line">Tryb ręczny do {fmtDateTime(s.manualUntil)}.</div>}

      <div className="tenant-readouts">
        <div>
          <div className="muted small">Zadana</div>
          <div className="big-number">{s.heating?.setpoint != null ? `${s.heating.setpoint.toFixed(1)}°` : '—'}</div>
          <div className="muted small">{s.heating ? `zawór ${s.heating.valveOpening}%` : ''}</div>
        </div>
        <div>
          <div className="muted small">Światło</div>
          <div className="big-number">{s.lighting ? (s.lighting.on ? `${s.lighting.brightness}%` : 'wył.') : '—'}</div>
          <div className="muted small">{s.lighting ? (s.lighting.on ? 'włączone' : 'wyłączone') : ''}</div>
        </div>
        <div>
          <div className="muted small">Ruch</div>
          <div className="big-number"><Icon name={(s.sensors.find((x) => x.type === 'RUCH')?.value ?? 0) >= 1 ? 'users' : 'check'} size={22} /></div>
          <div className="muted small">{sensorValue('RUCH', s.sensors.find((x) => x.type === 'RUCH')?.value)}</div>
        </div>
      </div>
      <ModeControl state={s} onApplied={(r) => setData(r.room)} />
    </div>
  )
}
