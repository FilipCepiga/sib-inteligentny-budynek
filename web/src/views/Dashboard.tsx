// Pulpit – stan budynku w skrócie: alarmy, tryby pracy, łączność urządzeń, temperatury (dane z UC-01 i UC-15).
import { useEffect, useMemo } from 'react'
import { get, qs } from '../api'
import { Icon, type IconName } from '../components/Icon'
import { Chip, Countdown, stateTone, useDebounced, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { ago, fmtTime, KIND_LABEL } from '../format'
import type { Alarm, Building, Device, Role, RoomSummary } from '../types'

const STATUS_COLORS: [string, string, string][] = [
  ['NORMALNY', 'var(--accent)', 'Normalny'],
  ['MANUALNY', 'var(--orange)', 'Manualny'],
  ['BRAK_ŁĄCZNOŚCI', 'var(--gray)', 'Brak łączności'],
  ['ALARM', 'var(--red)', 'Alarm'],
]

function Kpi(props: { icon: IconName; color: string; label: string; value: string | number; sub: string; alert?: boolean; href: string }) {
  return (
    <button className={`kpi ${props.alert ? 'alert' : ''}`} onClick={() => (location.hash = props.href)}>
      <span className="kpi-head">
        <span className="kpi-icon" style={{ background: props.color }}>
          <Icon name={props.icon} size={16} strokeWidth={2} />
        </span>
        {props.label}
      </span>
      <span className="kpi-value">{props.value}</span>
      <span className="kpi-sub">{props.sub}</span>
    </button>
  )
}

export function Dashboard(props: { role: Role }) {
  const devicesHref = props.role === 'ADMINISTRATOR' ? '#/konfiguracja/urzadzenia' : '#/konsola'
  const building = useLoad(() => get<Building>('/building'), [])
  const rooms = useLoad(() => get<RoomSummary[]>('/rooms'), [])
  const alarms = useLoad(() => get<Alarm[]>('/alarms'), [])
  const offline = useLoad(() => get<Device[]>(`/devices${qs({ connectionState: 'NIEDOSTĘPNE' })}`), [])

  const reload = useDebounced(() => {
    rooms.reload()
    alarms.reload()
    offline.reload()
  }, 600)
  useEvents((m) => {
    if (m.type.startsWith('alarm.') || m.type === 'room.changed' || m.type === 'device.connection' || m.type === 'config.activated') reload()
  })
  useEffect(() => {
    const id = setInterval(reload, 30000)
    return () => clearInterval(id)
  }, [reload])

  const stats = useMemo(() => {
    const rs = rooms.data ?? []
    const temps = rs.map((r) => r.temperature).filter((t): t is number => t !== null)
    const avg = temps.length ? temps.reduce((a, b) => a + b, 0) / temps.length : null
    const coldest = rs.filter((r) => r.temperature !== null).sort((a, b) => a.temperature! - b.temperature!)
    return {
      total: rs.length,
      manual: rs.filter((r) => r.mode === 'MANUALNY').length,
      avg,
      min: coldest[0] ?? null,
      max: coldest[coldest.length - 1] ?? null,
    }
  }, [rooms.data])

  const floors = useMemo(() => {
    const rs = rooms.data ?? []
    return (building.data?.floors ?? []).map((f) => {
      const fr = rs.filter((r) => r.floorId === f.floorId)
      const counts = Object.fromEntries(STATUS_COLORS.map(([s]) => [s, fr.filter((r) => r.status === s).length]))
      const t = fr.map((r) => r.temperature).filter((x): x is number => x !== null)
      return { ...f, total: fr.length, counts, avg: t.length ? t.reduce((a, b) => a + b, 0) / t.length : null }
    })
  }, [building.data, rooms.data])

  const act = alarms.data ?? []
  const unconfirmed = act.filter((a) => a.state === 'ZGŁOSZONY').length
  const off = offline.data ?? []
  const loading = !rooms.data || !alarms.data

  return (
    <div className="page">
      <div className="page-head">
        <h2>Pulpit</h2>
        <span className="muted">{building.data ? `${building.data.name} · ${building.data.address}` : ''}</span>
      </div>

      <div className="kpis">
        <Kpi
          icon="alert"
          color={act.length ? 'var(--red)' : 'var(--green)'}
          label="Aktywne alarmy"
          value={loading ? '–' : act.length}
          sub={act.length ? `${unconfirmed} niepotwierdzonych` : 'Wszystko w porządku'}
          alert={act.length > 0}
          href="#/konsola"
        />
        <Kpi icon="hand" color="var(--orange)" label="Tryb manualny" value={loading ? '–' : stats.manual} sub={`z ${stats.total} pomieszczeń`} href="#/konsola" />
        <Kpi
          icon="wifiOff"
          color="var(--gray)"
          label="Bez łączności"
          value={offline.data ? off.length : '–'}
          sub={off.length ? 'urządzeń niedostępnych' : 'Wszystkie urządzenia aktywne'}
          href={devicesHref}
        />
        <Kpi
          icon="thermometer"
          color="var(--accent)"
          label="Średnia temperatura"
          value={stats.avg !== null ? `${stats.avg.toFixed(1)}°` : '–'}
          sub={stats.min && stats.max ? `od ${stats.min.temperature!.toFixed(1)}° do ${stats.max.temperature!.toFixed(1)}°` : 'brak odczytów'}
          href="#/konsola"
        />
      </div>

      <div className="dash-grid">
        <div className="dash-col">
          <section className="card">
            <div className="card-head">
              <h3>Aktywne alarmy</h3>
              <a className="link small" href="#/konsola">Otwórz konsolę</a>
            </div>
            {loading && [0, 1, 2].map((i) => <div key={i} className="skeleton skeleton-line" />)}
            {!loading && act.length === 0 && (
              <div className="empty">
                <span className="empty-icon" style={{ color: 'var(--green)' }}><Icon name="check" size={24} /></span>
                Brak aktywnych alarmów
              </div>
            )}
            {act.map((a) => (
              <div key={a.alarmId} className="list-row" onClick={() => (location.hash = `#/konsola?alarm=${encodeURIComponent(a.alarmId)}`)}>
                <span className="row-icon" style={{ background: 'var(--red-bg)', color: 'var(--red)' }}>
                  <Icon name={a.type === 'DYM' ? 'flame' : a.type === 'UTRATA_ŁĄCZNOŚCI' ? 'wifiOff' : 'alert'} />
                </span>
                <div className="row-main">
                  <div className="row-title">{a.typeLabel}</div>
                  <div className="row-sub">{a.location} · wykryto {fmtTime(a.detectedAt, true)}</div>
                </div>
                {a.state === 'ZGŁOSZONY' ? <Countdown deadline={a.reactionDeadline} /> : <Chip tone={stateTone(a.state)}>{a.state}</Chip>}
              </div>
            ))}
          </section>

          <section className="card">
            <div className="card-head">
              <h3>Kondygnacje</h3>
            </div>
            {floors.map((f) => (
              <div key={f.floorId} className="floor-row">
                <div className="floor-row-head">
                  <span className="strong">{f.name}</span>
                  <span className="muted small">
                    {f.total} pomieszczeń{f.avg !== null ? ` · śr. ${f.avg.toFixed(1)} °C` : ''}
                  </span>
                </div>
                <div className="stackbar">
                  {STATUS_COLORS.map(([s, c]) =>
                    f.counts[s] ? <span key={s} style={{ flex: f.counts[s], background: c }} title={`${s}: ${f.counts[s]}`} /> : null,
                  )}
                </div>
              </div>
            ))}
            {floors.length > 0 && (
              <div className="stack-legend">
                {STATUS_COLORS.map(([s, c, label]) => (
                  <span key={s}><span className="dot" style={{ background: c }} />{label}</span>
                ))}
              </div>
            )}
          </section>
        </div>

        <div className="dash-col">
          <section className="card">
            <div className="card-head">
              <h3>Temperatura</h3>
            </div>
            <div className="temp-scale">
              <div>
                <div className="muted small">Najzimniej</div>
                <div className="big-number">{stats.min ? `${stats.min.temperature!.toFixed(1)}°` : '–'}</div>
                <div className="muted small">{stats.min?.number ?? ''}</div>
              </div>
              <div>
                <div className="muted small">Średnio</div>
                <div className="big-number">{stats.avg !== null ? `${stats.avg.toFixed(1)}°` : '–'}</div>
                <div className="muted small">{stats.total} pom.</div>
              </div>
              <div>
                <div className="muted small">Najcieplej</div>
                <div className="big-number">{stats.max ? `${stats.max.temperature!.toFixed(1)}°` : '–'}</div>
                <div className="muted small">{stats.max?.number ?? ''}</div>
              </div>
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h3>Urządzenia bez łączności</h3>
              <span className="count-badge">{off.length}</span>
            </div>
            {offline.data && off.length === 0 && <div className="muted small pad">Wszystkie urządzenia odpowiadają.</div>}
            {off.slice(0, 8).map((d) => (
              <div key={d.deviceId} className="list-row" onClick={() => d.roomId && (location.hash = `#/konsola?room=${d.roomId}&floor=${d.floorId}`)}>
                <span className="row-icon" style={{ background: 'var(--gray-bg)', color: 'var(--gray)' }}>
                  <Icon name="wifiOff" />
                </span>
                <div className="row-main">
                  <div className="row-title">{KIND_LABEL[d.kind] ?? d.kind}</div>
                  <div className="row-sub">{d.location} · {d.deviceId}</div>
                </div>
                <span className="muted small nowrap">{ago(d.lastContact)}</span>
              </div>
            ))}
            {off.length > 8 && <a className="link small" href={devicesHref}>i {off.length - 8} więcej…</a>}
          </section>
        </div>
      </div>
    </div>
  )
}
