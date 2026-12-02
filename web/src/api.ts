// Klient REST API SIB (interfejs I1, rozdz. 4.5.2).
export class ApiError extends Error {
  status: number
  code: string
  details?: any
  constructor(status: number, code: string, message: string, details?: any) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

let token: string | null = localStorage.getItem('sib.token')
let onUnauthorized: ((msg: string) => void) | null = null
let skew = 0 // różnica: czas serwera (z symulacją) − czas przeglądarki

export const getToken = () => token
export function setToken(t: string | null) {
  token = t
  if (t) localStorage.setItem('sib.token', t)
  else localStorage.removeItem('sib.token')
}
export function setUnauthorizedHandler(fn: (msg: string) => void) {
  onUnauthorized = fn
}
export function setServerTime(iso: string) {
  const t = Date.parse(iso)
  if (!isNaN(t)) skew = t - Date.now()
}
export const serverNow = () => Date.now() + skew

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, { method, headers, body: payload })
  } catch {
    throw new ApiError(0, 'NETWORK', 'Brak połączenia z serwerem SIB.')
  }
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const e = data?.error ?? { code: `HTTP_${res.status}`, message: res.statusText }
    if (res.status === 401 && path !== '/auth/login') onUnauthorized?.(e.message)
    throw new ApiError(res.status, e.code, e.message, e.details)
  }
  return data as T
}

export const get = <T = any>(p: string) => api<T>('GET', p)
export const post = <T = any>(p: string, b?: unknown) => api<T>('POST', p, b ?? {})
export const put = <T = any>(p: string, b?: unknown) => api<T>('PUT', p, b ?? {})
export const del = <T = any>(p: string) => api<T>('DELETE', p)

export function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const s = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') s.set(k, String(v))
  })
  const out = s.toString()
  return out ? `?${out}` : ''
}

export async function download(path: string, filename: string) {
  const res = await fetch(`/api/v1${path}`, { headers: { Authorization: `Bearer ${token}` } })
  if (!res.ok) throw new ApiError(res.status, 'DOWNLOAD', 'Nie udało się pobrać pliku.')
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
