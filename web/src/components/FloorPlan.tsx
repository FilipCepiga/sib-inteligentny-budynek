// Plan kondygnacji na konsoli operatora (Rys. 12): obrysy pomieszczeń w kolorach stanu.
import { getToken } from '../api'
import { KIND_SHORT } from '../format'
import type { Device, Floor, RoomSummary } from '../types'

export function centroid(poly: [number, number][]): [number, number] {
  // środek ciężkości wielokąta (dla etykiet)
  let a = 0
  let cx = 0
  let cy = 0
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % poly.length]
    const f = x1 * y2 - x2 * y1
    a += f
    cx += (x1 + x2) * f
    cy += (y1 + y2) * f
  }
  if (Math.abs(a) < 1e-9) {
    return [poly.reduce((s, p) => s + p[0], 0) / poly.length, poly.reduce((s, p) => s + p[1], 0) / poly.length]
  }
  return [cx / (3 * a), cy / (3 * a)]
}

export function planImageUrl(url: string | null) {
  if (!url) return null
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(getToken() ?? '')}`
}

export function DeviceGlyph(props: { d: Device; r?: number; selected?: boolean; draft?: boolean }) {
  const { d } = props
  const r = props.r ?? 0.32
  const off = d.connectionState === 'NIEDOSTĘPNE'
  const service = d.connectionState === 'W_SERWISIE'
  let fill = '#ffffff'
  if (d.kind === 'OŚWIETLENIE' && d.on) fill = '#ffe08a'
  if (d.kind === 'OGRZEWANIE' && d.on && (d.valveOpening ?? 0) > 0) fill = '#ffc2a6'
  if (d.kind === 'DYM' && (d.value ?? 0) >= 1) fill = '#ff8a80'
  if (d.kind === 'RUCH' && (d.value ?? 0) >= 1) fill = '#cfe3ff'
  if (off) fill = '#d5d9dd'
  return (
    <g className="device-glyph" transform={`translate(${d.x},${d.y})`}>
      <circle
        r={r}
        fill={fill}
        stroke={props.selected ? 'var(--navy)' : off ? '#7d868f' : service ? 'var(--blue)' : '#5d6b79'}
        strokeWidth={props.selected ? 0.1 : 0.05}
        strokeDasharray={props.draft || service ? '0.12 0.08' : undefined}
      />
      <text y={0.11} textAnchor="middle" fontSize={0.32} fill={off ? '#6b747c' : '#25313d'} fontWeight={600}>
        {KIND_SHORT[d.kind]}
      </text>
    </g>
  )
}

export function FloorPlan(props: {
  floor: Floor
  selectedRoomId?: number | null
  onSelectRoom?: (r: RoomSummary) => void
  showDevices?: boolean
  height?: number | string
}) {
  const { floor } = props
  const { width, height } = floor.plan
  const img = planImageUrl(floor.plan.imageUrl)
  return (
    <svg
      className="floorplan"
      viewBox={`-0.5 -0.5 ${width + 1} ${height + 1}`}
      style={{ height: props.height ?? '100%' }}
      role="img"
      aria-label={`Plan kondygnacji ${floor.name}`}
    >
      <rect x={0} y={0} width={width} height={height} className="plan-paper" strokeWidth={0.06} rx={0.15} />
      {img && <image href={img} x={0} y={0} width={width} height={height} preserveAspectRatio="none" opacity={0.55} />}
      {floor.rooms.map((r) => {
        const [cx, cy] = centroid(r.polygon)
        const selected = r.roomId === props.selectedRoomId
        const small = r.polygon.length && Math.min(
          Math.max(...r.polygon.map((p) => p[0])) - Math.min(...r.polygon.map((p) => p[0])),
          Math.max(...r.polygon.map((p) => p[1])) - Math.min(...r.polygon.map((p) => p[1])),
        ) < 3
        return (
          <g
            key={r.roomId}
            className={`room room-${r.status === 'BRAK_ŁĄCZNOŚCI' ? 'offline' : r.status.toLowerCase()} ${selected ? 'room-selected' : ''}`}
            onClick={() => props.onSelectRoom?.(r)}
          >
            <polygon points={r.polygon.map((p) => p.join(',')).join(' ')} />
            <text x={cx} y={small ? cy + 0.15 : cy - 0.35} textAnchor="middle" className="room-label">
              {r.number}
              {small && r.temperature !== null ? `  ${r.temperature.toFixed(1)}°` : ''}
            </text>
            {!small && (
              <>
                <text x={cx} y={cy + 0.3} textAnchor="middle" className="room-sub">
                  {r.unit ? r.unit.number : r.name}
                </text>
                {r.temperature !== null && (
                  <text x={cx} y={cy + 0.95} textAnchor="middle" className="room-temp">
                    {r.temperature.toFixed(1)} °C
                  </text>
                )}
              </>
            )}
          </g>
        )
      })}
      {props.showDevices &&
        floor.devices.filter((d) => d.active).map((d) => <DeviceGlyph key={d.deviceId} d={d} r={0.26} />)}
    </svg>
  )
}
