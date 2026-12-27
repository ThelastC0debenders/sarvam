import { useCallback, useEffect, useRef, useState } from 'react'
import { getMode, request } from '../api/client'
import { LANGUAGES } from '../utils/languages'

export const stages = {
  placed: 'Order placed',
  assigned: 'Assigned',
  accepted: 'Accepted',
  enroute: 'On the way',
  delivered: 'Delivered',
}
export const code = (id) => 'GG-' + String(id).padStart(4, '0')
export const distance = (m) => (m >= 1000 ? (m / 1000).toFixed(1) + ' km' : Math.ceil(m) + ' m')
export const time = (stamp) =>
  new Date(stamp).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
export const driver = (data, order) => data.riders.find((r) => r.id === order?.rider)
export const busy = (data, r) => data.orders.find((o) => o.rider === r.id && o.state !== 'delivered')
export const demo = {
  customer: 'Priya Raman',
  address: '14, Kaveri Apartments, Mylapore, Chennai',
  language: 'en-IN',
}
const wsBase =
  import.meta.env.VITE_WS_BASE_URL ??
  (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/^http/, 'ws')

export function Language({ value, onChange, disabled }) {
  return (
    <select
      aria-label="Preferred language"
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {Object.entries(LANGUAGES).map(([id, label]) => (
        <option key={id} value={id}>
          {label}
        </option>
      ))}
    </select>
  )
}

export function useDispatch() {
  const [data, setData] = useState(null)
  const [mode, setMode] = useState(null)
  const [connection, setConnection] = useState('Connecting')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const sequence = useRef(0)
  const refresh = useCallback(async () => {
    const n = ++sequence.current
    try {
      const next = await request('/v1/dispatch')
      if (n === sequence.current) {
        next.skew = next.clock - Date.now() / 1000
        setData(next)
        setConnection((c) => (c === 'Live' ? c : 'Polling'))
      }
    } catch {
      if (n === sequence.current) setConnection('Offline')
    }
  }, [])
  useEffect(() => {
    let socket,
      retry,
      stopped = false
    function connect() {
      getMode()
        .then(setMode)
        .catch(() => setMode(null))
      socket = new WebSocket(wsBase + '/ws/deliveries')
      socket.onopen = () => {
        if (!stopped) setConnection('Live')
      }
      socket.onmessage = () => {
        if (!stopped) refresh()
      }
      socket.onclose = () => {
        if (stopped) return
        setConnection('Polling')
        refresh()
        retry = setTimeout(connect, 3500)
      }
    }
    connect()
    refresh()
    const timer = setInterval(() => {
      if (socket.readyState !== 1) refresh()
    }, 2500)
    return () => {
      stopped = true
      clearTimeout(retry)
      clearInterval(timer)
      socket.close()
    }
  }, [refresh])
  const run = useCallback(async (action) => {
    setError('')
    try {
      return await action()
    } catch (e) {
      setError(e.message)
      return null
    }
  }, [])
  const post = useCallback(
    (path, body) =>
      run(async () => {
        setPending(true)
        try {
          const res = await request('/v1/' + path, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          })
          await refresh()
          return res
        } finally {
          setPending(false)
        }
      }),
    [run, refresh],
  )
  const act = useCallback(
    (order, action, fields = {}) =>
      post('orders/' + order.id, { action, rider: order.rider, ...fields }),
    [post],
  )
  return { data, connection, mode, run, post, act, error, setError, pending }
}

export function locate(o, now) {
  if (o.gps) return { ...o.gps, stale: now - o.gps.at > 20 }
  const elapsed = o.started ? Math.max(0, now - o.started) : 0
  const offset = Math.min(o.length, o.offset + elapsed * 8 * o.speed)
  const i = Math.max(
    1,
    o.metres.findIndex((m) => m >= offset),
  )
  const a = o.path[i - 1],
    b = o.path[i]
  const t = (offset - o.metres[i - 1]) / (o.metres[i] - o.metres[i - 1] || 1)
  return { point: a.map((v, j) => v + (b[j] - v) * t), remaining: o.length - offset }
}

export function useLocation(order, skew) {
  const [, tick] = useState(0)
  useEffect(() => {
    if (!order?.started && !order?.gps) return
    const timer = setInterval(() => tick((t) => t + 1), order.gps ? 1000 : 180)
    return () => clearInterval(timer)
  }, [order?.started, order?.gps])
  return order && locate(order, Date.now() / 1000 + skew)
}

export function Timeline({ order }) {
  return (
    <div className="timeline">
      {order.events.map(([state, at]) => (
        <div className="between" key={state}>
          <span>{stages[state]}</span>
          <small>{time(at)}</small>
        </div>
      ))}
    </div>
  )
}

export function Status({ order }) {
  return (
    <span className={'badge ' + (order.help ? 'alert' : order.state)}>
      {order.help ? 'Needs help' : stages[order.state]}
    </span>
  )
}
