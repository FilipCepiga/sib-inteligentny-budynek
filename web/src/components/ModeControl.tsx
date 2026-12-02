// UC-11 Zmień tryb pracy pomieszczenia – przełącznik trybu, nastawy, „Tryb manualny do …”, Zastosuj.
import { useEffect, useState } from 'react'
import { put } from '../api'
import { fmtDateTime, KIND_LABEL } from '../format'
import type { Mode, ModeResult, RoomState } from '../types'
import { toastError } from './ui'

export function ModeControl(props: { state: RoomState; onApplied: (r: ModeResult) => void; compact?: boolean }) {
  const s = props.state
  const [mode, setMode] = useState<Mode>(s.mode)
  const [setpoint, setSetpoint] = useState<number>(s.heating?.setpoint ?? s.automation.profile?.temperature ?? 21)
  const [lightOn, setLightOn] = useState<boolean>(s.lighting?.on ?? false)
  const [brightness, setBrightness] = useState<number>(s.lighting?.brightness || 80)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<ModeResult | null>(null)

  // po zmianie pomieszczenia – wartości z jego bieżącego stanu
  useEffect(() => {
    setMode(s.mode)
    setSetpoint(s.heating?.setpoint ?? s.automation.profile?.temperature ?? 21)
    setLightOn(s.lighting?.on ?? false)
    setBrightness(s.lighting?.brightness || 80)
    setResult(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.roomId])

  const actuatorsDown = [s.lighting, s.heating].filter((a) => a && a.connectionState !== 'AKTYWNE')

  async function apply() {
    setBusy(true)
    setResult(null)
    try {
      const body =
        mode === 'MANUALNY'
          ? {
              mode,
              heating: s.heating ? { on: true, setpoint } : undefined,
              lighting: s.lighting ? { on: lightOn, brightness: lightOn ? brightness : 0 } : undefined,
            }
          : { mode }
      const r = await put<ModeResult>(`/rooms/${s.roomId}/mode`, body)
      setResult(r)
      props.onApplied(r)
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  const preview = s.automation.manualUntilPreview
  return (
    <div className={`mode-control ${props.compact ? 'compact' : ''}`}>
      <div className="segmented" role="radiogroup" aria-label="Tryb pracy">
        {(['AUTOMATYCZNY', 'MANUALNY'] as Mode[]).map((m) => (
          <button key={m} role="radio" aria-checked={mode === m} className={mode === m ? 'on' : ''} onClick={() => setMode(m)}>
            {m === 'AUTOMATYCZNY' ? 'Automatyczny' : 'Manualny'}
          </button>
        ))}
      </div>

      {mode === 'MANUALNY' ? (
        <>
          {s.heating && (
            <div className="slider-row">
              <div className="slider-head">
                <span>Temperatura zadana</span>
                <strong>{setpoint.toFixed(1)} °C</strong>
              </div>
              <input type="range" min={16} max={26} step={0.5} value={setpoint} onChange={(e) => setSetpoint(+e.target.value)} />
            </div>
          )}
          {s.lighting && (
            <div className="slider-row">
              <div className="slider-head">
                <label className="switch">
                  <input type="checkbox" checked={lightOn} onChange={(e) => setLightOn(e.target.checked)} />
                  <span>Oświetlenie</span>
                </label>
                <strong>{lightOn ? `${brightness}%` : 'wyłączone'}</strong>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                step={10}
                value={brightness}
                disabled={!lightOn}
                onChange={(e) => setBrightness(+e.target.value)}
              />
            </div>
          )}
          <div className="info-line">
            {preview ? (
              <>
                Tryb manualny do <strong>{fmtDateTime(preview)}</strong>, potem pomieszczenie wróci do automatyki.
              </>
            ) : (
              <>Tryb manualny bez terminu – powrót do automatyki tylko ręcznie.</>
            )}
          </div>
        </>
      ) : (
        <div className="info-line">
          Sterowanie według harmonogramu{s.automation.profile ? <> – profil <strong>{s.automation.profile.name}</strong> ({s.automation.profile.temperature.toFixed(1)} °C)</> : null}.
        </div>
      )}

      {actuatorsDown.length > 0 && (
        <div className="warn-line">
          Część sterowników nie ma łączności – zmiana może ich nie objąć.
        </div>
      )}

      <button className="btn btn-primary btn-block" onClick={apply} disabled={busy}>
        {busy ? 'Wysyłanie poleceń…' : 'Zastosuj'}
      </button>

      {result && (
        <div className={result.unconfirmedDevices.length ? 'warn-line' : 'ok-line'}>
          {result.unconfirmedDevices.length ? (
            <>
              Zmiana nie objęła urządzeń:{' '}
              {result.commands
                .filter((c) => !c.confirmed)
                .map((c) => `${KIND_LABEL[c.kind] ?? c.deviceId} (${c.deviceId})`)
                .filter((v, i, a) => a.indexOf(v) === i)
                .join(', ')}
              . Pozostałe nastawy obowiązują.
            </>
          ) : result.room.mode === 'MANUALNY' ? (
            <>Zastosowano. Siłowniki potwierdziły polecenia{result.manualUntil ? ` – tryb manualny do ${fmtDateTime(result.manualUntil)}` : ''}.</>
          ) : (
            <>Przywrócono tryb automatyczny.</>
          )}
        </div>
      )}
    </div>
  )
}
