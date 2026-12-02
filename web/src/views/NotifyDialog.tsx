// Formularz powiadomienia służb (Rys. 14) – UC-04 Powiadom służby.
import { useEffect, useState } from 'react'
import { get, post } from '../api'
import { Chip, Modal, toastError, useLoad } from '../components/ui'
import { CHANNEL_LABEL, SERVICE_LABEL } from '../format'
import type { NotificationDto, Recipient } from '../types'

interface Result {
  notifications: NotificationDto[]
  summary: { delivered: number; failed: number }
}

export function NotifyDialog(props: { alarmId: string; onClose: () => void }) {
  const { data, error } = useLoad(
    () => get<{ recipients: Recipient[]; previewText: string }>(`/alarms/${props.alarmId}/recipients`),
    [props.alarmId],
  )
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Result | null>(null)

  useEffect(() => {
    if (data) setSelected(new Set(data.recipients.filter((r) => r.selected).map((r) => r.contactId)))
  }, [data])

  async function send() {
    setBusy(true)
    try {
      setResult(await post<Result>(`/alarms/${props.alarmId}/notifications`, { contactIds: [...selected], note: note.trim() || undefined }))
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  const toggle = (id: number) =>
    setSelected((s) => {
      const n = new Set(s)
      n.has(id) ? n.delete(id) : n.add(id)
      return n
    })

  const preview = data ? `${data.previewText}${note.trim() ? ' ' + note.trim() : ''}` : ''
  return (
    <Modal
      title={`Powiadomienie służb – alarm ${props.alarmId}`}
      width={760}
      onClose={props.onClose}
      footer={
        result ? (
          <button className="btn btn-primary" onClick={props.onClose}>Zamknij okno</button>
        ) : (
          <>
            {selected.size === 0 && <span className="error-text grow">Wybierz co najmniej jeden kontakt</span>}
            <button className="btn" onClick={props.onClose}>Anuluj</button>
            <button className="btn btn-primary" disabled={busy || selected.size === 0} onClick={send}>
              {busy ? 'Wysyłanie…' : 'Wyślij'}
            </button>
          </>
        )
      }
    >
      {error && <div className="error-box">{error}</div>}
      {data && !result && (
        <>
          <table className="table">
            <thead>
              <tr>
                <th></th>
                <th>Kontakt</th>
                <th>Służba</th>
                <th>Kanał (najwyższy priorytet)</th>
                <th>Adres</th>
              </tr>
            </thead>
            <tbody>
              {data.recipients.map((r) => (
                <tr key={r.contactId} className={!r.available ? 'disabled-row' : ''}>
                  <td>
                    <input type="checkbox" disabled={!r.available} checked={selected.has(r.contactId)} onChange={() => toggle(r.contactId)} />
                  </td>
                  <td>{r.name}</td>
                  <td>{SERVICE_LABEL[r.serviceType] ?? r.serviceType}</td>
                  <td>
                    {r.channel ? `${r.channel.name}` : 'brak aktywnego kanału'}
                    {r.otherChannels.length > 0 && (
                      <div className="muted small">rezerwowo: {r.otherChannels.map((o) => CHANNEL_LABEL[o.channel.type]).join(', ')}</div>
                    )}
                  </td>
                  <td>{r.address ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.recipients.length === 0 && <div className="warn-line">Reguła powiadamiania nie zawiera kontaktów dla tego rodzaju alarmu.</div>}
          <label className="field">
            <span className="field-label">Uwaga do treści ({note.length}/300)</span>
            <input maxLength={300} value={note} placeholder="np. dym widoczny na korytarzu przy windach" onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="field-label">Podgląd treści</div>
          <div className="message-preview">{preview}</div>
        </>
      )}
      {result && (
        <>
          <div className={result.summary.failed ? 'error-box' : 'ok-line'}>
            Alarm przekazany. Powiadomiono: {result.summary.delivered}, nieudane: {result.summary.failed}.
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>Kontakt</th>
                <th>Próby wysyłki</th>
                <th>Wysłano na</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {result.notifications.map((n) => (
                <tr key={n.notificationId}>
                  <td>{n.contactName}</td>
                  <td>
                    {n.attempts.map((a, i) => (
                      <div key={i} className="small">
                        {i + 1}. {CHANNEL_LABEL[a.type] ?? a.type} {a.address} →{' '}
                        <Chip tone={a.result === 'PRZYJĘTE' ? 'green' : 'red'}>{a.result}</Chip>
                      </div>
                    ))}
                  </td>
                  <td>{n.sentTo ? `${n.sentTo.channel}: ${n.sentTo.address}` : '—'}</td>
                  <td>{n.delivered ? <Chip tone="green">wysłano</Chip> : <Chip tone="red">błąd</Chip>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.notifications
            .filter((n) => !n.delivered)
            .map((n) => (
              <div key={n.notificationId} className="critical-box">
                <strong>Nie udało się powiadomić: {n.contactName}.</strong> Wezwij telefonicznie: <span className="phone">{n.fallbackPhone ?? 'brak numeru'}</span>
              </div>
            ))}
          <div className="muted small">Po zakończeniu interwencji służb zamknij alarm z opisem zdarzenia (UC-05).</div>
        </>
      )}
    </Modal>
  )
}
