// Edytor planu 2D (Rys. 15) – UC-07 struktura budynku, UC-08/UC-12 urządzenia na planie.
import { PointerEvent as RPointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, del, get, post, put } from '../../api'
import { centroid, DeviceGlyph, planImageUrl } from '../../components/FloorPlan'
import { Chip, Field, Modal, stateTone, toast, toastError, useLoad } from '../../components/ui'
import { CONN_LABEL, fmtDateTime, KIND_LABEL } from '../../format'
import type { Building, Device, DeviceKind, Floor, Profile, RoomSummary, ValidationError } from '../../types'

type Pt = [number, number]
type Tool = 'select' | 'room' | 'device'
type Sel = { kind: 'room'; id: number } | { kind: 'device'; id: string } | { kind: 'new-room'; poly: Pt[] } | null
interface UnitDto { unitId: number; number: string; name: string; roomCount: number }

const PALETTE = ['#cfe0f3', '#d8ecd2', '#f6e3c6', '#e5d8f0', '#f3d3d8', '#d3ecec', '#ece6c6', '#dde3ea']
const KINDS: DeviceKind[] = ['TEMPERATURA', 'RUCH', 'DYM', 'OŚWIETLENIE', 'OGRZEWANIE']
const snapGrid = (v: number) => Math.round(v * 4) / 4

