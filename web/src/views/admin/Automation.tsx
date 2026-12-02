// UC-09 Konfiguruj harmonogramy i progi: profile nastaw, harmonogramy z okresami, przypisanie do pomieszczeń.
import { useEffect, useState } from 'react'
import { del, get, post, put } from '../../api'
import { Chip, Field, toast, toastError, useLoad } from '../../components/ui'
import type { Building, Period, Profile, RoomSummary, Schedule } from '../../types'

const DAYS = ['PN', 'WT', 'ŚR', 'CZ', 'PT', 'SO', 'ND']
const KIND_LABEL = { GODZINY_PRACY: 'Godziny pracy', DOZWOLONY_RUCH: 'Dozwolony ruch' }

export function Automation() {
  const profiles = useLoad(() => get<Profile[]>('/setting-profiles'), [])
  const schedules = useLoad(() => get<Schedule[]>('/schedules'), [])
  const reloadAll = () => {
    profiles.reload()
    schedules.reload()
  }
  return (
    <div className="page">
      <div className="page-head">
        <h2>Harmonogramy i progi</h2>
        <span className="muted">Profile nastaw automatyki, harmonogramy godzin pracy i dozwolonego ruchu, zasady powrotu z trybu manualnego.</span>
      </div>
      <Profiles profiles={profiles.data ?? []} onChange={reloadAll} />
      <Schedules schedules={schedules.data ?? []} profiles={profiles.data ?? []} onChange={reloadAll} />
      <RoomAssignment schedules={schedules.data ?? []} profiles={profiles.data ?? []} />
    </div>
  )
}

