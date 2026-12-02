// Diagnostyka łączności urządzeń (cel serwisu z rozdz. 1.3; UC-08, UC-13).
import { useState } from 'react'
import { get, post, put, qs } from '../../api'
import { Chip, stateTone, toast, toastError, useDebounced, useLoad } from '../../components/ui'
import { useEvents } from '../../events'
import { ago, CONN_LABEL, KIND_LABEL, sensorValue } from '../../format'
import type { Building, Device } from '../../types'

export function Devices() {
  const [filters, setFilters] = useState({ floorId: '', connectionState: '', kind: '' })
  const building = useLoad(() => get<Building>('/building'), [])
  const list = useLoad(() => get<Device[]>(`/devices${qs(filters)}`), [filters])
  const [busy, setBusy] = useState<string | null>(null)
  const reloadSoon = useDebounced(list.reload, 1500)
  useEvents((m) => (m.type === 'device.connection' || m.type === 'config.activated') && reloadSoon())

  async function test(d: Device) {
    setBusy(d.deviceId)
    try {
      const r = await post(`/devices/${d.deviceId}/test`)
      toast(`${d.deviceId}: ${r.result === 'AKTYWNE' ? 'odpowiada' : 'brak odpowiedzi'}`, r.result === 'AKTYWNE' ? 'ok' : 'error')
      list.reload()
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(null)
    }
  }

  const counts = (list.data ?? []).reduce<Record<string, number>>((a, d) => ({ ...a, [d.connectionState]: (a[d.connectionState] ?? 0) + 1 }), {})
  const set = (k: keyof typeof filters) => (e: { target: { value: string } }) => setFilters({ ...filters, [k]: e.target.value })
  return (
    <div className="page">
      <div className="page-head">
        <h2>Urządzenia – diagnostyka łączności</h2>
        <span className="muted">
          {Object.entries(counts).map(([k, v]) => `${CONN_LABEL[k]}: ${v}`).join(' · ')}
        </span>
      </div>
      <div className="filters">
        <label>Kondygnacja
          <select value={filters.floorId} onChange={set('floorId')}>
            <option value="">wszystkie</option>
            {building.data?.floors.map((f) => <option key={f.floorId} value={f.floorId}>{f.name}</option>)}
          </select>
        </label>
        <label>Stan łączności
          <select value={filters.connectionState} onChange={set('connectionState')}>
            <option value="">wszystkie</option>
            {Object.entries(CONN_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>Rodzaj
          <select value={filters.kind} onChange={set('kind')}>
            <option value="">wszystkie</option>
            {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Identyfikator</th>
            <th>Rodzaj</th>
            <th>Lokalizacja</th>
            <th>Adres sieciowy</th>
            <th>Interfejs</th>
            <th>Łączność</th>
            <th>Ostatni kontakt</th>
            <th>Wartość</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {(list.data ?? []).map((d) => (
            <tr key={d.deviceId} className={!d.active ? 'draft-row' : ''}>
              <td><code>{d.deviceId}</code></td>
              <td className="small">{KIND_LABEL[d.kind]}</td>
              <td className="small">{d.location}</td>
              <td className="small mono">{d.address}</td>
              <td className="small">{d.interfaceType}</td>
              <td><Chip tone={stateTone(d.connectionState)}>{CONN_LABEL[d.connectionState]}</Chip>{!d.active && <Chip tone="orange">szkic</Chip>}</td>
              <td className="small">{ago(d.lastContact)}</td>
              <td className="small">
                {['TEMPERATURA', 'RUCH', 'DYM'].includes(d.kind)
                  ? sensorValue(d.kind, d.value, d.unit)
                  : d.kind === 'OŚWIETLENIE'
                    ? d.on ? `${d.brightness}%` : 'wył.'
                    : `${d.setpoint ?? '—'} °C, zawór ${d.valveOpening}%`}
              </td>
              <td className="nowrap">
                <button className="btn btn-sm" disabled={!d.active || busy === d.deviceId} onClick={() => test(d)}>{busy === d.deviceId ? 'Test…' : 'Test'}</button>{' '}
                <button className="btn btn-sm" onClick={() => put(`/devices/${d.deviceId}/service`, { inService: d.connectionState !== 'W_SERWISIE' }).then(list.reload).catch(toastError)}>
                  {d.connectionState === 'W_SERWISIE' ? 'Koniec serwisu' : 'Serwis'}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
