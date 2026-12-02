// UC-10 Konta użytkowników i uprawnienia.
import { useState } from 'react'
import { del, get, post, put } from '../../api'
import { Chip, Field, Modal, toast, toastError, useLoad } from '../../components/ui'
import { ROLE_LABEL } from '../../format'
import type { Role, User } from '../../types'

interface UnitDto { unitId: number; number: string; name: string }
type Form = { userId?: number; login: string; password: string; fullName: string; email: string; role: Role; active: boolean; station: string; scope: string; company: string; phone: string; unitId: string }

const empty: Form = { login: '', password: '', fullName: '', email: '', role: 'OPERATOR', active: true, station: '', scope: '', company: '', phone: '', unitId: '' }

export function Users(props: { me: User }) {
  const users = useLoad(() => get<User[]>('/users'), [])
  const units = useLoad(() => get<UnitDto[]>('/units'), [])
  const [form, setForm] = useState<Form | null>(null)

  async function save() {
    if (!form) return
    try {
      const body = { ...form, unitId: form.unitId ? +form.unitId : null, password: form.password || undefined }
      if (form.userId) await put(`/users/${form.userId}`, body)
      else await post('/users', body)
      toast(`Zapisano konto ${form.login}.`, 'ok')
      setForm(null)
      users.reload()
    } catch (e) {
      toastError(e)
    }
  }
  const edit = (u: User) =>
    setForm({ userId: u.userId, login: u.login, password: '', fullName: u.fullName, email: u.email, role: u.role, active: u.active, station: u.station ?? '', scope: u.scope ?? '', company: u.company ?? '', phone: u.phone ?? '', unitId: u.unit ? String(u.unit.unitId) : '' })
  const set = (k: keyof Form) => (e: { target: { value: string } }) => form && setForm({ ...form, [k]: e.target.value })

  return (
    <div className="page">
      <div className="page-head">
        <h2>Konta użytkowników</h2>
        <button className="btn btn-primary btn-sm" onClick={() => setForm({ ...empty })}>+ Nowe konto</button>
      </div>
      <table className="table">
        <thead><tr><th>Login</th><th>Imię i nazwisko</th><th>Rola</th><th>Szczegóły</th><th>Stan</th><th></th></tr></thead>
        <tbody>
          {(users.data ?? []).map((u) => (
            <tr key={u.userId}>
              <td><code>{u.login}</code></td>
              <td>{u.fullName}<div className="muted small">{u.email}</div></td>
              <td>{ROLE_LABEL[u.role]}</td>
              <td className="small">{u.role === 'NAJEMCA' ? `${u.unit?.number ?? '—'} · ${u.company ?? ''}` : u.role === 'OPERATOR' ? u.station : u.scope}</td>
              <td>{u.active ? <Chip tone="green">aktywne</Chip> : <Chip tone="gray">nieaktywne</Chip>}{u.locked && <Chip tone="red">zablokowane</Chip>}</td>
              <td className="nowrap">
                <button className="btn btn-sm" onClick={() => edit(u)}>Edytuj</button>{' '}
                {u.userId !== props.me.userId && (
                  <button className="btn btn-sm" onClick={() => window.confirm(`Usunąć konto ${u.login}?`) && del(`/users/${u.userId}`).then(users.reload).catch(toastError)}>Usuń</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {form && (
        <Modal title={form.userId ? `Konto ${form.login}` : 'Nowe konto'} onClose={() => setForm(null)} width={520} footer={
          <>
            <button className="btn" onClick={() => setForm(null)}>Anuluj</button>
            <button className="btn btn-primary" onClick={save}>Zapisz</button>
          </>
        }>
          <div className="row">
            <Field label="Login"><input value={form.login} onChange={set('login')} /></Field>
            <Field label="Rola">
              <select value={form.role} onChange={set('role')}>
                {Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </Field>
          </div>
          <Field label="Imię i nazwisko"><input value={form.fullName} onChange={set('fullName')} /></Field>
          <Field label="E-mail"><input value={form.email} onChange={set('email')} /></Field>
          <Field label={form.userId ? 'Nowe hasło (puste – bez zmian)' : 'Hasło (min. 8 znaków)'}><input type="password" value={form.password} onChange={set('password')} autoComplete="new-password" /></Field>
          {form.role === 'OPERATOR' && <Field label="Stanowisko"><input value={form.station} onChange={set('station')} /></Field>}
          {form.role === 'ADMINISTRATOR' && <Field label="Zakres uprawnień"><input value={form.scope} onChange={set('scope')} /></Field>}
          {form.role === 'NAJEMCA' && (
            <>
              <Field label="Lokal">
                <select value={form.unitId} onChange={set('unitId')}>
                  <option value="">— wybierz —</option>
                  {(units.data ?? []).map((u) => <option key={u.unitId} value={u.unitId}>{u.number} – {u.name}</option>)}
                </select>
              </Field>
              <Field label="Firma"><input value={form.company} onChange={set('company')} /></Field>
            </>
          )}
          <Field label="Telefon"><input value={form.phone} onChange={set('phone')} /></Field>
          <label className="switch"><input type="checkbox" checked={form.active} onChange={(e) => setForm({ ...form, active: e.target.checked })} /><span>Konto aktywne</span></label>
        </Modal>
      )}
    </div>
  )
}