function Profiles(props: { profiles: Profile[]; onChange: () => void }) {
  const [rows, setRows] = useState<Profile[]>([])
  useEffect(() => setRows(props.profiles), [props.profiles])
  const upd = (i: number, patch: Partial<Profile>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  async function save(p: Profile) {
    try {
      const body = { name: p.name, temperature: p.temperature, hysteresis: p.hysteresis, lightOffAfterMin: p.lightOffAfterMin, isDefault: p.isDefault }
      if (p.profileId) await put(`/setting-profiles/${p.profileId}`, body)
      else await post('/setting-profiles', body)
      toast(`Zapisano profil „${p.name}”.`, 'ok')
      props.onChange()
    } catch (e) {
      toastError(e)
    }
  }
  return (
    <section className="card">
      <h3>Profile nastaw automatyki</h3>
      <table className="table compact">
        <thead>
          <tr><th>Nazwa</th><th>Temperatura zadana [°C]</th><th>Histereza [°C]</th><th>Wyłącz światło po [min] bez ruchu</th><th>Domyślny</th><th>Użycie</th><th></th></tr>
        </thead>
        <tbody>
          {rows.map((p, i) => (
            <tr key={p.profileId || `new${i}`}>
              <td><input value={p.name} onChange={(e) => upd(i, { name: e.target.value })} /></td>
              <td><input className="num" type="number" step={0.5} value={p.temperature} onChange={(e) => upd(i, { temperature: +e.target.value })} /></td>
              <td><input className="num" type="number" step={0.1} value={p.hysteresis} onChange={(e) => upd(i, { hysteresis: +e.target.value })} /></td>
              <td><input className="num" type="number" value={p.lightOffAfterMin} onChange={(e) => upd(i, { lightOffAfterMin: +e.target.value })} /></td>
              <td><input type="radio" name="default-profile" checked={p.isDefault} onChange={() => setRows((rs) => rs.map((r, j) => ({ ...r, isDefault: j === i })))} /></td>
              <td className="small muted">{p.profileId ? `${p.roomCount} pom., ${p.periodCount} okr.` : 'nowy'}</td>
              <td className="nowrap">
                <button className="btn btn-sm btn-primary" onClick={() => save(p)}>Zapisz</button>{' '}
                {p.profileId > 0 && !p.isDefault && (
                  <button className="btn btn-sm" onClick={() => window.confirm(`Usunąć profil „${p.name}”?`) && del(`/setting-profiles/${p.profileId}`).then(props.onChange).catch(toastError)}>Usuń</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button className="btn btn-sm" onClick={() => setRows((rs) => [...rs, { profileId: 0, name: 'Nowy profil', temperature: 20, hysteresis: 0.5, lightOffAfterMin: 10, isDefault: false, roomCount: 0, periodCount: 0 }])}>+ Dodaj profil</button>
    </section>
  )
}

function Schedules(props: { schedules: Schedule[]; profiles: Profile[]; onChange: () => void }) {
  const [editing, setEditing] = useState<Schedule | null>(null)
  useEffect(() => {
    if (editing && editing.scheduleId) {
      const fresh = props.schedules.find((s) => s.scheduleId === editing.scheduleId)
      if (fresh) setEditing(fresh)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.schedules])

  async function save(s: Schedule) {
    try {
      const body = { name: s.name, kind: s.kind, periods: s.periods.map((p) => ({ days: p.days, timeFrom: p.timeFrom, timeTo: p.timeTo, profileId: p.profileId })) }
      const out = s.scheduleId ? await put<Schedule>(`/schedules/${s.scheduleId}`, body) : await post<Schedule>('/schedules', body)
      setEditing(out)
      toast(`Zapisano harmonogram „${out.name}”.`, 'ok')
      props.onChange()
    } catch (e) {
      toastError(e)
    }
  }
  const setP = (i: number, patch: Partial<Period>) => editing && setEditing({ ...editing, periods: editing.periods.map((p, j) => (j === i ? { ...p, ...patch } : p)) })

  return (
    <section className="card">
      <h3>Harmonogramy</h3>
      <div className="split">
        <div className="list-col">
          {props.schedules.map((s) => (
            <button key={s.scheduleId} className={`list-item ${editing?.scheduleId === s.scheduleId ? 'on' : ''}`} onClick={() => setEditing(s)}>
              <div className="strong">{s.name}</div>
              <div className="muted small">{KIND_LABEL[s.kind]} · okresów: {s.periods.length} · pomieszczeń: {s.roomCount}</div>
            </button>
          ))}
          <button className="btn btn-sm" onClick={() => setEditing({ scheduleId: 0, name: 'Nowy harmonogram', kind: 'GODZINY_PRACY', roomCount: 0, periods: [] })}>+ Nowy harmonogram</button>
        </div>
        <div className="grow">
          {!editing ? (
            <div className="muted">Wybierz harmonogram z listy.</div>
          ) : (
            <>
              <div className="row">
                <Field label="Nazwa"><input value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></Field>
                <Field label="Rodzaj">
                  <select value={editing.kind} onChange={(e) => setEditing({ ...editing, kind: e.target.value as Schedule['kind'] })}>
                    <option value="GODZINY_PRACY">Godziny pracy (steruje ogrzewaniem i oświetleniem)</option>
                    <option value="DOZWOLONY_RUCH">Dozwolony ruch (poza okresami – alarm)</option>
                  </select>
                </Field>
              </div>
              <table className="table compact">
                <thead>
                  <tr><th>Dni tygodnia</th><th>Od</th><th>Do</th>{editing.kind === 'GODZINY_PRACY' && <th>Profil nastaw</th>}<th></th></tr>
                </thead>
                <tbody>
                  {editing.periods.map((p, i) => (
                    <tr key={i}>
                      <td className="days">
                        {DAYS.map((d) => (
                          <label key={d} className={`day ${p.days.includes(d) ? 'on' : ''}`}>
                            <input type="checkbox" checked={p.days.includes(d)} onChange={() => setP(i, { days: p.days.includes(d) ? p.days.filter((x) => x !== d) : [...p.days, d] })} />
                            {d}
                          </label>
                        ))}
                      </td>
                      <td><input type="time" value={p.timeFrom} onChange={(e) => setP(i, { timeFrom: e.target.value })} /></td>
                      <td><input type="time" value={p.timeTo} onChange={(e) => setP(i, { timeTo: e.target.value })} /></td>
                      {editing.kind === 'GODZINY_PRACY' && (
                        <td>
                          <select value={p.profileId ?? ''} onChange={(e) => setP(i, { profileId: e.target.value ? +e.target.value : null })}>
                            <option value="">— domyślny pomieszczenia —</option>
                            {props.profiles.map((x) => <option key={x.profileId} value={x.profileId}>{x.name} ({x.temperature} °C)</option>)}
                          </select>
                        </td>
                      )}
                      <td><button className="btn btn-sm" onClick={() => setEditing({ ...editing, periods: editing.periods.filter((_, j) => j !== i) })}>Usuń</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="btn-row">
                <button className="btn btn-sm" onClick={() => setEditing({ ...editing, periods: [...editing.periods, { days: ['PN', 'WT', 'ŚR', 'CZ', 'PT'], timeFrom: '08:00', timeTo: '16:00', profileId: props.profiles[0]?.profileId ?? null }] })}>+ Okres</button>
                <span className="grow" />
                {editing.scheduleId > 0 && (
                  <button className="btn btn-sm btn-danger-outline" onClick={() => window.confirm(`Usunąć harmonogram „${editing.name}”? Pomieszczenia stracą przypisanie.`) && del(`/schedules/${editing.scheduleId}`).then(() => { setEditing(null); props.onChange() }).catch(toastError)}>Usuń harmonogram</button>
                )}
                <button className="btn btn-sm btn-primary" onClick={() => save(editing)}>Zapisz harmonogram</button>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  )
}

function RoomAssignment(props: { schedules: Schedule[]; profiles: Profile[] }) {
  const building = useLoad(() => get<Building>('/building'), [])
  const [floorId, setFloorId] = useState<number | null>(null)
  const rooms = useLoad(() => (floorId ? get<RoomSummary[]>(`/rooms?floorId=${floorId}&draft=true`) : Promise.resolve([])), [floorId])
  useEffect(() => {
    if (!floorId && building.data?.floors.length) setFloorId(building.data.floors[0].floorId)
  }, [building.data, floorId])

  async function patch(r: RoomSummary, body: Record<string, unknown>) {
    try {
      const out = await put<RoomSummary>(`/rooms/${r.roomId}`, body)
      rooms.setData((rooms.data ?? []).map((x) => (x.roomId === r.roomId ? out : x)))
      toast(`Zapisano: ${r.number}.`, 'ok')
    } catch (e) {
      toastError(e)
    }
  }
  const work = props.schedules.filter((s) => s.kind === 'GODZINY_PRACY')
  const motion = props.schedules.filter((s) => s.kind === 'DOZWOLONY_RUCH')
  return (
    <section className="card">
      <h3>Przypisanie do pomieszczeń</h3>
      <div className="tabs">
        {building.data?.floors.map((f) => <button key={f.floorId} className={f.floorId === floorId ? 'tab on' : 'tab'} onClick={() => setFloorId(f.floorId)}>{f.name}</button>)}
      </div>
      <table className="table compact">
        <thead>
          <tr><th>Pomieszczenie</th><th>Lokal</th><th>Godziny pracy</th><th>Dozwolony ruch</th><th>Profil domyślny</th><th>Powrót do auto po [min]</th><th>Na początku okresu</th></tr>
        </thead>
        <tbody>
          {(rooms.data ?? []).map((r) => (
            <tr key={r.roomId}>
              <td>{r.number} {r.name} {!r.active && <Chip tone="orange">szkic</Chip>}</td>
              <td className="small">{r.unit?.number ?? 'wspólna'}</td>
              <td>
                <select value={r.workScheduleId ?? ''} onChange={(e) => patch(r, { workScheduleId: e.target.value ? +e.target.value : null })}>
                  <option value="">— brak —</option>
                  {work.map((s) => <option key={s.scheduleId} value={s.scheduleId}>{s.name}</option>)}
                </select>
              </td>
              <td>
                <select value={r.motionScheduleId ?? ''} onChange={(e) => patch(r, { motionScheduleId: e.target.value ? +e.target.value : null })}>
                  <option value="">— zawsze dozwolony —</option>
                  {motion.map((s) => <option key={s.scheduleId} value={s.scheduleId}>{s.name}</option>)}
                </select>
              </td>
              <td>
                <select value={r.defaultProfileId ?? ''} onChange={(e) => patch(r, { defaultProfileId: e.target.value ? +e.target.value : null })}>
                  {props.profiles.map((p) => <option key={p.profileId} value={p.profileId}>{p.name}</option>)}
                </select>
              </td>
              <td>
                <input className="num" type="number" min={0} defaultValue={r.returnAfterMin ?? 0} onBlur={(e) => +e.target.value !== (r.returnAfterMin ?? 0) && patch(r, { returnAfterMin: +e.target.value })} />
              </td>
              <td><input type="checkbox" checked={r.returnAtPeriodStart} onChange={(e) => patch(r, { returnAtPeriodStart: e.target.checked })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="muted small">0 min = bez powrotu po czasie. Tryb manualny kończy się w chwili wcześniejszego z terminów.</div>
    </section>
  )
}
