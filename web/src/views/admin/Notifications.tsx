// UC-10 Konfiguruj powiadamianie służb: reguły (czas T), kontakty z adresami, kanały; US-3 test kanału.
import { useEffect, useState } from 'react'
import { del, get, post, put } from '../../api'
import { Chip, Field, toast, toastError, useLoad } from '../../components/ui'
import { ALARM_LABEL, CHANNEL_LABEL, fmtDateTime, SERVICE_LABEL } from '../../format'
import type { Channel, Contact, ContactAddressDto, Rule } from '../../types'

export function Notifications() {
  const rules = useLoad(() => get<Rule[]>('/notification-rules'), [])
  const contacts = useLoad(() => get<Contact[]>('/contacts'), [])
  const channels = useLoad(() => get<Channel[]>('/channels'), [])
  const reload = () => {
    rules.reload()
    contacts.reload()
    channels.reload()
  }
  return (
    <div className="page">
      <div className="page-head">
        <h2>Powiadamianie służb</h2>
        <span className="muted">Kto, kiedy i którym kanałem jest powiadamiany o alarmach.</span>
      </div>
      <Rules rules={rules.data ?? []} contacts={contacts.data ?? []} onChange={reload} />
      <Contacts contacts={contacts.data ?? []} channels={channels.data ?? []} onChange={reload} />
      <Channels channels={channels.data ?? []} onChange={reload} />
    </div>
  )
}

function Rules(props: { rules: Rule[]; contacts: Contact[]; onChange: () => void }) {
  const [rows, setRows] = useState<Rule[]>([])
  useEffect(() => setRows(props.rules), [props.rules])
  const missing = Object.keys(ALARM_LABEL).filter((t) => !rows.some((r) => r.alarmType === t))
  const upd = (i: number, p: Partial<Rule>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...p } : r)))
  async function save(r: Rule) {
    try {
      const body = { alarmType: r.alarmType, reactionS: r.reactionS, autoNotify: r.autoNotify, contactIds: r.contactIds }
      if (r.ruleId) await put(`/notification-rules/${r.ruleId}`, body)
      else await post('/notification-rules', body)
      toast(`Zapisano regułę: ${ALARM_LABEL[r.alarmType]}.`, 'ok')
      props.onChange()
    } catch (e) {
      toastError(e)
    }
  }
  return (
    <section className="card">
      <h3>Reguły powiadamiania</h3>
      <table className="table compact">
        <thead>
          <tr><th>Rodzaj alarmu</th><th>Czas reakcji T [s]</th><th>Automatycznie po T</th><th>Kontakty</th><th></th></tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.alarmType}>
              <td className="strong">{ALARM_LABEL[r.alarmType]}</td>
              <td><input className="num" type="number" min={10} value={r.reactionS} onChange={(e) => upd(i, { reactionS: +e.target.value })} /></td>
              <td><input type="checkbox" checked={r.autoNotify} onChange={(e) => upd(i, { autoNotify: e.target.checked })} /></td>
              <td>
                {props.contacts.map((c) => (
                  <label key={c.contactId} className="check-inline">
                    <input type="checkbox" checked={r.contactIds.includes(c.contactId)} onChange={(e) => upd(i, { contactIds: e.target.checked ? [...r.contactIds, c.contactId] : r.contactIds.filter((x) => x !== c.contactId) })} />
                    {c.name}
                  </label>
                ))}
              </td>
              <td className="nowrap">
                <button className="btn btn-sm btn-primary" onClick={() => save(r)}>Zapisz</button>{' '}
                {r.ruleId > 0 && <button className="btn btn-sm" onClick={() => window.confirm('Usunąć regułę?') && del(`/notification-rules/${r.ruleId}`).then(props.onChange).catch(toastError)}>Usuń</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {missing.map((t) => (
        <button key={t} className="btn btn-sm" onClick={() => setRows((rs) => [...rs, { ruleId: 0, alarmType: t as Rule['alarmType'], alarmLabel: ALARM_LABEL[t], reactionS: 120, autoNotify: true, contactIds: [] }])}>
          + Reguła: {ALARM_LABEL[t]}
        </button>
      ))}
    </section>
  )
}

function Contacts(props: { contacts: Contact[]; channels: Channel[]; onChange: () => void }) {
  const [drafts, setDrafts] = useState<Contact[]>([])
  useEffect(() => setDrafts(props.contacts), [props.contacts])
  return (
    <section className="card">
      <h3>Kontakty służb</h3>
      <div className="contacts">
        {drafts.map((c, i) => (
          <ContactCard
            key={c.contactId || `new${i}`}
            c={c}
            channels={props.channels}
            onChange={props.onChange}
            onDiscard={() => setDrafts((ds) => ds.filter((_, j) => j !== i))}
          />
        ))}
      </div>
      <button className="btn btn-sm" onClick={() => setDrafts((ds) => [...ds, { contactId: 0, name: '', serviceType: 'OCHRONA', ruleTypes: [], addresses: [] }])}>+ Nowy kontakt</button>
    </section>
  )
}

