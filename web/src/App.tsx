// Aplikacja webowa SIB – jeden interfejs dla trzech ról (rozdz. 4.1): konsola operatora,
// konfiguracja administratora, panel najemcy.
import { useCallback, useEffect, useState } from 'react'
import { get, getToken, post, setToken, setUnauthorizedHandler } from './api'
import { CommandPalette } from './components/CommandPalette'
import { Icon, Logo, type IconName } from './components/Icon'
import { ToastHost, useDebounced } from './components/ui'
import { connectEvents, disconnectEvents, useConnection, useEvents } from './events'
import { ROLE_LABEL } from './format'
import { useMedia, useTheme } from './theme'
import type { Alarm, Building, Role, User } from './types'
import { Console } from './views/Console'
import { Dashboard } from './views/Dashboard'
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
  icon: IconName
  roles: Role[]
  group: string
}
const STAFF: Role[] = ['OPERATOR', 'ADMINISTRATOR']
const NAV: NavItem[] = [
  { path: 'pulpit', label: 'Pulpit', icon: 'grid', roles: STAFF, group: 'Monitoring' },
  { path: 'konsola', label: 'Konsola', icon: 'monitor', roles: STAFF, group: 'Monitoring' },
  { path: 'historia', label: 'Historia zdarzeń', icon: 'clock', roles: STAFF, group: 'Monitoring' },
  { path: 'konfiguracja/plan', label: 'Plan budynku', icon: 'map', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/urzadzenia', label: 'Urządzenia', icon: 'cpu', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/harmonogramy', label: 'Harmonogramy', icon: 'calendar', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/powiadamianie', label: 'Powiadamianie', icon: 'bell', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/konta', label: 'Konta', icon: 'users', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'konfiguracja/archiwum', label: 'Archiwum', icon: 'archive', roles: ['ADMINISTRATOR'], group: 'Konfiguracja' },
  { path: 'symulator', label: 'Symulator', icon: 'sliders', roles: STAFF, group: 'Demonstracja' },
  { path: 'najemca', label: 'Moje pomieszczenia', icon: 'home', roles: ['NAJEMCA'], group: '' },
]

