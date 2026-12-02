// Symulator (narzędzie demonstracyjne) – wywołuje zdarzenia w symulowanej bramie i systemie powiadamiania.
import { useEffect, useState } from 'react'
import { get, post } from '../api'
import { Chip, stateTone, toast, toastError, useLoad } from '../components/ui'
import { CHANNEL_LABEL, CONN_LABEL, fmtDateTime, fmtTime, KIND_LABEL } from '../format'
import type { Building, Device, RoomSummary } from '../types'

interface SimStatus {
  enabled: boolean
  timeOffsetMin: number
  now: string
  provider: { name: string; downTypes: string[]; failingAddresses: string[]; outbox: { messageId: string; channel: string; to: string; text: string; acceptedAt: string }[] }
  gateway: { devices: number; offline: string[]; rooms: Record<string, { temp: number; smoke: boolean; occupied: boolean }> } | null
}

export function Simulator() {
  const status = useLoad(() => get<SimStatus>('/sim/status'), [])
  const building = useLoad(() => get<Building>('/building'), [])
  const [floorId, setFloorId] = useState<number | null>(null)
  const rooms = useLoad(() => (floorId ? get<RoomSummary[]>(`/rooms?floorId=${floorId}`) : Promise.resolve([])), [floorId])
  const [roomId, setRoomId] = useState<number | null>(null)
  const devices = useLoad(() => (roomId ? get<Device[]>(`/devices?roomId=${roomId}`) : Promise.resolve([])), [roomId])
  const [temp, setTemp] = useState(30)
  const [failAddr, setFailAddr] = useState('')

  useEffect(() => {
    if (!floorId && building.data?.floors.length) setFloorId(building.data.floors[0].floorId)
  }, [building.data, floorId])
  useEffect(() => {
    if (rooms.data?.length && !rooms.data.some((r) => r.roomId === roomId)) setRoomId(rooms.data[0].roomId)
  }, [rooms.data, roomId])
  useEffect(() => {
    const id = setInterval(() => {
      status.reload()
      devices.reload()
    }, 3000)
    return () => clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function act(path: string, body: unknown, msg: string) {
    try {
      await post(`/sim/${path}`, body)
      toast(msg, 'ok')
      status.reload()
      devices.reload()
    } catch (e) {
      toastError(e)
    }
  }

  const s = status.data
  const room = rooms.data?.find((r) => r.roomId === roomId)
  const roomKey = devices.data?.[0]?.topic.split('/').slice(0, -1).join('/')
  const simRoom = roomKey && s?.gateway ? s.gateway.rooms[roomKey] : undefined

  return (
    <div className="page">
      <div className="page-head">
        <h2>Symulator</h2>
        <span className="muted">
          Narzędzie demonstracyjne spoza zakresu systemu: zastępuje czujniki, siłowniki i zewnętrzny system powiadamiania.
        </span>
      </div>
      {s && !s.enabled && <div className="warn-line">Brama urządzeń działa jako osobny proces – symulacja zdarzeń w pomieszczeniach jest niedostępna.</div>}

      <div className="grid-2">
        <section className="card">
          <h3>Zegar systemu (aktor Czas)</h3>
          <div className="clock-big">{s ? fmtDateTime(s.now, true) : '—'}</div>
          <div className="muted small">Przesunięcie: {s?.timeOffsetMin ?? 0} min</div>
          <div className="btn-row">
            <button className="btn btn-sm" onClick={() => act('time', { offsetMin: 0 }, 'Zegar bez przesunięcia.')}>Czas rzeczywisty</button>
            <button className="btn btn-sm" onClick={() => act('time', { setTime: '23:00' }, 'Ustawiono 23:00 – poza godzinami.')}>Noc (23:00)</button>
            <button className="btn btn-sm" onClick={() => act('time', { setTime: '10:00' }, 'Ustawiono 10:00.')}>Dzień (10:00)</button>
            <button className="btn btn-sm" onClick={() => act('time', { offsetMin: (s?.timeOffsetMin ?? 0) + 60 }, '+1 h')}>+1 h</button>
          </div>
          <div className="muted small">Ruch poza godzinami dozwolonego ruchu wywołuje alarm; harmonogram zmienia profil nastaw.</div>
        </section>

        <section className="card">
          <h3>Zdarzenia w pomieszczeniu</h3>
          <div className="row">
            <select value={floorId ?? ''} onChange={(e) => setFloorId(+e.target.value)}>
              {building.data?.floors.map((f) => <option key={f.floorId} value={f.floorId}>{f.name}</option>)}
            </select>
            <select value={roomId ?? ''} onChange={(e) => setRoomId(+e.target.value)} className="grow">
              {rooms.data?.map((r) => (
                <option key={r.roomId} value={r.roomId}>
                  {r.number} – {r.name} ({r.unit ? r.unit.number : 'część wspólna'})
                </option>
              ))}
            </select>
          </div>
          {simRoom && (
            <div className="muted small">
              Model: {simRoom.temp.toFixed(1)} °C · {simRoom.occupied ? 'obecność osób' : 'puste'} · {simRoom.smoke ? 'DYM' : 'bez dymu'}
            </div>
          )}
          <div className="btn-row">
            <button className="btn btn-sm btn-danger" onClick={() => act('smoke', { roomId, on: true }, `Dym w ${room?.number}.`)}>Wywołaj dym</button>
            <button className="btn btn-sm" onClick={() => act('smoke', { roomId, on: false }, 'Dym usunięty.')}>Usuń dym</button>
            <button className="btn btn-sm" onClick={() => act('motion', { roomId, seconds: 120 }, `Ruch w ${room?.number} przez 2 min.`)}>Ruch (2 min)</button>
          </div>
          <div className="row">
            <input type="number" className="num" value={temp} step={0.5} onChange={(e) => setTemp(+e.target.value)} />
            <button className="btn btn-sm" onClick={() => act('temperature', { roomId, value: temp }, `Temperatura ${temp} °C.`)}>Ustaw temperaturę</button>
          </div>
          <h4>Urządzenia – łączność</h4>
          <table className="table compact">
            <tbody>
              {devices.data?.map((d) => {
                const off = s?.gateway?.offline.includes(d.deviceId)
                return (
                  <tr key={d.deviceId}>
                    <td><code>{d.deviceId}</code></td>
                    <td className="small">{KIND_LABEL[d.kind]}</td>
                    <td><Chip tone={stateTone(d.connectionState)}>{CONN_LABEL[d.connectionState]}</Chip></td>
                    <td>
                      <button className="btn btn-sm" onClick={() => act('device', { deviceId: d.deviceId, offline: !off }, off ? 'Urządzenie podłączone.' : 'Urządzenie odłączone – po 3 okresach odczytu: alarm.')}>
                        {off ? 'Podłącz' : 'Odłącz'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </section>

        <section className="card">
          <h3>System powiadamiania (dostawca: {s?.provider.name})</h3>
          <div className="btn-row">
            {(['SMS', 'EMAIL', 'TELEFON'] as const).map((t) => {
              const down = s?.provider.downTypes.includes(t)
              return (
                <button key={t} className={`btn btn-sm ${down ? 'btn-danger' : ''}`} onClick={() => act('channel', { type: t, down: !down }, down ? `Kanał ${t} działa.` : `Kanał ${t} nie odpowiada.`)}>
                  {CHANNEL_LABEL[t]}: {down ? 'awaria' : 'działa'}
                </button>
              )
            })}
          </div>
          <div className="row">
            <input className="grow" placeholder="adres do odrzucania, np. +48 600 300 400" value={failAddr} onChange={(e) => setFailAddr(e.target.value)} />
            <button className="btn btn-sm" disabled={!failAddr} onClick={() => act('address', { address: failAddr, failing: true }, 'Adres będzie odrzucany.')}>Odrzucaj</button>
          </div>
          {s?.provider.failingAddresses.map((a) => (
            <div key={a} className="small">
              {a} <button className="link" onClick={() => act('address', { address: a, failing: false }, 'Adres przywrócony.')}>przywróć</button>
            </div>
          ))}
        </section>

        <section className="card">
          <h3>Wiadomości przyjęte przez dostawcę</h3>
          {!s?.provider.outbox.length && <div className="muted small">Brak wysłanych wiadomości.</div>}
          <ul className="outbox">
            {s?.provider.outbox.map((m) => (
              <li key={m.messageId}>
                <div className="small muted">{fmtTime(m.acceptedAt, true)} · {m.channel} → {m.to}</div>
                <div className="small">{m.text}</div>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  )
}
