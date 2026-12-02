// Aplikacja webowa SIB – jeden interfejs dla trzech ról (rozdz. 4.1): konsola operatora,
// konfiguracja administratora, panel najemcy.
import { useCallback, useEffect, useState } from 'react'
import { get, post, setToken, setUnauthorizedHandler, getToken } from './api'
import { ToastHost } from './components/ui'
import { connectEvents, disconnectEvents, useConnection } from './events'
import { ROLE_LABEL } from './format'
import type { Building, Role, User } from './types'
import { Console } from './views/Console'
import { History } from './views/History'
import { Login } from './views/Login'
import { Simulator } from './views/Simulator'
import { TenantPanel } from './views/TenantPanel'
import { Archive } from './views/admin/Archive'
import { Automation } from './views/admin/Automation'
import { Devices } from './views/admin/Devices'
import { Notifications } from './views/admin/Notifications'
import { PlanEditor } from './views/admin/PlanEditor'
import { Users } from './views/admin/Users'

const IDLE_MS = 30 * 60 * 1000 // US-1

interface NavItem {
  path: string
  label: string
  roles: Role[]
  group?: string
}
const NAV: NavItem[] = [
  { path: 'konsola', label: 'Konsola', roles: ['OPERATOR', 'ADMINISTRATOR'] },
  { path: 'historia', label: 'Historia', roles: ['OPERATOR', 'ADMINISTRATOR'] },
  { path: 'konfiguracja/plan', label: 'Plan budynku', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/urzadzenia', label: 'Urządzenia', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/harmonogramy', label: 'Harmonogramy', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/powiadamianie', label: 'Powiadamianie', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/konta', label: 'Konta', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/archiwum', label: 'Archiwum', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'symulator', label: 'Symulator', roles: ['OPERATOR', 'ADMINISTRATOR'] },
  { path: 'najemca', label: 'Moje pomieszczenia', roles: ['NAJEMCA'] },
]

function useHash() {
  const [h, setH] = useState(() => location.hash.replace(/^#\/?/, ''))
  useEffect(() => {
    const f = () => setH(location.hash.replace(/^#\/?/, ''))
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  return h
}

export function App() {
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem('sib.user')
    return raw && getToken() ? (JSON.parse(raw) as User) : null
  })
  const [notice, setNotice] = useState<string | null>(null)
  const [building, setBuilding] = useState<Building | null>(null)
  const hash = useHash()
  const online = useConnection()

  const logout = useCallback((msg?: string) => {
    if (getToken()) post('/auth/logout').catch(() => undefined)
    disconnectEvents()
    setToken(null)
    localStorage.removeItem('sib.user')
    setUser(null)
    setNotice(msg ?? null)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler((msg) => {
      disconnectEvents()
      setToken(null)
      localStorage.removeItem('sib.user')
      setUser(null)
      setNotice(msg)
    })
  }, [])

  // po odświeżeniu strony: weryfikacja tokenu i połączenie kanału zdarzeń
  useEffect(() => {
    if (!user) return
    const token = getToken()
    if (!token) return
    connectEvents(token)
    get<User>('/users/me').then((u) => {
      setUser(u)
      localStorage.setItem('sib.user', JSON.stringify(u))
    }).catch(() => undefined)
    if (user.role !== 'NAJEMCA') get<Building>('/building').then(setBuilding).catch(() => undefined)
    return () => disconnectEvents()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.userId])

  // US-1: wylogowanie po 30 minutach bezczynności
  useEffect(() => {
    if (!user) return
    let last = Date.now()
    const touch = () => (last = Date.now())
    const evs = ['mousemove', 'keydown', 'pointerdown', 'touchstart', 'scroll']
    evs.forEach((e) => window.addEventListener(e, touch, { passive: true }))
    const id = setInterval(() => Date.now() - last > IDLE_MS && logout('Wylogowano po 30 minutach bezczynności.'), 15000)
    return () => {
      clearInterval(id)
      evs.forEach((e) => window.removeEventListener(e, touch))
    }
  }, [user, logout])

  if (!user) {
    return (
      <>
        <Login
          notice={notice}
          onLogin={(token, u) => {
            setToken(token)
            localStorage.setItem('sib.user', JSON.stringify(u))
            setNotice(null)
            setUser(u)
            location.hash = u.role === 'NAJEMCA' ? '#/najemca' : u.role === 'ADMINISTRATOR' ? '#/konfiguracja/plan' : '#/konsola'
          }}
        />
        <ToastHost />
      </>
    )
  }

  const items = NAV.filter((n) => n.roles.includes(user.role))
  const current = items.find((n) => n.path === hash) ?? items[0]
  const tenant = user.role === 'NAJEMCA'

  let view
  switch (current.path) {
    case 'konsola': view = <Console role={user.role} />; break
    case 'historia': view = <History role={user.role} />; break
    case 'symulator': view = <Simulator />; break
    case 'najemca': view = <TenantPanel user={user} />; break
    case 'konfiguracja/plan': view = <PlanEditor />; break
    case 'konfiguracja/urzadzenia': view = <Devices />; break
    case 'konfiguracja/harmonogramy': view = <Automation />; break
    case 'konfiguracja/powiadamianie': view = <Notifications />; break
    case 'konfiguracja/konta': view = <Users me={user} />; break
    case 'konfiguracja/archiwum': view = <Archive />; break
  }

  return (
    <div className={`app ${tenant ? 'app-tenant' : ''}`}>
      <header className="topbar">
        <div className="brand">
          <svg viewBox="0 0 32 32" width="22" height="22" aria-hidden>
            <path d="M8 25V12l8-5 8 5v13h-5v-7h-6v7z" fill="#fff" />
          </svg>
          <span className="brand-name">Inteligentny Budynek</span>
          {building && !tenant && <span className="brand-building">{building.name}</span>}
        </div>
        {!tenant && (
          <nav className="nav">
            {items.map((n, i) => (
              <span key={n.path} className="nav-wrap">
                {n.group && items[i - 1]?.group !== n.group && <span className="nav-group">{n.group}:</span>}
                <a href={`#/${n.path}`} className={n.path === current.path ? 'on' : ''}>{n.label}</a>
              </span>
            ))}
          </nav>
        )}
        <div className="user">
          <span className={`conn ${online ? 'ok' : ''}`} title={online ? 'Kanał zdarzeń połączony' : 'Brak połączenia z kanałem zdarzeń – ponawianie…'} />
          <span className="user-name">
            {user.fullName}
            <span className="user-role">{tenant && user.unit ? user.unit.number : ROLE_LABEL[user.role]}</span>
          </span>
          <button className="btn btn-sm btn-ghost" onClick={() => logout()}>Wyloguj</button>
        </div>
      </header>
      <main className="content">{view}</main>
      <ToastHost />
    </div>
  )
}
