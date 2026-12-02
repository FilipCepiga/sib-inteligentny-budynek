// Panel pomieszczenia na konsoli (UC-01 kroki 6–7, scenariusz 6a) + UC-02 i UC-11 (scenariusz 1a).
import { useEffect, useState } from 'react'
import { ApiError, get, post } from '../api'
import { Icon } from '../components/Icon'
import { ModeControl } from '../components/ModeControl'
import { Chip, Sparkline, stateTone, toast, toastError, useDebounced, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { ago, ALARM_LABEL, CONN_LABEL, fmtDateTime, fmtTime, sensorValue, STATUS_LABEL } from '../format'
import type { ModeResult, Role, RoomState } from '../types'

const SENSOR_LABEL: Record<string, string> = { TEMPERATURA: 'Temperatura', RUCH: 'Ruch', DYM: 'Dym' }

export function RoomPanel(props: { roomId: number; role: Role; onOpenAlarm: (id: string) => void; onClose: () => void }) {
  const { data: s, reload, setData, error } = useLoad(() => get<RoomState>(`/rooms/${props.roomId}/state`), [props.roomId])
  const reloadSoon = useDebounced(reload, 500)
  const [series, setSeries] = useState<{ time: string; value: number }[]>([])
  const tempId = s?.sensors.find((x) => x.type === 'TEMPERATURA')?.deviceId

  useEvents((m) => {
    if (m.data?.roomId === props.roomId || m.type.startsWith('alarm.') || m.type === 'clock.changed') reloadSoon()
  })

  useEffect(() => {
    if (!tempId) return setSeries([])
    let alive = true
    const load = () =>
      get(`/devices/${tempId}/readings`).then((r) => alive && setSeries(r.readings)).catch(() => undefined)
    load()
    const id = setInterval(load, 30000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [tempId])

  if (error) return <div className="panel room-panel"><div className="error-box">{error}</div></div>
  if (!s) return <div className="panel room-panel"><div className="muted">Wczytywanie…</div></div>
  const operator = props.role === 'OPERATOR'

  return (
    <div className="panel room-panel">
      <div className="panel-head">
        <div>
          <div className="panel-title">
            {s.number} · {s.name}
          </div>
          <div className="muted small">
            {s.floor.name} · {s.unit ? `${s.unit.number} ${s.unit.name}` : 'część wspólna'}
          </div>
        </div>
        <button className="icon-btn" onClick={props.onClose} aria-label="Zamknij panel"><Icon name="x" size={14} strokeWidth={2.4} /></button>
      </div>

      <div className="chips">
        <Chip tone={stateTone(s.status)}>{STATUS_LABEL[s.status]}</Chip>
        <Chip tone={stateTone(s.mode)}>{s.mode === 'MANUALNY' ? 'Manualny' : 'Automatyczny'}</Chip>
        {s.mode === 'MANUALNY' && <span className="muted small">do {s.manualUntil ? fmtDateTime(s.manualUntil) : 'odwołania'}</span>}
      </div>

      {s.activeAlarms.length > 0 && (
        <div className="room-alarms">
          {s.activeAlarms.map((a) => (
            <button key={a.alarmId} className="alarm-pill" onClick={() => props.onOpenAlarm(a.alarmId)}>
              <strong>{ALARM_LABEL[a.type]}</strong> · {a.state} · {fmtTime(a.detectedAt)}
            </button>
          ))}
        </div>
      )}

      <h4>Odczyty czujników</h4>
      <table className="table compact">
        <tbody>
          {s.sensors.map((x) => {
            const down = x.connectionState !== 'AKTYWNE'
            return (
              <tr key={x.deviceId} className={down ? 'offline-row' : ''}>
                <td>{SENSOR_LABEL[x.type]}</td>
                <td className={x.type === 'DYM' && (x.value ?? 0) >= 1 ? 'error-text strong' : 'strong'}>
                  {sensorValue(x.type, x.value, x.unit)}
                </td>
                <td className="muted small" title={x.measuredAt ?? ''}>{fmtTime(x.measuredAt, true)}</td>
                <td>
                  {down ? (
                    <Chip tone={stateTone(x.connectionState)} title={`ostatni kontakt: ${fmtDateTime(x.lastContact, true)}`}>
                      {x.connectionState === 'W_SERWISIE' ? '🔧 ' : '⚠ '}
                      {CONN_LABEL[x.connectionState]}
                    </Chip>
                  ) : null}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {series.length > 1 && <Sparkline points={series} unit="°C" />}

      <h4>Siłowniki</h4>
      <table className="table compact">
        <tbody>
          {s.lighting && (
            <tr className={s.lighting.connectionState !== 'AKTYWNE' ? 'offline-row' : ''}>
              <td>Oświetlenie</td>
              <td className="strong">{s.lighting.on ? `włączone, ${s.lighting.brightness}%` : 'wyłączone'}</td>
              <td>{s.lighting.connectionState !== 'AKTYWNE' && <Chip tone={stateTone(s.lighting.connectionState)}>{CONN_LABEL[s.lighting.connectionState]}</Chip>}</td>
            </tr>
          )}
          {s.heating && (
            <tr className={s.heating.connectionState !== 'AKTYWNE' ? 'offline-row' : ''}>
              <td>Ogrzewanie</td>
              <td className="strong">
                {s.heating.on ? 'grzanie' : 'wyłączone'}, nastawa {s.heating.setpoint?.toFixed(1) ?? '—'} °C, zawór {s.heating.valveOpening}%
              </td>
              <td>{s.heating.connectionState !== 'AKTYWNE' && <Chip tone={stateTone(s.heating.connectionState)}>{CONN_LABEL[s.heating.connectionState]}</Chip>}</td>
            </tr>
          )}
          {!s.lighting && !s.heating && (
            <tr><td className="muted">Brak siłowników w pomieszczeniu.</td></tr>
          )}
        </tbody>
      </table>
      <div className="muted small">
        Automatyka: {s.automation.profile ? `profil „${s.automation.profile.name}” ${s.automation.profile.temperature.toFixed(1)} °C` : 'brak profilu'}
        {s.automation.inWorkPeriod ? ' (okres godzin pracy)' : ' (poza okresem – profil domyślny)'} · ostatni ruch: {ago(s.automation.lastMotionAt)}
      </div>

      {operator && (s.lighting || s.heating) && (
        <>
          <details className="section">
            <summary>Sterowanie ręczne (UC-02)</summary>
            <DirectControl state={s} onDone={reload} />
          </details>
          <details className="section">
            <summary>Zmień tryb pracy (UC-11)</summary>
            <ModeControl state={s} onApplied={(r: ModeResult) => setData(r.room)} compact />
          </details>
        </>
      )}
    </div>
  )
}

function DirectControl(props: { state: RoomState; onDone: () => void }) {
  const s = props.state
  const [brightness, setBrightness] = useState(s.lighting?.brightness || 80)
  const [setpoint, setSetpoint] = useState(s.heating?.setpoint ?? 21)
  const [busy, setBusy] = useState(false)

  async function send(target: 'OŚWIETLENIE' | 'OGRZEWANIE', action: string, value?: number) {
    setBusy(true)
    const body = { target, action, value }
    try {
      let r
      try {
        r = await post(`/rooms/${s.roomId}/commands`, body)
      } catch (e) {
        if (e instanceof ApiError && e.code === 'ROOM_IN_AUTO_MODE') {
          if (!window.confirm(`${e.message}\n\nKontynuować?`)) return
          r = await post(`/rooms/${s.roomId}/commands`, { ...body, switchToManual: true })
        } else throw e
      }
      if (r.unconfirmedDevices.length) toast(`Siłownik ${r.unconfirmedDevices.join(', ')} nie potwierdził polecenia.`, 'warn')
      else toast('Polecenie wykonane i potwierdzone przez siłownik.', 'ok')
      props.onDone()
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="direct-control">
      {s.mode === 'AUTOMATYCZNY' && <div className="muted small">Pomieszczenie pracuje automatycznie – ręczne polecenie przełączy je w tryb manualny.</div>}
      {s.lighting && (
        <div className="control-row">
          <span className="control-label">Oświetlenie</span>
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OŚWIETLENIE', 'WŁĄCZ')}>Włącz</button>
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OŚWIETLENIE', 'WYŁĄCZ')}>Wyłącz</button>
          <input type="range" min={10} max={100} step={10} value={brightness} onChange={(e) => setBrightness(+e.target.value)} />
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OŚWIETLENIE', 'USTAW', brightness)}>Ustaw {brightness}%</button>
        </div>
      )}
      {s.heating && (
        <div className="control-row">
          <span className="control-label">Ogrzewanie</span>
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OGRZEWANIE', 'WŁĄCZ')}>Włącz</button>
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OGRZEWANIE', 'WYŁĄCZ')}>Wyłącz</button>
          <input type="number" min={10} max={30} step={0.5} value={setpoint} onChange={(e) => setSetpoint(+e.target.value)} className="num" />
          <button className="btn btn-sm" disabled={busy} onClick={() => send('OGRZEWANIE', 'USTAW', setpoint)}>Ustaw °C</button>
        </div>
      )}
    </div>
  )
}