export function PlanEditor() {
  const building = useLoad(() => get<Building>('/building'), [])
  const [floorId, setFloorId] = useState<number | null>(null)
  const floor = useLoad(() => (floorId ? get<Floor>(`/floors/${floorId}?draft=true`) : Promise.resolve(null)), [floorId])
  const units = useLoad(() => get<UnitDto[]>('/units'), [])
  const profiles = useLoad(() => get<Profile[]>('/setting-profiles'), [])
  const [tool, setTool] = useState<Tool>('select')
  const [devKind, setDevKind] = useState<DeviceKind>('TEMPERATURA')
  const [points, setPoints] = useState<Pt[]>([])
  const [hover, setHover] = useState<Pt | null>(null)
  const [sel, setSel] = useState<Sel>(null)
  const [drag, setDrag] = useState<{ kind: 'device'; id: string; p: Pt } | { kind: 'vertex'; roomId: number; i: number; poly: Pt[] } | null>(null)
  const [errors, setErrors] = useState<ValidationError[] | null>(null)
  const [dialog, setDialog] = useState<'floor' | 'dims' | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (floorId === null && building.data?.floors.length) setFloorId(building.data.floors[0].floorId)
  }, [building.data, floorId])

  const f = floor.data
  const unitColor = useMemo(() => {
    const m = new Map<number, string>()
    units.data?.forEach((u, i) => m.set(u.unitId, PALETTE[i % PALETTE.length]))
    return m
  }, [units.data])
  const errorRooms = new Set((errors ?? []).flatMap((e) => e.roomIds ?? []))
  const errorDevices = new Set((errors ?? []).map((e) => e.deviceId).filter(Boolean) as string[])

  function refresh() {
    floor.reload()
    building.reload()
  }

  // ------------------------------------------------------------ współrzędne
  function toPlan(e: { clientX: number; clientY: number }): Pt {
    const svg = svgRef.current!
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse())
    return [p.x, p.y]
  }
  function snap(p: Pt, exclude?: number): Pt {
    // przyciąganie do wierzchołków sąsiednich pomieszczeń (wspólne ściany), inaczej do siatki 0,25 m
    let best: Pt | null = null
    let bd = 0.45
    f?.rooms.forEach((r) => {
      if (r.roomId === exclude) return
      r.polygon.forEach((v) => {
        const dd = Math.hypot(v[0] - p[0], v[1] - p[1])
        if (dd < bd) {
          bd = dd
          best = [v[0], v[1]]
        }
      })
    })
    const out: Pt = best ?? [snapGrid(p[0]), snapGrid(p[1])]
    if (f) {
      out[0] = Math.min(Math.max(out[0], 0), f.plan.width)
      out[1] = Math.min(Math.max(out[1], 0), f.plan.height)
    }
    return out
  }

  // ------------------------------------------------------------ rysowanie obrysu (krok 4)
  function finishPolygon(poly = points) {
    if (poly.length < 3) return toast('Obrys musi mieć co najmniej 3 wierzchołki.', 'warn')
    setSel({ kind: 'new-room', poly })
    setPoints([])
    setTool('select')
  }

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === 'INPUT' || (e.target as HTMLElement)?.tagName === 'TEXTAREA') return
      if (e.key === 'Escape') {
        setPoints([])
        setSel(null)
      } else if (e.key === 'Enter' && points.length) finishPolygon()
      else if (e.key === 'Backspace' && points.length) setPoints((p) => p.slice(0, -1))
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  })

  async function onBackground(e: RPointerEvent<SVGSVGElement>) {
    if (!f) return
    const raw = toPlan(e)
    if (tool === 'room') {
      const p = snap(raw)
      if (points.length >= 3 && Math.hypot(p[0] - points[0][0], p[1] - points[0][1]) < 0.4) return finishPolygon()
      setPoints((ps) => [...ps, p])
    } else if (tool === 'device') {
      const p: Pt = [Math.round(raw[0] * 10) / 10, Math.round(raw[1] * 10) / 10]
      try {
        const d = await post<Device>('/devices', { floorId: f.floorId, kind: devKind, x: p[0], y: p[1] })
        toast(`Dodano ${KIND_LABEL[d.kind].toLowerCase()} ${d.deviceId} (szkic).`, 'ok')
        setSel({ kind: 'device', id: d.deviceId })
        refresh()
      } catch (err) {
        toastError(err)
      }
    } else setSel(null)
  }

  function onMove(e: RPointerEvent<SVGSVGElement>) {
    const raw = toPlan(e)
    if (drag?.kind === 'device') setDrag({ ...drag, p: [Math.round(raw[0] * 10) / 10, Math.round(raw[1] * 10) / 10] })
    else if (drag?.kind === 'vertex') {
      const poly = drag.poly.map((v, i) => (i === drag.i ? snap(raw, drag.roomId) : v)) as Pt[]
      setDrag({ ...drag, poly })
    } else if (tool === 'room') setHover(snap(raw))
  }

  async function onUp() {
    const d = drag
    setDrag(null)
    if (!d) return
    try {
      if (d.kind === 'device') {
        const dev = f?.devices.find((x) => x.deviceId === d.id)
        if (dev && (dev.x !== d.p[0] || dev.y !== d.p[1])) await put(`/devices/${d.id}`, { x: d.p[0], y: d.p[1] })
      } else await put(`/rooms/${d.roomId}`, { polygon: d.poly })
    } catch (err) {
      toastError(err)
    }
    refresh()
  }

  // ------------------------------------------------------------ kondygnacje i rzut
  async function uploadPlan(file: File) {
    if (!f) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('width', String(f.plan.width))
    fd.append('height', String(f.plan.height))
    try {
      await put(`/floors/${f.floorId}/plan`, fd)
      toast('Wczytano rzut kondygnacji.', 'ok')
      refresh()
    } catch (e) {
      toastError(e)
    }
  }

  async function validate(activate: boolean) {
    try {
      if (activate) {
        const r = await post('/configuration/activate')
        setErrors([])
        toast(`Konfiguracja aktywna (nowe: pomieszczenia ${r.activated.rooms}, urządzenia ${r.activated.devices}). Plan widoczny na konsoli.`, 'ok')
      } else {
        const r = await post<{ valid: boolean; errors: ValidationError[] }>('/configuration/validate')
        setErrors(r.errors)
        if (r.valid) toast('Konfiguracja poprawna.', 'ok')
      }
      refresh()
    } catch (e) {
      if (e instanceof ApiError && e.code === 'CONFIGURATION_INVALID') {
        setErrors(e.details?.errors ?? [])
        toast(e.message, 'error')
        refresh()
      } else toastError(e)
    }
  }

  const selRoom = sel?.kind === 'room' ? f?.rooms.find((r) => r.roomId === sel.id) : undefined
  const selDev = sel?.kind === 'device' ? f?.devices.find((d) => d.deviceId === sel.id) : undefined

  return (
    <div className="editor">
      <div className="editor-toolbar">
        <div className="tabs">
          {building.data?.floors.map((x) => (
            <button key={x.floorId} className={x.floorId === floorId ? 'tab on' : 'tab'} onClick={() => { setFloorId(x.floorId); setSel(null); setPoints([]) }}>
              {x.name}
              {!x.active && <span className="draft-mark">szkic</span>}
            </button>
          ))}
          <button className="tab" onClick={() => setDialog('floor')}>+ Kondygnacja</button>
        </div>
        <div className="toolbar-row">
          <div className="segmented">
            <button className={tool === 'select' ? 'on' : ''} onClick={() => { setTool('select'); setPoints([]) }}>Zaznacz / przesuń</button>
            <button className={tool === 'room' ? 'on' : ''} onClick={() => { setTool('room'); setSel(null) }}>Obrys pomieszczenia</button>
            <button className={tool === 'device' ? 'on' : ''} onClick={() => { setTool('device'); setPoints([]) }}>Urządzenie</button>
          </div>
          {tool === 'device' && (
            <select value={devKind} onChange={(e) => setDevKind(e.target.value as DeviceKind)}>
              {KINDS.map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
          )}
          <span className="sep" />
          <button className="btn btn-sm" onClick={() => fileRef.current?.click()} disabled={!f}>Wczytaj rzut…</button>
          <input ref={fileRef} type="file" hidden accept=".png,.jpg,.jpeg,.svg" onChange={(e) => { const file = e.target.files?.[0]; if (file) uploadPlan(file); e.target.value = '' }} />
          <button className="btn btn-sm" onClick={() => setDialog('dims')} disabled={!f}>Narysuj rzut</button>
          <span className="grow" />
          <button className="btn btn-sm" onClick={() => validate(false)}>Sprawdź</button>
          <button className="btn btn-sm btn-primary" onClick={() => validate(true)}>Sprawdź i aktywuj</button>
        </div>
        {building.data?.configDirty && (
          <div className="draft-banner">Są zmiany w szkicu – konsola operatora pokazuje poprzednią konfigurację do czasu aktywacji.</div>
        )}
        <div className="muted small hint">
          {tool === 'room' && 'Klikaj wierzchołki obrysu (przyciąganie do siatki 0,25 m i do narożników sąsiednich pomieszczeń). Kliknij pierwszy punkt lub Enter, aby zamknąć; Backspace cofa punkt; Esc anuluje.'}
          {tool === 'device' && 'Kliknij wewnątrz pomieszczenia, aby umieścić urządzenie – zostanie automatycznie przypisane do pomieszczenia.'}
          {tool === 'select' && 'Kliknij pomieszczenie lub urządzenie, aby edytować. Przeciągaj urządzenia i narożniki zaznaczonego pomieszczenia.'}
        </div>
      </div>

      <div className="editor-main">
        <div className="editor-canvas">
          {f && (
            <svg
              ref={svgRef}
              className={`floorplan editing tool-${tool}`}
              viewBox={`-1 -1 ${f.plan.width + 2} ${f.plan.height + 2}`}
              onPointerDown={onBackground}
              onPointerMove={onMove}
              onPointerUp={onUp}
              onPointerLeave={() => setHover(null)}
            >
              <defs>
                <pattern id="grid1" width="1" height="1" patternUnits="userSpaceOnUse">
                  <path d="M1 0H0V1" fill="none" stroke="#e7ebf0" strokeWidth="0.03" />
                </pattern>
              </defs>
              <rect x={0} y={0} width={f.plan.width} height={f.plan.height} fill="url(#grid1)" stroke="#9aa6b2" strokeWidth={0.06} />
              {f.plan.imageUrl && (
                <image href={planImageUrl(f.plan.imageUrl)!} x={0} y={0} width={f.plan.width} height={f.plan.height} preserveAspectRatio="none" opacity={0.5} pointerEvents="none" />
              )}
              {[...Array(Math.floor(f.plan.width / 5) + 1)].map((_, i) => (
                <text key={i} x={i * 5} y={-0.3} fontSize={0.35} fill="#8b96a1" textAnchor="middle">{i * 5} m</text>
              ))}
              {f.rooms.map((r) => {
                const poly = drag?.kind === 'vertex' && drag.roomId === r.roomId ? drag.poly : r.polygon
                const [cx, cy] = centroid(poly)
                const selected = sel?.kind === 'room' && sel.id === r.roomId
                return (
                  <g
                    key={r.roomId}
                    onPointerDown={(e) => {
                      if (tool !== 'select') return
                      e.stopPropagation()
                      setSel({ kind: 'room', id: r.roomId })
                    }}
                    className="edit-room"
                  >
                    <polygon
                      points={poly.map((p) => p.join(',')).join(' ')}
                      fill={r.unit ? unitColor.get(r.unit.unitId) : '#eceff2'}
                      stroke={errorRooms.has(r.roomId) ? 'var(--red)' : selected ? 'var(--navy)' : '#6d7c8b'}
                      strokeWidth={selected || errorRooms.has(r.roomId) ? 0.12 : 0.06}
                      strokeDasharray={r.active ? undefined : '0.3 0.2'}
                      fillOpacity={0.85}
                    />
                    <text x={cx} y={cy - 0.1} textAnchor="middle" className="room-label">{r.number}</text>
                    <text x={cx} y={cy + 0.5} textAnchor="middle" className="room-sub">{r.unit ? r.unit.number : 'wspólna'}</text>
                    {selected &&
                      poly.map((v, i) => (
                        <rect
                          key={i}
                          x={v[0] - 0.18}
                          y={v[1] - 0.18}
                          width={0.36}
                          height={0.36}
                          className="vertex"
                          onPointerDown={(e) => {
                            e.stopPropagation()
                            ;(e.target as Element).setPointerCapture?.(e.pointerId)
                            setDrag({ kind: 'vertex', roomId: r.roomId, i, poly: poly as Pt[] })
                          }}
                        />
                      ))}
                  </g>
                )
              })}
              {f.devices.map((d) => {
                const p = drag?.kind === 'device' && drag.id === d.deviceId ? drag.p : [d.x, d.y]
                return (
                  <g
                    key={d.deviceId}
                    onPointerDown={(e) => {
                      if (tool !== 'select') return
                      e.stopPropagation()
                      setSel({ kind: 'device', id: d.deviceId })
                      setDrag({ kind: 'device', id: d.deviceId, p: [d.x, d.y] })
                    }}
                    className={errorDevices.has(d.deviceId) ? 'dev-error' : ''}
                  >
                    <DeviceGlyph d={{ ...d, x: p[0], y: p[1] }} selected={sel?.kind === 'device' && sel.id === d.deviceId} draft={!d.active} />
                  </g>
                )
              })}
              {sel?.kind === 'new-room' && (
                <polygon points={sel.poly.map((p) => p.join(',')).join(' ')} fill="#fff6d6" stroke="var(--orange)" strokeWidth={0.1} />
              )}
              {points.length > 0 && (
                <>
                  <polyline points={[...points, ...(hover ? [hover] : [])].map((p) => p.join(',')).join(' ')} fill="none" stroke="var(--orange)" strokeWidth={0.08} />
                  {points.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={i === 0 ? 0.22 : 0.12} fill={i === 0 ? 'var(--orange)' : '#fff'} stroke="var(--orange)" strokeWidth={0.05} />)}
                </>
              )}
              {tool === 'room' && hover && <circle cx={hover[0]} cy={hover[1]} r={0.1} fill="var(--orange)" pointerEvents="none" />}
            </svg>
          )}
        </div>

        <aside className="editor-side">
          {sel?.kind === 'new-room' && f && (
            <RoomForm key="new" floor={f} units={units.data ?? []} profiles={profiles.data ?? []} poly={sel.poly}
              onSaved={(r) => { setSel({ kind: 'room', id: r.roomId }); refresh() }} onCancel={() => setSel(null)} onUnits={units.reload} />
          )}
          {selRoom && f && (
            <RoomForm key={selRoom.roomId} floor={f} units={units.data ?? []} profiles={profiles.data ?? []} room={selRoom}
              onSaved={() => refresh()} onCancel={() => setSel(null)} onDeleted={() => { setSel(null); refresh() }} onUnits={units.reload} />
          )}
          {selDev && <DeviceForm key={selDev.deviceId} d={selDev} rooms={f?.rooms ?? []} onChanged={refresh} onDeleted={() => { setSel(null); refresh() }} />}
          {!sel && f && (
            <FloorForm key={f.floorId} f={f} onChanged={refresh} onDeleted={() => { setFloorId(null); setSel(null); building.reload() }} />
          )}
        </aside>
      </div>

      {errors && (
        <div className={`validation ${errors.length ? 'has-errors' : ''}`}>
          <strong>{errors.length ? `Błędy konfiguracji (${errors.length}) – konfiguracja zapisana jako szkic` : 'Walidacja: brak błędów'}</strong>
          <ul>
            {errors.map((e, i) => (
              <li key={i}>
                <button className="link" onClick={() => {
                  if (e.floorId && e.floorId !== floorId) setFloorId(e.floorId)
                  if (e.roomIds?.length) setSel({ kind: 'room', id: e.roomIds[0] })
                  else if (e.deviceId) setSel({ kind: 'device', id: e.deviceId })
                }}>{e.message}</button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {dialog === 'floor' && <NewFloorDialog onClose={() => setDialog(null)} onCreated={(id) => { setDialog(null); building.reload(); setFloorId(id) }} />}
      {dialog === 'dims' && f && <DimsDialog f={f} onClose={() => setDialog(null)} onDone={() => { setDialog(null); refresh() }} />}
    </div>
  )
}

// ---------------------------------------------------------------- formularz pomieszczenia (kroki 5–7, 4a, 6a)
function RoomForm(props: {
  floor: Floor
  units: UnitDto[]
  profiles: Profile[]
  room?: RoomSummary
  poly?: Pt[]
  onSaved: (r: RoomSummary) => void
  onCancel: () => void
  onDeleted?: () => void
  onUnits: () => void
}) {
  const r = props.room
  const suggested = useMemo(() => {
    const nums = props.floor.rooms.map((x) => +(x.number.match(/(\d+)$/)?.[1] ?? 0))
    return `pok${(nums.length ? Math.max(...nums) : 0) + 1}`
  }, [props.floor.rooms])
  const [number, setNumber] = useState(r?.number ?? suggested)
  const [name, setName] = useState(r?.name ?? '')
  const [unitId, setUnitId] = useState<string>(r?.unit ? String(r.unit.unitId) : '')
  const [profileId, setProfileId] = useState<string>(r?.defaultProfileId ? String(r.defaultProfileId) : String(props.profiles.find((p) => p.isDefault)?.profileId ?? ''))
  const [newUnit, setNewUnit] = useState<{ number: string; name: string } | null>(null)

  async function save() {
    try {
      const body = { number, name, unitId: unitId ? +unitId : null, defaultProfileId: profileId ? +profileId : null }
      const out = r
        ? await put<RoomSummary>(`/rooms/${r.roomId}`, body)
        : await post<RoomSummary>(`/floors/${props.floor.floorId}/rooms`, { ...body, polygon: props.poly })
      toast(r ? 'Zapisano pomieszczenie.' : `Dodano pomieszczenie ${out.number} (szkic).`, 'ok')
      props.onSaved(out)
    } catch (e) {
      toastError(e)
    }
  }
  async function remove() {
    if (!r || !window.confirm(`Usunąć pomieszczenie ${r.number}?`)) return
    try {
      await del(`/rooms/${r.roomId}`)
      toast('Usunięto pomieszczenie.', 'ok')
      props.onDeleted?.()
    } catch (e) {
      if (e instanceof ApiError && e.code === 'ROOM_HAS_DEVICES') toast(`${e.message} Urządzenia: ${e.details.deviceIds.join(', ')}`, 'error')
      else toastError(e)
    }
  }
  async function addUnit() {
    if (!newUnit) return
    try {
      const u = await post<UnitDto>('/units', newUnit)
      props.onUnits()
      setUnitId(String(u.unitId))
      setNewUnit(null)
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <div className="side-form">
      <h3>{r ? `Pomieszczenie ${r.number}` : 'Nowe pomieszczenie'}</h3>
      {r && !r.active && <Chip tone="orange">szkic – nieaktywne</Chip>}
      <Field label="Numer"><input value={number} onChange={(e) => setNumber(e.target.value)} /></Field>
      <Field label="Nazwa"><input value={name} placeholder="np. Biuro – open space" onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Lokal">
        <select value={unitId} onChange={(e) => (e.target.value === 'new' ? setNewUnit({ number: '', name: '' }) : setUnitId(e.target.value))}>
          <option value="">część wspólna</option>
          {props.units.map((u) => <option key={u.unitId} value={u.unitId}>{u.number} – {u.name}</option>)}
          <option value="new">+ Nowy lokal…</option>
        </select>
      </Field>
      {newUnit && (
        <div className="inline-box">
          <input placeholder="numer, np. L9" value={newUnit.number} onChange={(e) => setNewUnit({ ...newUnit, number: e.target.value })} />
          <input placeholder="nazwa najemcy" value={newUnit.name} onChange={(e) => setNewUnit({ ...newUnit, name: e.target.value })} />
          <div className="btn-row">
            <button className="btn btn-sm" onClick={() => setNewUnit(null)}>Anuluj</button>
            <button className="btn btn-sm btn-primary" disabled={!newUnit.number} onClick={addUnit}>Utwórz lokal</button>
          </div>
        </div>
      )}
      <Field label="Profil domyślny nastaw">
        <select value={profileId} onChange={(e) => setProfileId(e.target.value)}>
          {props.profiles.map((p) => <option key={p.profileId} value={p.profileId}>{p.name} ({p.temperature} °C)</option>)}
        </select>
      </Field>
      <div className="btn-row">
        {r && <button className="btn btn-sm btn-danger-outline" onClick={remove}>Usuń</button>}
        <span className="grow" />
        <button className="btn btn-sm" onClick={props.onCancel}>{r ? 'Zamknij' : 'Anuluj'}</button>
        <button className="btn btn-sm btn-primary" onClick={save} disabled={!number.trim()}>Zapisz</button>
      </div>
      {r && <div className="muted small">Obrys: {r.polygon.length} wierzchołków. Harmonogramy i zasady powrotu – w zakładce Harmonogramy.</div>}
    </div>
  )
}

// ---------------------------------------------------------------- formularz urządzenia (UC-08)
function DeviceForm(props: { d: Device; rooms: RoomSummary[]; onChanged: () => void; onDeleted: () => void }) {
  const d = props.d
  const [address, setAddress] = useState(d.address)
  const [iface, setIface] = useState(d.interfaceType)
  const [period, setPeriod] = useState(d.readPeriod)
  const [busy, setBusy] = useState(false)
  const room = props.rooms.find((r) => r.roomId === d.roomId)

  async function run(fn: () => Promise<unknown>, msg?: string) {
    setBusy(true)
    try {
      await fn()
      if (msg) toast(msg, 'ok')
      props.onChanged()
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="side-form">
      <h3>{KIND_LABEL[d.kind]}</h3>
      <div className="kv-small">
        <div><span>Identyfikator</span><code>{d.deviceId}</code></div>
        <div><span>Klasa</span>{d.className}</div>
        <div><span>Pomieszczenie</span>{room ? `${room.number} ${room.name}` : 'poza pomieszczeniem'}</div>
        <div><span>Pozycja</span>{d.x.toFixed(1)} × {d.y.toFixed(1)} m</div>
        <div><span>Łączność</span><Chip tone={stateTone(d.connectionState)}>{CONN_LABEL[d.connectionState]}</Chip></div>
        <div><span>Ostatni kontakt</span>{fmtDateTime(d.lastContact, true)}</div>
      </div>
      {!d.active && <div className="warn-line small">Szkic – urządzenie zacznie działać po aktywacji konfiguracji.</div>}
      <Field label="Adres sieciowy" hint="host:port/lokal/pomieszczenie/urządzenie"><input value={address} onChange={(e) => setAddress(e.target.value)} /></Field>
      <Field label="Interfejs">
        <select value={iface} onChange={(e) => setIface(e.target.value)}>
          {['MODBUS_RTU', 'DALI', 'WEJŚCIE_CYFROWE'].map((x) => <option key={x}>{x}</option>)}
        </select>
      </Field>
      <Field label="Okres odczytu / meldowania [s]"><input type="number" min={1} value={period} onChange={(e) => setPeriod(+e.target.value)} /></Field>
      <div className="btn-row">
        <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => run(() => put(`/devices/${d.deviceId}`, { address, interfaceType: iface, readPeriod: period }), 'Zapisano urządzenie.')}>Zapisz</button>
        <button className="btn btn-sm" disabled={busy || !d.active} onClick={() => run(async () => {
          const r = await post(`/devices/${d.deviceId}/test`)
          toast(r.result === 'AKTYWNE' ? 'Test łączności: urządzenie odpowiada.' : 'Test łączności: brak odpowiedzi.', r.result === 'AKTYWNE' ? 'ok' : 'error')
        })}>{busy ? 'Test…' : 'Test łączności'}</button>
        <button className="btn btn-sm" disabled={busy} onClick={() => run(() => put(`/devices/${d.deviceId}/service`, { inService: d.connectionState !== 'W_SERWISIE' }), d.connectionState === 'W_SERWISIE' ? 'Przywrócono z serwisu.' : 'Urządzenie w serwisie.')}>
          {d.connectionState === 'W_SERWISIE' ? 'Koniec serwisu' : 'W serwis'}
        </button>
      </div>
      <button className="btn btn-sm btn-danger-outline" disabled={busy} onClick={() => {
        if (!window.confirm(`Usunąć urządzenie ${d.deviceId}?`)) return
        del(`/devices/${d.deviceId}`).then(() => { toast('Usunięto urządzenie.', 'ok'); props.onDeleted() }).catch(toastError)
      }}>Usuń urządzenie</button>
    </div>
  )
}

// ---------------------------------------------------------------- kondygnacja
function FloorForm(props: { f: Floor; onChanged: () => void; onDeleted: () => void }) {
  const [name, setName] = useState(props.f.name)
  const [number, setNumber] = useState(props.f.number)
  return (
    <div className="side-form">
      <h3>Kondygnacja</h3>
      {!props.f.active && <Chip tone="orange">szkic – nieaktywna</Chip>}
      <Field label="Numer (0 – parter)"><input type="number" value={number} onChange={(e) => setNumber(+e.target.value)} /></Field>
      <Field label="Nazwa"><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="muted small">Rzut: {props.f.plan.width} × {props.f.plan.height} m{props.f.plan.imageUrl ? ', z plikiem tła' : ''} · pomieszczeń: {props.f.rooms.length} · urządzeń: {props.f.devices.length}</div>
      <div className="btn-row">
        <button className="btn btn-sm btn-danger-outline" onClick={() => {
          if (!window.confirm(`Usunąć kondygnację ${props.f.name} wraz z pomieszczeniami?`)) return
          del(`/floors/${props.f.floorId}`).then(() => { toast('Usunięto kondygnację.', 'ok'); props.onDeleted() }).catch(toastError)
        }}>Usuń</button>
        <span className="grow" />
        <button className="btn btn-sm btn-primary" onClick={() => put(`/floors/${props.f.floorId}`, { name, number }).then(() => { toast('Zapisano kondygnację.', 'ok'); props.onChanged() }).catch(toastError)}>Zapisz</button>
      </div>
      <div className="legend-box small">
        <div className="muted">Oznaczenia urządzeń:</div>
        {KINDS.map((k) => <div key={k}><b>{({ TEMPERATURA: 'T', RUCH: 'R', DYM: 'D', OŚWIETLENIE: 'Ś', OGRZEWANIE: 'G' } as Record<string, string>)[k]}</b> – {KIND_LABEL[k]}</div>)}
        <div className="muted">Linia przerywana – szkic (nieaktywne).</div>
      </div>
    </div>
  )
}

function NewFloorDialog(props: { onClose: () => void; onCreated: (id: number) => void }) {
  const [v, setV] = useState({ number: 2, name: 'Piętro 2', width: 40, height: 16 })
  return (
    <Modal title="Nowa kondygnacja" onClose={props.onClose} width={420} footer={
      <>
        <button className="btn" onClick={props.onClose}>Anuluj</button>
        <button className="btn btn-primary" onClick={() => post<Floor>('/floors', v).then((f) => props.onCreated(f.floorId)).catch(toastError)}>Dodaj</button>
      </>
    }>
      <Field label="Numer"><input type="number" value={v.number} onChange={(e) => setV({ ...v, number: +e.target.value })} /></Field>
      <Field label="Nazwa"><input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
      <div className="row">
        <Field label="Szerokość [m]"><input type="number" value={v.width} onChange={(e) => setV({ ...v, width: +e.target.value })} /></Field>
        <Field label="Głębokość [m]"><input type="number" value={v.height} onChange={(e) => setV({ ...v, height: +e.target.value })} /></Field>
      </div>
      <div className="muted small">Plik rzutu (PNG, JPG, SVG) można wczytać po utworzeniu kondygnacji.</div>
    </Modal>
  )
}

function DimsDialog(props: { f: Floor; onClose: () => void; onDone: () => void }) {
  const [w, setW] = useState(props.f.plan.width)
  const [h, setH] = useState(props.f.plan.height)
  const [clear, setClear] = useState(false)
  return (
    <Modal title={`Rzut kondygnacji ${props.f.name}`} onClose={props.onClose} width={420} footer={
      <>
        <button className="btn" onClick={props.onClose}>Anuluj</button>
        <button className="btn btn-primary" onClick={() => put(`/floors/${props.f.floorId}/plan`, { width: w, height: h, clearImage: clear }).then(props.onDone).catch(toastError)}>Zapisz</button>
      </>
    }>
      <div className="row">
        <Field label="Szerokość [m]"><input type="number" value={w} onChange={(e) => setW(+e.target.value)} /></Field>
        <Field label="Głębokość [m]"><input type="number" value={h} onChange={(e) => setH(+e.target.value)} /></Field>
      </div>
      {props.f.plan.imageUrl && (
        <label className="switch"><input type="checkbox" checked={clear} onChange={(e) => setClear(e.target.checked)} /><span>Usuń wczytany plik tła</span></label>
      )}
    </Modal>
  )
}
