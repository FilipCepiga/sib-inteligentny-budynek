// Kanał zdarzeń (interfejs I2, WebSocket – rozdz. 4.5.6).
import { useEffect, useRef, useState } from 'react'
import { setServerTime } from './api'

export interface EventMsg {
  type: string
  time: string
  data: any
}
type Handler = (m: EventMsg) => void

const handlers = new Set<Handler>()
const statusListeners = new Set<(ok: boolean) => void>()
let ws: WebSocket | null = null
let stopped = true
let retry = 0
let connected = false

function setStatus(ok: boolean) {
  connected = ok
  statusListeners.forEach((l) => l(ok))
}

function open(token: string) {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const sock = new WebSocket(`${proto}://${location.host}/api/v1/ws?token=${encodeURIComponent(token)}`)
  ws = sock
  sock.onopen = () => {
    retry = 0
    setStatus(true)
  }
  sock.onmessage = (e) => {
    try {
      const m: EventMsg = JSON.parse(e.data)
      if (m.time) setServerTime(m.time)
      handlers.forEach((h) => h(m))
    } catch {
      /* pomijamy niepoprawny komunikat */
    }
  }
  sock.onclose = (e) => {
    setStatus(false)
    if (ws === sock) ws = null
    if (!stopped && e.code !== 4401) setTimeout(() => !stopped && open(token), Math.min(10000, 1000 * 2 ** retry++))
  }
}

export function connectEvents(token: string) {
  disconnectEvents()
  stopped = false
  open(token)
}

export function disconnectEvents() {
  stopped = true
  ws?.close()
  ws = null
}

/** Subskrypcja zdarzeń; wywołanie zwrotne zawsze w najnowszej wersji. */
export function useEvents(cb: Handler) {
  const ref = useRef(cb)
  ref.current = cb
  useEffect(() => {
    const h: Handler = (m) => ref.current(m)
    handlers.add(h)
    return () => {
      handlers.delete(h)
    }
  }, [])
}

export function useConnection() {
  const [ok, setOk] = useState(connected)
  useEffect(() => {
    statusListeners.add(setOk)
    return () => {
      statusListeners.delete(setOk)
    }
  }, [])
  return ok
}
