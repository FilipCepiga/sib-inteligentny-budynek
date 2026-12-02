// Logowanie (US-1).
import { FormEvent, useState } from 'react'
import { ApiError, post } from '../api'
import type { User } from '../types'

export function Login(props: { onLogin: (token: string, user: User) => void; notice?: string | null }) {
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await post<{ token: string; user: User }>('/auth/login', { login, password })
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
          <svg viewBox="0 0 32 32" width="34" height="34" aria-hidden>
            <rect width="32" height="32" rx="6" fill="#1F3F66" />
            <path d="M8 25V12l8-5 8 5v13h-5v-7h-6v7z" fill="#fff" />
          </svg>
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
          {busy ? 'Logowanie…' : 'Zaloguj'}
        </button>
        <details className="demo-accounts">
          <summary>Konta demonstracyjne</summary>
          <table>
            <tbody>
              <tr><td>Operator</td><td><code>a.kowalska</code> / <code>operator123</code></td></tr>
              <tr><td>Operator</td><td><code>j.nowak</code> / <code>operator123</code></td></tr>
              <tr><td>Administrator</td><td><code>admin</code> / <code>admin123</code></td></tr>
              <tr><td>Najemca L7</td><td><code>najemca.l7</code> / <code>najemca123</code></td></tr>
            </tbody>
          </table>
          <div className="muted small">Najemcy lokali L1–L8: <code>najemca.l1</code> … <code>najemca.l8</code></div>
        </details>
      </form>
    </div>
  )
}
