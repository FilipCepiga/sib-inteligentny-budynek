// Logowanie (US-1).
import { FormEvent, useState } from 'react'
import { ApiError, post } from '../api'
import { Icon, Logo } from '../components/Icon'
import type { User } from '../types'

const DEMO: [string, string, string][] = [
  ['Operator', 'a.kowalska', 'operator123'],
  ['Operator', 'j.nowak', 'operator123'],
  ['Administrator', 'admin', 'admin123'],
  ['Najemca L1', 'najemca.l1', 'najemca123'],
  ['Najemca L7', 'najemca.l7', 'najemca123'],
]

export function Login(props: { onLogin: (token: string, user: User) => void; notice?: string | null }) {
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e?: FormEvent, creds?: { login: string; password: string }) {
    e?.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await post<{ token: string; user: User }>('/auth/login', creds ?? { login, password })
      props.onLogin(r.token, r.user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Nie udało się zalogować.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="login-brand">
          <Logo size={30} />
          <div>
            <div className="login-title">Inteligentny Budynek</div>
            <div className="muted small">Monitorowanie i sterowanie instalacjami budynku</div>
          </div>
        </div>
        {props.notice && <div className="warn-line">{props.notice}</div>}
        <label className="field">
          <span className="field-label">Login</span>
          <input autoFocus autoComplete="username" value={login} onChange={(e) => setLogin(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">Hasło</span>
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <div className="error-box">{error}</div>}
        <button className="btn btn-primary btn-block" disabled={busy || !login || !password}>
          {busy ? 'Logowanie…' : 'Zaloguj się'}
        </button>
        <details className="demo-accounts">
          <summary>Konta demonstracyjne</summary>
          <div className="demo-list">
            {DEMO.map(([role, l, p]) => (
              <button
                type="button"
                key={l}
                disabled={busy}
                onClick={() => {
                  setLogin(l)
                  setPassword(p)
                  submit(undefined, { login: l, password: p })
                }}
              >
                <span>
                  <strong>{role}</strong> <span className="muted">· {l}</span>
                </span>
                <Icon name="arrowRight" size={15} />
              </button>
            ))}
          </div>
          <div className="muted small" style={{ textAlign: 'center' }}>
            Hasła: <code>operator123</code>, <code>admin123</code>, <code>najemca123</code> · najemcy <code>najemca.l1</code>…<code>l8</code>
          </div>
        </details>
      </form>
    </div>
  )
}