/** Adres w części #: ścieżka ekranu i parametry (np. #/konsola?room=12). `nonce` rośnie przy każdej zmianie. */
function useHash() {
  const read = () => location.hash.replace(/^#\/?/, '')
  const [state, setState] = useState(() => ({ h: read(), nonce: 0 }))
  useEffect(() => {
    const f = () => setState((s) => ({ h: read(), nonce: s.nonce + 1 }))
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  const [path, query = ''] = state.h.split('?')
  return { path, params: new URLSearchParams(query), nonce: state.nonce }
}

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('')

const THEME_LABEL = { auto: 'Motyw: automatyczny', light: 'Motyw: jasny', dark: 'Motyw: ciemny' }
const THEME_ICON: Record<string, IconName> = { auto: 'auto', light: 'sun', dark: 'moon' }

export function App() {
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem('sib.user')
    return raw && getToken() ? (JSON.parse(raw) as User) : null
  })
  const [notice, setNotice] = useState<string | null>(null)
  const [building, setBuilding] = useState<Building | null>(null)
  const [alarmCount, setAlarmCount] = useState(0)
  const [palette, setPalette] = useState(false)
  const [collapsedPref, setCollapsedPref] = useState(() => localStorage.getItem('sib.sidebar') === 'collapsed')
  const narrow = useMedia('(max-width: 1100px)')
  const mobile = useMedia('(max-width: 700px)')
  const [more, setMore] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const route = useHash()
  const online = useConnection()
  const theme = useTheme()
  const staff = !!user && user.role !== 'NAJEMCA'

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

  // licznik aktywnych alarmów przy pozycji „Konsola”
  const loadAlarmCount = useCallback(() => {
    if (staff) get<Alarm[]>('/alarms').then((a) => setAlarmCount(a.length)).catch(() => undefined)
  }, [staff])
  useEffect(() => loadAlarmCount(), [loadAlarmCount, user?.userId])
  const reloadCount = useDebounced(loadAlarmCount, 400)
  useEvents((m) => m.type.startsWith('alarm.') && reloadCount())

  // ⌘K / Ctrl+K – szybkie wyszukiwanie
  useEffect(() => {
    if (!user) return
    const k = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPalette((p) => !p)
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [user])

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
            location.hash = u.role === 'NAJEMCA' ? '#/najemca' : u.role === 'ADMINISTRATOR' ? '#/pulpit' : '#/konsola'
          }}
        />
        <ToastHost />
      </>
    )
  }

  const items = NAV.filter((n) => n.roles.includes(user.role))
  const TAB_PATHS = ['pulpit', 'konsola', 'historia']
  const tabItems = items.filter((n) => TAB_PATHS.includes(n.path))
  const moreItems = items.filter((n) => !TAB_PATHS.includes(n.path))
  const current = items.find((n) => n.path === route.path) ?? items[0]
  const tenant = user.role === 'NAJEMCA'

  let view
  switch (current.path) {
    case 'pulpit': view = <Dashboard role={user.role} />; break
    case 'konsola': view = <Console role={user.role} focus={route.params} nonce={route.nonce} />; break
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

  const themeButton = (
    <button className="btn btn-ghost btn-sm" onClick={theme.next} title={THEME_LABEL[theme.pref]} aria-label={THEME_LABEL[theme.pref]}>
      <Icon name={THEME_ICON[theme.pref]} size={16} />
    </button>
  )

  if (tenant) {
    return (
      <div className="app app-tenant">
        <header className="tenant-bar">
          <Logo size={14} />
          <span className="tenant-bar-name grow">Inteligentny Budynek</span>
          <span className={`conn ${online ? 'ok' : ''}`} title={online ? 'Połączono' : 'Brak połączenia – ponawianie…'} />
          {themeButton}
          <button className="btn btn-ghost btn-sm" onClick={() => logout()}>Wyloguj</button>
        </header>
        <main className="content">{view}</main>
        <ToastHost />
      </div>
    )
  }

  const collapsed = collapsedPref || narrow
  return (
    <div className="app">
      <aside className={`sidebar ${collapsed ? 'collapsed' : ''}`}>
        <div className="side-brand">
          <Logo />
          <div className="side-brand-text">
            <div className="side-brand-name">Inteligentny Budynek</div>
            {building && <div className="side-brand-building" title={building.name}>{building.name}</div>}
          </div>
          {!narrow && (
            <button
              className="side-toggle"
              onClick={() => {
                setCollapsedPref(!collapsedPref)
                localStorage.setItem('sib.sidebar', collapsedPref ? 'expanded' : 'collapsed')
              }}
              title={collapsed ? 'Rozwiń pasek boczny' : 'Zwiń pasek boczny'}
              aria-label="Zwiń lub rozwiń pasek boczny"
            >
              <Icon name="sidebar" size={17} />
            </button>
          )}
        </div>
        <button className="side-search" onClick={() => setPalette(true)} title="Szukaj (⌘K)">
          <Icon name="search" size={15} />
          <span>Szukaj</span>
          <span className="kbd">⌘K</span>
        </button>
        <nav>
          {items.map((n, i) => (
            <div key={n.path}>
              {n.group && items[i - 1]?.group !== n.group && <div className="side-section">{n.group}</div>}
              <a href={`#/${n.path}`} className={`side-link ${n.path === current.path ? 'on' : ''}`} title={n.label}>
                <Icon name={n.icon} />
                <span>{n.label}</span>
                {n.path === 'konsola' && alarmCount > 0 && <b className="side-badge">{alarmCount}</b>}
              </a>
            </div>
          ))}
        </nav>
        <div className="side-spacer" />
        <div className="side-foot">
          <div className="side-user" title={`${user.fullName} – ${ROLE_LABEL[user.role]}`}>
            <span className="avatar">{initials(user.fullName)}</span>
            <div className="side-user-text">
              <div className="user-name">{user.fullName}</div>
              <div className="user-role">
                <span className={`conn ${online ? 'ok' : ''}`} />
                {ROLE_LABEL[user.role]} · {online ? 'online' : 'łączenie…'}
              </div>
            </div>
          </div>
          <div className="side-actions">
            {themeButton}
            <button className="btn btn-ghost btn-sm" onClick={() => logout()} title="Wyloguj">
              <Icon name="logout" size={16} />
              <span>Wyloguj</span>
            </button>
          </div>
        </div>
      </aside>
      <main className="content" onScroll={mobile ? (e) => setScrolled(e.currentTarget.scrollTop > 40) : undefined}>
        <div className={`mobile-top ${scrolled ? 'on' : ''}`} aria-hidden>{current.label}</div>
        {view}
      </main>

      {/* telefon: dolny pasek zakładek zamiast paska bocznego */}
      <nav className="tabbar" aria-label="Nawigacja">
        {tabItems.map((n) => (
          <a key={n.path} href={`#/${n.path}`} className={n.path === current.path && !more ? 'on' : ''} onClick={() => setMore(false)}>
            <span className="tabbar-icon">
              <Icon name={n.icon} size={24} strokeWidth={1.7} />
              {n.path === 'konsola' && alarmCount > 0 && <b className="side-badge">{alarmCount}</b>}
            </span>
            <span>{n.path === 'historia' ? 'Historia' : n.label}</span>
          </a>
        ))}
        <button className={more || moreItems.some((n) => n.path === current.path) ? 'on' : ''} onClick={() => setMore(true)}>
          <span className="tabbar-icon"><Icon name="more" size={24} strokeWidth={1.7} /></span>
          <span>Więcej</span>
        </button>
      </nav>
      {more && (
        <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && setMore(false)}>
          <div className="modal more-sheet" role="dialog" aria-modal="true" aria-label="Więcej">
            <div className="sheet-grabber" />
            <div className="side-user">
              <span className="avatar">{initials(user.fullName)}</span>
              <div className="side-user-text">
                <div className="user-name">{user.fullName}</div>
                <div className="user-role">
                  <span className={`conn ${online ? 'ok' : ''}`} />
                  {ROLE_LABEL[user.role]} · {online ? 'online' : 'łączenie…'}
                </div>
              </div>
            </div>
            <div className="sheet-group">
              <button className="sheet-row" onClick={() => { setMore(false); setPalette(true) }}>
                <Icon name="search" /> <span>Szukaj</span>
              </button>
            </div>
            <div className="sheet-group">
              {moreItems.map((n) => (
                <a key={n.path} href={`#/${n.path}`} className={`sheet-row ${n.path === current.path ? 'on' : ''}`} onClick={() => setMore(false)}>
                  <Icon name={n.icon} /> <span>{n.label}</span>
                  <Icon name="chevronRight" size={16} />
                </a>
              ))}
            </div>
            <div className="sheet-group">
              <button className="sheet-row" onClick={theme.next}>
                <Icon name={THEME_ICON[theme.pref]} /> <span>{THEME_LABEL[theme.pref]}</span>
              </button>
              <button className="sheet-row danger" onClick={() => { setMore(false); logout() }}>
                <Icon name="logout" /> <span>Wyloguj</span>
              </button>
            </div>
          </div>
        </div>
      )}
      {palette && <CommandPalette nav={items} staff={staff} onClose={() => setPalette(false)} />}
      <ToastHost />
    </div>
  )
}
