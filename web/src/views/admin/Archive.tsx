// UC-16 Archiwizuj i usuń dane historyczne.
import { useState } from 'react'
import { download, get, post } from '../../api'
import { Field, toast, toastError, useLoad } from '../../components/ui'

export function Archive() {
  const files = useLoad(() => get<{ file: string; size: number }[]>('/events/archive'), [])
  const [before, setBefore] = useState(() => {
    const d = new Date(Date.now() - 90 * 86400000)
    return d.toISOString().slice(0, 10)
  })
  const [busy, setBusy] = useState(false)

  async function run() {
    if (!window.confirm(`Zarchiwizować do pliku i usunąć z systemu odczyty, polecenia, zamknięte alarmy i wpisy historii sprzed ${before}?`)) return
    setBusy(true)
    try {
      const r = await post('/events/archive', { before })
      toast(`Zarchiwizowano: odczyty ${r.counts.readings}, polecenia ${r.counts.commands}, alarmy ${r.counts.alarms}, wpisy ${r.counts.events}.`, 'ok')
      files.reload()
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <h2>Archiwizacja danych historycznych</h2>
        <span className="muted">Dane starsze niż okres przechowywania są eksportowane do pliku JSON, a następnie usuwane z bazy.</span>
      </div>
      <section className="card narrow">
        <Field label="Archiwizuj dane sprzed"><input type="date" value={before} onChange={(e) => setBefore(e.target.value)} /></Field>
        <button className="btn btn-primary" disabled={busy} onClick={run}>{busy ? 'Archiwizacja…' : 'Archiwizuj i usuń'}</button>
      </section>
      <section className="card narrow">
        <h3>Pliki archiwum</h3>
        {!files.data?.length && <div className="muted small">Brak plików archiwum.</div>}
        <ul className="plain">
          {files.data?.map((f) => (
            <li key={f.file}>
              <button className="link" onClick={() => download(`/events/archive/${f.file}`, f.file).catch(toastError)}>{f.file}</button>{' '}
              <span className="muted small">{(f.size / 1024).toFixed(1)} KB</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