function ContactCard(props: { c: Contact; channels: Channel[]; onChange: () => void; onDiscard: () => void }) {
  const [c, setC] = useState(props.c)
  const [testing, setTesting] = useState<number | null>(null)
  useEffect(() => setC(props.c), [props.c])
  const setA = (i: number, p: Partial<ContactAddressDto>) => setC({ ...c, addresses: c.addresses.map((a, j) => (j === i ? { ...a, ...p } : a)) })

  async function save() {
    try {
      const body = { name: c.name, serviceType: c.serviceType, addresses: c.addresses.map((a) => ({ addressId: a.addressId, channelId: a.channelId, address: a.address })) }
      if (c.contactId) await put(`/contacts/${c.contactId}`, body)
      else await post('/contacts', body)
      toast(`Zapisano kontakt „${c.name}”.`, 'ok')
      props.onChange()
    } catch (e) {
      toastError(e)
    }
  }
  async function test(a: ContactAddressDto) {
    if (!a.addressId) return toast('Najpierw zapisz kontakt.', 'warn')
    setTesting(a.addressId)
    try {
      const r = await post(`/channels/${a.channelId}/test`, { addressId: a.addressId })
      toast(r.result === 'WYSŁANO' ? `Test wysłany: ${a.address}` : `Test nieudany: ${r.error}`, r.result === 'WYSŁANO' ? 'ok' : 'error')
      props.onChange()
    } catch (e) {
      toastError(e)
    } finally {
      setTesting(null)
    }
  }
  return (
    <div className="contact-card">
      <div className="row">
        <Field label="Nazwa"><input value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></Field>
        <Field label="Służba">
          <select value={c.serviceType} onChange={(e) => setC({ ...c, serviceType: e.target.value as Contact['serviceType'] })}>
            {Object.entries(SERVICE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
      </div>
      {c.ruleTypes.length > 0 && <div className="muted small">W regułach: {c.ruleTypes.map((t) => ALARM_LABEL[t]).join(', ')}</div>}
      <table className="table compact">
        <tbody>
          {c.addresses.map((a, i) => (
            <tr key={a.addressId ?? `n${i}`} className={a.testState === 'BŁĄD' ? 'test-failed' : ''}>
              <td>
                <select value={a.channelId} onChange={(e) => setA(i, { channelId: +e.target.value })}>
                  {props.channels.map((ch) => <option key={ch.channelId} value={ch.channelId}>{ch.name}</option>)}
                </select>
              </td>
              <td><input value={a.address} onChange={(e) => setA(i, { address: e.target.value })} /></td>
              <td className="nowrap">
                {a.testState === 'OK' && <Chip tone="green" title={fmtDateTime(a.testAt)}>test OK</Chip>}
                {a.testState === 'BŁĄD' && <Chip tone="red" title={a.testError ?? ''}>test nieudany</Chip>}
              </td>
              <td className="nowrap">
                <button className="btn btn-sm" disabled={testing === a.addressId} onClick={() => test(a)}>{testing === a.addressId ? 'Wysyłanie…' : 'Wyślij test'}</button>{' '}
                <button className="btn btn-sm" onClick={() => setC({ ...c, addresses: c.addresses.filter((_, j) => j !== i) })}>×</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="btn-row">
        <button className="btn btn-sm" disabled={!props.channels.length} onClick={() => setC({ ...c, addresses: [...c.addresses, { channelId: props.channels[0].channelId, address: '' }] })}>+ Adres</button>
        <span className="grow" />
        {c.contactId ? (
          <button className="btn btn-sm btn-danger-outline" onClick={() => window.confirm(`Usunąć kontakt „${c.name}”?`) && del(`/contacts/${c.contactId}`).then(props.onChange).catch(toastError)}>Usuń</button>
        ) : (
          <button className="btn btn-sm" onClick={props.onDiscard}>Anuluj</button>
        )}
        <button className="btn btn-sm btn-primary" disabled={!c.name.trim()} onClick={save}>Zapisz</button>
      </div>
    </div>
  )
}

function Channels(props: { channels: Channel[]; onChange: () => void }) {
  const [rows, setRows] = useState<Channel[]>([])
  useEffect(() => setRows(props.channels), [props.channels])
  const upd = (i: number, p: Partial<Channel>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...p } : r)))
  async function save(ch: Channel) {
    try {
      if (ch.channelId) await put(`/channels/${ch.channelId}`, { name: ch.name, priority: ch.priority, active: ch.active })
      else await post('/channels', ch)
      toast(`Zapisano kanał „${ch.name}”.`, 'ok')
      props.onChange()
    } catch (e) {
      toastError(e)
    }
  }
  return (
    <section className="card">
      <h3>Kanały powiadomień</h3>
      <div className="muted small">Przy błędzie wysyłki system próbuje adresu kontaktu w kanale o kolejnym priorytecie (1 – najpierw).</div>
      <table className="table compact">
        <thead><tr><th>Nazwa</th><th>Typ</th><th>Priorytet</th><th>Aktywny</th><th></th></tr></thead>
        <tbody>
          {rows.map((ch, i) => (
            <tr key={ch.channelId || `n${i}`}>
              <td><input value={ch.name} onChange={(e) => upd(i, { name: e.target.value })} /></td>
              <td>
                {ch.channelId ? CHANNEL_LABEL[ch.type] : (
                  <select value={ch.type} onChange={(e) => upd(i, { type: e.target.value as Channel['type'] })}>
                    {Object.entries(CHANNEL_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                )}
              </td>
              <td><input className="num" type="number" min={1} value={ch.priority} onChange={(e) => upd(i, { priority: +e.target.value })} /></td>
              <td><input type="checkbox" checked={ch.active} onChange={(e) => upd(i, { active: e.target.checked })} /></td>
              <td className="nowrap">
                <button className="btn btn-sm btn-primary" onClick={() => save(ch)}>Zapisz</button>{' '}
                {ch.channelId > 0 && <button className="btn btn-sm" onClick={() => window.confirm(`Usunąć kanał „${ch.name}” wraz z adresami w tym kanale?`) && del(`/channels/${ch.channelId}`).then(props.onChange).catch(toastError)}>Usuń</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button className="btn btn-sm" onClick={() => setRows((rs) => [...rs, { channelId: 0, name: 'Nowy kanał', type: 'SMS', priority: rs.length + 1, active: true }])}>+ Kanał</button>
    </section>
  )
}
