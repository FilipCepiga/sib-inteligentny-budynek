// Okno alarmu (Rys. 13) – UC-03 Potwierdź alarm, UC-05 Zamknij alarm i opisz zdarzenie.
import { useState } from 'react'
import { ApiError, get, post } from '../api'
import { Chip, Countdown, Modal, stateTone, toast, useLoad } from '../components/ui'
import { useEvents } from '../events'
import { EVENT_LABEL, fmtDateTime, fmtTime, KIND_LABEL } from '../format'
import type { AlarmDetail, Role } from '../types'
import { NotifyDialog } from './NotifyDialog'

export function AlarmDialog(props: { alarmId: string; role: Role; onClose: () => void }) {
  const { data: a, reload, error } = useLoad(() => get<AlarmDetail>(`/alarms/${props.alarmId}`), [props.alarmId])
  const [comment, setComment] = useState('')
  const [closing, setClosing] = useState(false)
  const [description, setDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<{ tone: 'info' | 'warn'; text: string } | null>(null)
  const [notify, setNotify] = useState(false)
  const operator = props.role === 'OPERATOR'

  useEvents((m) => {
    if (m.type === 'alarm.stateChanged' && m.data.alarmId === props.alarmId) reload()
  })

  async function confirm() {
    setBusy(true)
    try {
      const r = await post(`/alarms/${props.alarmId}/confirm`, { comment: comment.trim() || undefined })
      if (r.state === 'PRZEKAZANY') {
        setNotice({ tone: 'warn', text: 'Czas reakcji minął – służby zostały już powiadomione automatycznie. Potwierdzenie zapisano w historii.' })
      } else {
        setNotice({ tone: 'info', text: 'Alarm potwierdzony – odliczanie czasu reakcji zatrzymane. Oceń zagrożenie na miejscu.' })
      }
      setComment('')
    } catch (e) {
      if (e instanceof ApiError && e.code === 'ALARM_ALREADY_CONFIRMED') {
        const d = e.details ?? {}
        setNotice({ tone: 'warn', text: `Alarm potwierdził już ${d.confirmedBy ?? 'inny operator'} o ${fmtTime(d.confirmedAt, true)}. Okno w trybie podglądu.` })
      } else toast(e instanceof Error ? e.message : String(e), 'error')
    } finally {
      setBusy(false)
      reload()
    }
  }

  async function close() {
    setBusy(true)
    try {
      await post(`/alarms/${props.alarmId}/close`, { description })
      toast(`Alarm ${props.alarmId} zamknięty.`, 'ok')
      props.onClose()
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'error')
    } finally {
      setBusy(false)
    }
  }

  if (error) {
    return (
      <Modal title="Alarm" onClose={props.onClose}>
        <div className="error-box">{error}</div>
      </Modal>
    )
  }
  if (!a) return null
  const can = (x: string) => operator && a.availableActions.includes(x)
  const mine = a.confirmedBy && a.confirmedBy.login
  return (
    <>
      <Modal
        tone="alarm"
        width={720}
        onClose={props.onClose}
        title={
          <>
            <span className="alarm-type">{a.typeLabel.toUpperCase()}</span>
            <span className="alarm-where">{a.location}</span>
          </>
        }
        footer={
          closing ? (
            <>
              <button className="btn" onClick={() => setClosing(false)}>Wróć</button>
              <button className="btn btn-primary" disabled={busy || !description.trim()} onClick={close}>
                Zamknij alarm
              </button>
            </>
          ) : (
            <>
              {!operator && <span className="muted small grow">Obsługa alarmu jest dostępna dla roli Operator.</span>}
              <button className="btn" disabled={!can('CLOSE')} onClick={() => setClosing(true)}>
                Zamknij alarm
              </button>
              <button className="btn" disabled={!can('NOTIFY_SERVICES')} onClick={() => setNotify(true)}>
                Powiadom służby
              </button>
              <button className="btn btn-primary btn-danger" disabled={busy || !can('CONFIRM')} onClick={confirm}>
                Potwierdź
              </button>
            </>
          )
        }
      >
        <AlarmSteps a={a} />
        <div className="alarm-grid">
          <div>
            <dl className="kv">
              <dt>Alarm</dt>
              <dd><code>{a.alarmId}</code></dd>
              <dt>Stan</dt>
              <dd><Chip tone={stateTone(a.state)}>{a.state}</Chip>{a.autoNotified && <Chip tone="purple">powiadomiono automatycznie</Chip>}</dd>
              <dt>Lokal / pomieszczenie</dt>
              <dd>{a.unit ? `${a.unit.number} ${a.unit.name}` : 'część wspólna'} · {a.room ? `${a.room.number} ${a.room.name}` : '—'}</dd>
              <dt>Urządzenie źródłowe</dt>
              <dd>{a.device ? <>{KIND_LABEL[a.device.kind ?? ''] ?? ''} <code>{a.device.deviceId}</code></> : '—'}</dd>
              <dt>Czas wykrycia</dt>
              <dd>{fmtDateTime(a.detectedAt, true)}</dd>
              {a.confirmedBy && (
                <>
                  <dt>Potwierdził</dt>
                  <dd>{a.confirmedBy.fullName} ({mine}), {fmtTime(a.confirmedAt, true)}</dd>
                </>
              )}
              {a.description && (
                <>
                  <dt>Opis zdarzenia</dt>
                  <dd>{a.description}</dd>
                </>
              )}
            </dl>
          </div>
          <div className="reaction-box">
            <div className="muted small">Czas na reakcję</div>
            {a.state === 'ZGŁOSZONY' ? (
              <Countdown deadline={a.reactionDeadline} big />
            ) : (
              <span className="countdown countdown-big stopped">zatrzymany</span>
            )}
            <div className="muted small">termin: {fmtTime(a.reactionDeadline, true)}</div>
            {a.overdue && <div className="warn-line small">Czas minął – reguła nie przewiduje automatycznego powiadomienia.</div>}
          </div>
        </div>

        {notice && <div className={notice.tone === 'warn' ? 'warn-line' : 'ok-line'}>{notice.text}</div>}

        {closing ? (
          <label className="field">
            <span className="field-label">Opis zdarzenia (wymagany)</span>
            <textarea
              autoFocus
              rows={3}
              maxLength={2000}
              placeholder="np. fałszywy alarm – przypalona grzanka; interwencja PSP zakończona…"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
        ) : (
          a.state === 'ZGŁOSZONY' &&
          operator && (
            <label className="field">
              <span className="field-label">Uwaga do potwierdzenia (opcjonalnie)</span>
              <input maxLength={500} value={comment} placeholder="np. sprawdzam z ochroną na piętrze" onChange={(e) => setComment(e.target.value)} />
            </label>
          )
        )}

        {a.notifications.length > 0 && (
          <>
            <h4>Powiadomienia</h4>
            <table className="table compact">
              <tbody>
                {a.notifications.map((n) => (
                  <tr key={n.notificationId}>
                    <td>{n.contactName}</td>
                    <td>{n.sentTo ? `${n.sentTo.channel}: ${n.sentTo.address}` : '—'}</td>
                    <td>{n.automatic ? 'automatyczne' : 'operator'}</td>
                    <td>{n.delivered ? <Chip tone="green">wysłano</Chip> : <Chip tone="red">nie wysłano – tel. {n.fallbackPhone ?? '—'}</Chip>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}

        <h4>Historia alarmu</h4>
        <ul className="timeline">
          {a.history.map((e) => (
            <li key={e.eventId}>
              <span className="tl-time">{fmtTime(e.time, true)}</span>
              <span className="tl-text">{e.description}</span>
              <span className="tl-who">{e.user ?? (EVENT_LABEL[e.type] ? 'system' : '')}</span>
            </li>
          ))}
        </ul>
      </Modal>
      {notify && (
        <NotifyDialog
          alarmId={a.alarmId}
          onClose={() => {
            setNotify(false)
            reload()
          }}
        />
      )}
    </>
  )
}

const STEPS = ['ZGŁOSZONY', 'POTWIERDZONY', 'PRZEKAZANY', 'ZAMKNIĘTY'] as const
const STEP_LABEL = { ZGŁOSZONY: 'Zgłoszony', POTWIERDZONY: 'Potwierdzony', PRZEKAZANY: 'Przekazany służbom', ZAMKNIĘTY: 'Zamknięty' }

/** Etapy cyklu życia alarmu (rozdz. 2.3): zgłoszony → potwierdzony → przekazany → zamknięty. */
function AlarmSteps(props: { a: AlarmDetail }) {
  const { a } = props
  const idx = STEPS.indexOf(a.state as (typeof STEPS)[number])
  const time: Record<string, string | null> = {
    ZGŁOSZONY: a.detectedAt,
    POTWIERDZONY: a.confirmedAt,
    PRZEKAZANY: null,
    ZAMKNIĘTY: a.closedAt,
  }
  return (
    <div className="steps" aria-label="Etap obsługi alarmu">
      {STEPS.map((s, i) => {
        const skipped = s === 'POTWIERDZONY' && !a.confirmedAt && i < idx
        const cls = a.state === 'ZGŁOSZONY' && i === 0 ? 'current' : i <= idx && !skipped ? 'done' : ''
        return (
          <div key={s} className={`step ${cls}`}>
            <span className="step-bar" />
            <span>
              {STEP_LABEL[s]}
              {time[s] && i <= idx && <span className="step-time"> · {fmtTime(time[s], true)}</span>}
              {skipped && <span className="step-time"> · pominięty</span>}
            </span>
          </div>
        )
      })}
    </div>
  )
}
